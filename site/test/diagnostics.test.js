process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { createHash } from 'node:crypto';
import { BlobPreconditionFailedError } from '@vercel/blob';
import { createBudget, createHandler as realHandler, MAXIMUM_BYTES, reportBuild } from '../api/diagnostics.js';

const published = async () => ['1', '42'];
// Tests must never consult live Blob storage, including the duplicate lookup.
const createHandler = (store, reserve, builds, annotate, stored = async () => false) =>
  realHandler(store, reserve, builds, annotate, stored);

const crash = (build = '42', extra = {}) => ({ timeStampBegin: '2026-12-05 17:00:00', timeStampEnd: '2026-12-05 17:49:45',
  crashDiagnostics: [{ version: '1.0.0', diagnosticMetaData: { appBuildVersion: build, appVersion: '0.1.0', signal: 5, ...extra },
    callStackTree: { callStacks: [] } }] });
async function call(handler, { method = 'POST', type = 'application/json', body, headers = {} } = {}) {
  const request = new Request('https://fixture.invalid/api/diagnostics', { method,
    headers: type === null ? headers : { 'content-type': type, ...headers },
    body: method === 'POST' && body !== undefined ? (typeof body === 'string' ? body : JSON.stringify(body)) : undefined });
  const result = await handler(request);
  return { headers: Object.fromEntries(result.headers), status: result.status, body: await result.json() };
}
// The daily bucket, with the conditional writes of the real store.
function bucket() {
  const blobs = new Map();
  let rev = 0;
  return { blobs,
    async get(path) {
      const row = blobs.get(path);
      return row && { statusCode: 200, stream: row.value, blob: { etag: row.etag } };
    },
    async put(path, value, options) {
      const row = blobs.get(path);
      if (row && (!options.allowOverwrite || row.etag !== options.ifMatch)) throw new BlobPreconditionFailedError();
      blobs.set(path, { value, etag: String(++rev) });
    },
  };
}
function storage() {
  const writes = [];
  return { writes, put: async (path, value, options) => { writes.push({ path, value, options }); } };
}

test('a report is stored privately under its build, named by its content', async () => {
  const store = storage();
  const handler = createHandler(store.put, async () => true, published);
  const first = await call(handler, { body: crash() });
  const again = await call(handler, { body: JSON.stringify(crash()) });
  assert.equal(first.status, 201);
  assert.equal(again.status, 201);
  assert.match(first.body.id, /^[a-f0-9]{64}$/);
  assert.equal(again.body.id, first.body.id, 'Sending a report again names the same file');
  assert.equal(store.writes[0].path, `diagnostics/build-42/${first.body.id}.json`);
  assert.equal(store.writes[1].path, store.writes[0].path);
  assert.deepEqual(store.writes[0].options, { access: 'private', addRandomSuffix: false, allowOverwrite: true, contentType: 'application/json', ttlDays: 30 });
  assert.deepEqual(JSON.parse(store.writes[0].value), crash());
  assert.equal(first.headers['cache-control'], 'no-store');
});

test('only this app\'s diagnostic reports are accepted', async () => {
  const store = storage();
  const handler = createHandler(store.put, async () => true, published);
  const two = crash(); two.hangDiagnostics = [{ diagnosticMetaData: { appBuildVersion: '43' } }];
  for (const body of [undefined, null, [], 'not json', {}, { timeStampEnd: 'x' }, { ...crash(), timeStampEnd: 5 },
    crash('../../build-number'), crash('42 '), crash(''), crash('42', { bundleIdentifier: 'com.example.other' }), two,
    { timeStampEnd: 'x', crashDiagnostics: [{}] }, { timeStampEnd: 'x', crashDiagnostics: 'many' }]) {
    assert.equal((await call(handler, { body })).status, 400, JSON.stringify(body));
  }
  assert.equal(reportBuild(crash('1.2.3', { bundleIdentifier: 'com.example.app' })), '1.2.3');
  assert.equal((await call(handler, { method: 'GET' })).status, 405);
  assert.equal((await call(handler, { type: 'text/plain', body: JSON.stringify(crash()) })).status, 415);
  assert.equal((await call(handler, { type: null, body: crash() })).status, 415);
  assert.equal(store.writes.length, 0);
});

test('an oversized report is refused before it is stored', async () => {
  const store = storage();
  const handler = createHandler(store.put, async () => true, published);
  const large = crash('42', { note: 'x'.repeat(MAXIMUM_BYTES) });
  assert.equal((await call(handler, { body: large })).status, 413);
  assert.equal((await call(handler, { body: JSON.stringify(large) })).status, 413);
  assert.equal(store.writes.length, 0);
});

test('a storage failure asks for a retry without its details', async () => {
  const result = await call(createHandler(async () => { throw new Error('vercel_blob_rw_x'); }, async () => true, published), { body: crash() });
  assert.equal(result.status, 503);
  assert.doesNotMatch(JSON.stringify(result.body), /vercel_blob/);
});

