process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler } from '../api/reports.js';

const ID = 'a'.repeat(64);
const report = { timeStampEnd: 'x', crashDiagnostics: [{ diagnosticMetaData: { appBuildVersion: '42' }, callStackTree: { callStacks: [] } }] };
function storage(overrides = {}) {
  const calls = [];
  return { calls,
    get: async (path, options) => { calls.push(['get', path, options]);
      return path === `diagnostics/build-42/${ID}.json` ? { statusCode: 200, stream: new Blob([JSON.stringify(report)]).stream() } : null; },
    list: async (options) => { calls.push(['list', options]);
      return options.mode === 'folded'
        ? { folders: ['diagnostics/build-9/', 'diagnostics/build-42/', 'diagnostics/other/'], blobs: [] }
        : { hasMore: false, blobs: [
          { pathname: `diagnostics/build-42/${ID}.json`, size: 10, uploadedAt: new Date('2026-12-05T10:00:00Z') },
          { pathname: `diagnostics/build-42/${ID}.symbolicated.json`, size: 20, uploadedAt: new Date('2026-12-05T10:00:01Z') },
          { pathname: `diagnostics/build-42/${'b'.repeat(64)}.json`, size: 30, uploadedAt: new Date('2026-12-05T11:00:00Z') }] }; },
    ...overrides };
}
async function call(handler, query = '', { method = 'GET', authorization = 'Bearer secret' } = {}) {
  const result = await handler(new Request(`https://fixture.invalid/api/reports${query}`, { method,
    headers: authorization === null ? {} : { authorization } }));
  return { status: result.status, headers: Object.fromEntries(result.headers), body: await result.json() };
}

test('reports are read only with the build token', async () => {
  const store = storage();
  const handler = createHandler(store, undefined, () => 'secret');
  for (const authorization of [null, '', 'Bearer wrong', 'Bearer secrets', 'secret']) {
    assert.equal((await call(handler, `?build=42&id=${ID}`, { authorization })).status, 401);
  }
  assert.equal((await call(createHandler(store, undefined, () => undefined))).status, 503);
  const post = await call(handler, '', { method: 'POST' });
  assert.equal(post.status, 405);
  assert.equal(post.headers.allow, 'GET');
  assert.equal(store.calls.length, 0);
});

test('builds and their reports are listed, newest first, without the readable copies', async () => {
  const handler = createHandler(storage(), undefined, () => 'secret');
  assert.deepEqual((await call(handler)).body, { builds: ['42', '9'] });
  const listed = await call(handler, '?build=42');
  assert.equal(listed.headers['cache-control'], 'no-store');
  assert.deepEqual(listed.body, { build: '42', truncated: false, reports: [
    { id: 'b'.repeat(64), bytes: 30, received: '2026-12-05T11:00:00.000Z' },
    { id: ID, bytes: 10, received: '2026-12-05T10:00:00.000Z' }] });
});

test('folded build listing traverses every page and deduplicates folders', async () => {
  const store = storage({ list: async ({ cursor }) => cursor
    ? { folders: ['diagnostics/build-42/', 'diagnostics/build-9/'] }
    : { folders: ['diagnostics/build-9/'], hasMore: true, cursor: 'next' } });
  assert.deepEqual((await call(createHandler(store, undefined, () => 'secret'))).body.builds, ['42', '9']);
});

test('one report is returned with its frames named at the time of reading', async () => {
  const handler = createHandler(storage(), async () => assert.fail('this report has no app frames'), () => 'secret');
  const found = await call(handler, `?build=42&id=${ID}`);
  assert.equal(found.status, 200);
  assert.deepEqual(found.body, { ...report, symbolication: { version: 1, appFrames: 0, named: 0, missingSymbols: [] } });
  assert.equal((await call(handler, `?build=42&id=${'c'.repeat(64)}`)).status, 404);
});

test('only a build and a report id select anything, and storage failures ask for a retry', async () => {
  const store = storage();
  const handler = createHandler(store, undefined, () => 'secret');
  for (const query of ['?build=../x', '?build=42%2F', `?id=${ID}`, '?build=42&id=../../release', `?build=42&id=${ID}.symbolicated`, '?build=']) {
    assert.equal((await call(handler, query)).status, 400, query);
  }
  assert.equal(store.calls.length, 0);
  const failing = createHandler(storage({ list: async () => { throw new Error('down'); } }), undefined, () => 'secret');
  assert.equal((await call(failing, '?build=42')).status, 503);
});

test('every storage page of a build is read before its reports are sorted', async () => {
  const name = (letter) => `diagnostics/build-42/${letter.repeat(64)}.json`;
  const pages = {
    undefined: { hasMore: true, cursor: 'two', blobs: [
      { pathname: name('a'), size: 1, uploadedAt: new Date('2026-12-01T00:00:00Z') },
      { pathname: `diagnostics/build-42/${'a'.repeat(64)}.symbolicated.json`, size: 9, uploadedAt: new Date('2026-12-09T00:00:00Z') }] },
    two: { hasMore: false, blobs: [{ pathname: name('f'), size: 2, uploadedAt: new Date('2026-12-05T00:00:00Z') }] },
  };
  const store = storage({ list: async (options) => pages[options.cursor] });
  const listed = await call(createHandler(store, undefined, () => 'secret'), '?build=42');
  assert.deepEqual(listed.body, { build: '42', truncated: false, reports: [
    { id: 'f'.repeat(64), bytes: 2, received: '2026-12-05T00:00:00.000Z' },
    { id: 'a'.repeat(64), bytes: 1, received: '2026-12-01T00:00:00.000Z' }] });

  let asked = 0;
  const endless = storage({ list: async () => ({ hasMore: true, cursor: `page-${++asked}`, blobs: [] }) });
  const capped = await call(createHandler(endless, undefined, () => 'secret'), '?build=42');
  assert.deepEqual(capped.body, { build: '42', truncated: true, reports: [] });
  assert.equal(asked, 50);
});

test('a symbol map that cannot be read leaves the report readable', async () => {
  const UUID = '70B89F27-1634-3580-A695-57CDB41D7743';
  const crash = { crashDiagnostics: [{ callStackTree: { callStackPerThread: true, callStacks: [{ callStackRootFrames: [
    { binaryName: 'ExampleApp', binaryUUID: UUID, offsetIntoBinaryTextSegment: 4, address: 4 }] }] } }] };
  const store = storage({ get: async () => ({ statusCode: 200, stream: new Blob([JSON.stringify(crash)]).stream() }) });
  for (const loadMap of [async () => Buffer.from('not gzip'), async () => { throw new Error('storage down'); }]) {
    const found = await call(createHandler(store, loadMap, () => 'secret'), `?build=42&id=${ID}`);
    assert.equal(found.status, 200);
    assert.deepEqual(found.body.symbolication, { version: 1, appFrames: 1, named: 0, missingSymbols: [], unreadableSymbols: [UUID] });
    assert.deepEqual(found.body.crashDiagnostics, crash.crashDiagnostics);
  }
});
