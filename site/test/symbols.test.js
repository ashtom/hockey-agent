process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler as statusHandler } from '../api/symbol-status.js';
import { createHandler, MAXIMUM_BYTES, MAXIMUM_MAP_BYTES, SYMBOLS_PATH } from '../api/symbols.js';

const PATH = 'symbols/build-42-0123456789ab.dSYMs.zip';
function call(handler, { method = 'POST', authorization = 'Bearer secret', body, query } = {}) {
  const result = { headers: {} };
  const response = {
    setHeader(name, value) { result.headers[name] = value; },
    status(code) { result.status = code; return { json(value) { result.body = value; return result; } }; },
  };
  return handler({ method, headers: { authorization }, body, query }, response).then(() => result);
}
const request = (pathname = PATH, type = 'blob.generate-client-token') =>
  ({ type, payload: { pathname, clientPayload: null, multipart: true } });

test('a build token holder gets a private, single-use upload for that build', async () => {
  let options;
  const issue = async (input) => { options = await input.onBeforeGenerateToken(input.body.payload.pathname, null, true);
    return { type: 'blob.generate-client-token', clientToken: 'client' }; };
  const result = await call(createHandler(issue, () => 'secret'), { body: JSON.stringify(request()) });
  assert.equal(result.status, 200);
  assert.equal(result.body.clientToken, 'client');
  assert.deepEqual(options, { allowedContentTypes: ['application/zip'], maximumSizeInBytes: MAXIMUM_BYTES,
    addRandomSuffix: false, allowOverwrite: false });
  assert.equal(result.headers['Cache-Control'], 'no-store');
});

test('no token is issued without the build token', async () => {
  const issue = async () => assert.fail('must not issue');
  for (const authorization of [null, 42, '', 'Bearer wrong', 'Bearer secrets', 'secret']) {
    assert.equal((await call(createHandler(issue, () => 'secret'), { authorization, body: request() })).status, 401);
  }
  assert.equal((await call(createHandler(issue, () => undefined), { body: request() })).status, 503);
  assert.equal((await call(createHandler(issue, () => 'secret'), { method: 'GET' })).status, 405);
});

test('only a build symbols path can be written, and nothing but token requests is served', async () => {
  const issue = async () => assert.fail('must not issue');
  const handler = createHandler(issue, () => 'secret');
  for (const pathname of ['build-number.json', 'releases.json', 'symbols/../build-number.json', 'symbols/build-0-0123456789ab.dSYMs.zip',
    'symbols/build-42-0123456789ab.dSYMs.zip.exe', 'symbols/build-42-ZZZZ56789ab0.dSYMs.zip', '/symbols/build-42-0123456789ab.dSYMs.zip']) {
    assert.equal(SYMBOLS_PATH.test(pathname), false, pathname);
    assert.equal((await call(handler, { body: request(pathname) })).status, 400, pathname);
  }
  assert.equal((await call(handler, { body: request(PATH, 'blob.upload-completed') })).status, 400);
  assert.equal((await call(handler, { body: 'not json' })).status, 400);
});

test('a storage failure is reported without its details', async () => {
  const result = await call(createHandler(async () => { throw new Error('token vercel_blob_rw_x'); }, () => 'secret'), { body: request() });
  assert.equal(result.status, 503);
  assert.doesNotMatch(JSON.stringify(result.body), /vercel_blob/);
});

test('a symbol map is uploaded by its binary and may be written again', async () => {
  let options;
  const issue = async (input) => { options = await input.onBeforeGenerateToken(input.body.payload.pathname, null, true);
    return { type: 'blob.generate-client-token', clientToken: 'client' }; };
  const handler = createHandler(issue, () => 'secret');
  const result = await call(handler, { body: request('symbolmaps/70B89F27-1634-3580-A695-57CDB41D7743.json.gz') });
  assert.equal(result.status, 200);
  assert.deepEqual(options, { allowedContentTypes: ['application/gzip'], maximumSizeInBytes: MAXIMUM_MAP_BYTES,
    addRandomSuffix: false, allowOverwrite: true });
  const refuse = createHandler(async () => assert.fail('must not issue'), () => 'secret');
  for (const pathname of ['symbolmaps/x.json.gz', 'symbolmaps/70b89f27-1634-3580-a695-57cdb41d7743.json.gz',
    'symbolmaps/70B89F27-1634-3580-A695-57CDB41D7743.json', 'diagnostics/70B89F27-1634-3580-A695-57CDB41D7743.json.gz']) {
    assert.equal((await call(refuse, { body: request(pathname) })).status, 400, pathname);
  }
});

test('symbol status validates one private path and distinguishes absence from storage failure', async () => {
  const checked = [];
  const handler = statusHandler({ head: async path => { checked.push(path); return { size: 123 }; } }, () => 'secret');
  for (const authorization of [null, 42, ['Bearer secret'], 'Bearer wrong']) {
    assert.equal((await call(handler, { method: 'GET', authorization, query: { pathname: PATH } })).status, 401);
  }
  for (const pathname of [undefined, [PATH], 'releases.json']) {
    assert.equal((await call(handler, { method: 'GET', query: { pathname } })).status, 400);
  }
  assert.deepEqual(checked, []);
  const found = await call(handler, { method: 'GET', query: { pathname: PATH } });
  assert.equal(found.status, 200);
  assert.deepEqual(found.body, { exists: true, size_bytes: 123 });
  assert.equal(found.headers['Cache-Control'], 'no-store');
  assert.deepEqual(checked, [PATH]);
  for (const [name, status, body] of [
    ['BlobNotFoundError', 200, { exists: false }],
    ['Error', 503, { error: 'Storage unavailable' }],
  ]) {
    const failed = statusHandler({ head: async () => { const error = new Error('private storage details'); error.name = name; throw error; } }, () => 'secret');
    const result = await call(failed, { method: 'GET', query: { pathname: PATH } });
    assert.equal(result.status, status);
    assert.deepEqual(result.body, body);
  }
});