test('a launch report retains its exact bytes and returns their digest', async () => {
  const store = storage();
  const report = crash('42', { exceptionCode: 'INSERT_INTEGER' });
  report.appLaunchDiagnostics = report.crashDiagnostics;
  delete report.crashDiagnostics;
  const raw = JSON.stringify(report, null, 2).replace('"INSERT_INTEGER"', '18446744073709551615');
  const result = await call(createHandler(store.put, async () => true, published), { body: raw });
  assert.equal(result.status, 201);
  assert.equal(result.body.id, createHash('sha256').update(raw).digest('hex'));
  assert.equal(store.writes[0].value.toString(), raw);
});

test('one daily allowance bounds writes across instances and rejects excess bytes', async () => {
  let today = new Date('2026-12-05T00:00:00Z');
  const reserve = createBudget(bucket(), () => today);
  const bytes = 2 * 1024 * 1024;
  // Enough clients that the shared limits are reached before any client's share.
  assert.deepEqual(await Promise.all([reserve(bytes, 'client 0'), reserve(bytes, 'client 0')]), [true, true]);
  for (let i=2; i<32; i++) assert.equal(await reserve(bytes, `client ${Math.floor(i / 4)}`), true);
  assert.equal(await reserve(1, 'another'), false);
  today = new Date('2026-12-06T00:00:00Z');
  for (let i=0; i<512; i++) assert.equal(await reserve(100, `client ${Math.floor(i / 32)}`), true);
  assert.equal(await reserve(100, 'another'), false);
  const result = await call(createHandler(async () => assert.fail('quota must precede writing'), reserve, published), { body: crash() });
  assert.equal(result.status, 429);
});

test('a report for a build this site has not published is not stored and uses no allowance', async () => {
  const store = storage();
  const handler = createHandler(store.put, async () => assert.fail('must not reserve'), published);
  for (const build of ['41', '43', '9999', '1.2.3', '0', '042']) {
    const result = await call(handler, { body: crash(build) });
    assert.equal(result.status, 409, build);
  }
  assert.equal(store.writes.length, 0);
  const older = createHandler(store.put, async () => true, published, async () => {});
  assert.equal((await call(older, { body: crash('1') })).status, 201);
});

test('an unreadable published release asks for a retry', async () => {
  const store = storage();
  const result = await call(createHandler(store.put, async () => assert.fail('must not reserve'),
    async () => { throw new Error('missing'); }), { body: crash() });
  assert.equal(result.status, 503);
  assert.equal(store.writes.length, 0);
});

test('naming the frames never changes or holds up the receipt', async () => {
  const store = storage();
  const seen = [];
  const named = createHandler(store.put, async () => true, published, async (report, build, id) => { seen.push([report, build, id]); });
  const first = await call(named, { body: crash() });
  assert.equal(first.status, 201);
  assert.deepEqual(seen, [[crash(), '42', first.body.id]]);
  const failing = createHandler(store.put, async () => true, published, async () => { throw new Error('no symbols'); });
  assert.equal((await call(failing, { body: crash() })).status, 201);
  const refused = createHandler(store.put, async () => false, published, async () => assert.fail('not stored, so not named'));
  assert.equal((await call(refused, { body: crash() })).status, 429);
});

test('the report handed on for naming keeps its 64-bit exception codes', async () => {
  const store = storage();
  let seen;
  const handler = createHandler(store.put, async () => true, published, async (report) => { seen = report; });
  const body = JSON.stringify(crash()).replace('"signal":5', '"signal":5,"exceptionCode":18446744073709551615');
  assert.equal((await call(handler, { body })).status, 201);
  assert.match(JSON.stringify(seen), /"exceptionCode":18446744073709551615/);
  assert.equal(Buffer.from(store.writes[0].value).toString(), body, 'and the stored original is the bytes received');
});

test('a report already stored costs nothing and is not written again', async () => {
  const kept = new Set();
  const writes = [], charges = [];
  const handler = createHandler(async (path) => { writes.push(path); kept.add(path); },
    async (bytes) => { charges.push(bytes); return charges.length === 1; }, published, async () => {}, async (path) => kept.has(path));
  const first = await call(handler, { body: crash() });
  for (let i = 0; i < 3; i++) {
    const again = await call(handler, { body: crash() });
    assert.equal(again.status, 201);
    assert.equal(again.body.id, first.body.id);
  }
  assert.equal(charges.length, 1);
  assert.equal(writes.length, 1);
});

test('one client cannot use up the day for the others', async () => {
  const store = bucket();
  const reserve = createBudget(store, () => new Date('2026-12-05T00:00:00Z'));
  const handler = createHandler(async () => {}, reserve, published, async () => {}, async () => false);
  const send = (address, n) => call(handler, { body: crash('42', { note: n }),
    headers: address === null ? {} : { 'x-vercel-forwarded-for': address } });
  for (let i = 0; i < 32; i++) assert.equal((await send('203.0.113.7', i)).status, 201);
  assert.equal((await send('203.0.113.7', 32)).status, 429);
  assert.equal((await send('203.0.113.8', 33)).status, 201);
  // A header the client chooses does not make it someone else.
  assert.equal((await call(handler, { body: crash('42', { note: 34 }),
    headers: { 'x-vercel-forwarded-for': '203.0.113.7', 'x-forwarded-for': '198.51.100.1' } })).status, 429);
  // Without an address, everyone is the same client.
  for (let i = 0; i < 32; i++) assert.equal((await send(null, 100 + i)).status, 201);
  assert.equal((await send(null, 200)).status, 429);
  const saved = [...store.blobs.values()][0].value;
  assert.doesNotMatch(saved, /203\.0\.113/);
  assert.equal(Object.keys(JSON.parse(saved).clients).length, 3);
});

test('a client share is bounded in bytes, and a readable copy is not another report', async () => {
  const reserve = createBudget(bucket(), () => new Date('2026-12-05T00:00:00Z'));
  const large = 2 * 1024 * 1024;
  for (let i = 0; i < 3; i++) assert.equal(await reserve(large, 'a'), true);
  assert.equal(await reserve(large, 'a', false), true);
  assert.equal(await reserve(1, 'a'), false);
  assert.equal(await reserve(1, 'b'), true);
  for (let i = 0; i < 31; i++) assert.equal(await reserve(1, 'b'), true);
  assert.equal(await reserve(1, 'b'), false);
  assert.equal(await reserve(1, 'b', false), true);
});

test('a bucket written before clients had shares still counts', async () => {
  const store = bucket();
  store.blobs.set('diagnostics-budget/2026-12-05.json', { value: JSON.stringify({ count: 511, bytes: 10 }), etag: 'old' });
  const reserve = createBudget(store, () => new Date('2026-12-05T00:00:00Z'));
  assert.equal(await reserve(1, 'a'), true);
  assert.equal(await reserve(1, 'a'), false);
});

test('the readable copy is charged to the client that sent the report', async () => {
  const seen = [];
  const handler = createHandler(async () => {}, async () => true, published,
    async (...args) => { seen.push(args[3]); }, async () => false);
  await call(handler, { body: crash(), headers: { 'x-vercel-forwarded-for': '203.0.113.7' } });
  assert.deepEqual(seen, ['203.0.113.7']);
});

test('simultaneous first submissions charge and write once, without an unconfirmed receipt', async () => {
  const ledger = bucket();
  const kept = new Set();
  let begin, finish;
  const writing = new Promise(resolve => { begin = resolve; });
  const blocked = new Promise(resolve => { finish = resolve; });
  let writes = 0;
  const store = async path => { writes++; begin(); await blocked; kept.add(path); };
  const handlers = Array.from({ length: 2 }, () => createHandler(store,
    createBudget(ledger), published, async () => {}, async path => kept.has(path)));
  const first = call(handlers[0], { body: crash() });
  await writing;
  assert.equal((await call(handlers[1], { body: crash() })).status, 503);
  assert.equal(writes, 1);
  finish();
  assert.equal((await first).status, 201);
  assert.equal((await call(handlers[1], { body: crash() })).status, 201);
  const state = JSON.parse([...ledger.blobs.values()][0].value);
  assert.equal(state.count, 1);
  assert.equal(state.bytes, Buffer.byteLength(JSON.stringify(crash())));
  assert.equal(writes, 1);
});

test('failed writes retain the claim until expiry and retries consume allowance', async () => {
  const ledger = bucket();
  let today = new Date('2026-12-05T00:00:00Z');
  const reserve = createBudget(ledger, () => today);
  let attempts = 0;
  const handler = createHandler(async () => { if (++attempts === 1) throw Error('failed'); },
    reserve, published, async () => {}, async () => false);
  assert.equal((await call(handler, { body: crash() })).status, 503);
  assert.equal((await call(handler, { body: crash() })).status, 503);
  assert.equal(attempts, 1);
  assert.equal(JSON.parse([...ledger.blobs.values()][0].value).count, 1);
  today = new Date(today.getTime() + 10 * 60 * 1000);
  assert.equal((await call(handler, { body: crash() })).status, 201);
  assert.equal(attempts, 2);
  assert.equal(JSON.parse([...ledger.blobs.values()][0].value).count, 2);
});

test('a kept report short circuits duplicates while its readable copy is pending', async () => {
  const ledger = bucket();
  const reserve = createBudget(ledger);
  const kept = new Set();
  let writes = 0, annotations = 0;
  let naming, finish;
  const started = new Promise(resolve => { naming = resolve; });
  const blocked = new Promise(resolve => { finish = resolve; });
  const handler = createHandler(async path => { writes++; kept.add(path); }, reserve, published,
    async () => { annotations++; naming(); await blocked; }, async path => kept.has(path));
  const first = call(handler, { body: crash() });
  await started;
  assert.equal((await call(handler, { body: crash() })).status, 201);
  assert.equal(writes, 1);
  assert.equal(annotations, 1);
  assert.equal(JSON.parse([...ledger.blobs.values()][0].value).count, 1);
  finish();
  assert.equal((await first).status, 201);
});
