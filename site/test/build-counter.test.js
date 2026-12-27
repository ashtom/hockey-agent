process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import test from 'node:test';
import { BlobPreconditionFailedError } from '@vercel/blob';
import { createCounter } from '../lib/build-counter.js';
import { createHandler } from '../api/build-number.js';

function storage(initial = 2) {
  let state = { build_number: initial, reservations: {} }, version = 1;
  return {
    writes: 0,
    async get(path, options) {
      assert.equal(options.useCache, false);
      assert.equal(options.access, 'private');
      return { statusCode: 200, stream: new Response(JSON.stringify(state)).body,
        blob: { etag: String(version) } };
    },
    async put(path, value, options) {
      if (options.ifMatch !== String(version)) throw new BlobPreconditionFailedError();
      state = JSON.parse(value);
      version++;
      this.writes++;
    },
  };
}
const noWait = async () => {};

test('compressed read validators cannot break conditional reservations', async () => {
  const previousKey = randomUUID(), key = randomUUID();
  let state = { build_number: 26, reservations: { [previousKey]: 25 } }, version = 1, writes = 0;
  const counter = createCounter({
    async get(path, options) {
      const strongETag = `"version-${version}"`;
      // The Blob HTTP endpoint weakens the validator for compressed responses.
      const etag = options.headers?.['Accept-Encoding'] === 'identity' ? strongETag : `W/${strongETag}`;
      return { statusCode: 200, stream: new Response(JSON.stringify(state)).body, blob: { etag } };
    },
    async put(path, value, options) {
      if (options.ifMatch !== `"version-${version}"`) throw new BlobPreconditionFailedError();
      state = JSON.parse(value); version++; writes++;
    },
  }, noWait);
  assert.equal(await counter.reserve(key), 27);
  assert.equal(await counter.reserve(key), 27);
  assert.equal(await counter.reserve(previousKey), 25);
  assert.equal(await counter.current(), 27);
  assert.equal(writes, 1);
});

test('concurrent agents receive unique numbers and reads see the high water mark', async () => {
  const store = storage();
  const a = createCounter(store, noWait), b = createCounter(store, noWait);
  const builds = await Promise.all(Array.from({ length: 8 }, (_, i) => (i % 2 ? a : b).reserve(randomUUID())));
  assert.deepEqual(builds.sort((a,b) => a-b), [3,4,5,6,7,8,9,10]);
  assert.equal(await a.current(), 10);
});

test('same key, concurrent retry and new function instance reserve only once', async () => {
  const store = storage(), key = randomUUID();
  const results = await Promise.all(Array.from({length: 6}, () => createCounter(store, noWait).reserve(key)));
  assert.deepEqual(results, [3,3,3,3,3,3]);
  assert.equal(store.writes, 1);
  assert.equal(await createCounter(store).reserve(key), 3);
});

test('a response lost after storage committed is safe to retry', async () => {
  const store = storage(), original = store.put.bind(store), key = randomUUID();
  store.put = async (...args) => { await original(...args); throw new Error('lost response'); };
  await assert.rejects(createCounter(store).reserve(key), /lost response/);
  assert.equal(await createCounter(store).reserve(key), 3);
  assert.equal(store.writes, 1);
});

test('missing or corrupted storage cannot reset the counter', async () => {
  await assert.rejects(createCounter({get: async () => null}).reserve(randomUUID()), /not initialized/);
  await assert.rejects(createCounter(storage(-1)).current(), /invalid/);
});

test('integer CFBundleVersion limit cannot wrap or allocate invalid numbers', async () => {
  const counter = createCounter(storage(9998));
  const key = randomUUID();
  assert.equal(await counter.reserve(key), 9999);
  await assert.rejects(counter.reserve(randomUUID()), /limit/);
  assert.equal(await counter.reserve(key), 9999);
});

async function request(method, headers = {}, counter = createCounter(storage()), token = 'test-secret') {
  const result = { headers: {} };
  const response = {
    setHeader(k,v) { result.headers[k] = v; },
    status(status) { result.status = status; return this; },
    json(body) { result.body = body; return result; },
  };
  return createHandler(counter, () => token)({ method, headers }, response);
}

test('public read, authorized write, no cache and same-key replay', async () => {
  const counter = createCounter(storage());
  assert.equal((await request('GET', {}, counter)).body.build_number, 2);
  const headers = {authorization:'Bearer test-secret', 'idempotency-key':randomUUID()};
  for (let i=0;i<2;i++) {
    const result = await request('POST', headers, counter);
    assert.equal(result.status, 200);
    assert.equal(result.headers['Cache-Control'], 'no-store');
    assert.deepEqual(result.body, {build_number:3});
  }
});

test('invalid authorization and keys never touch storage', async () => {
  const counter = {reserve: () => assert.fail('must not reserve')};
  assert.equal((await request('POST', {}, counter)).status, 401);
  assert.equal((await request('POST', {authorization:'Bearer wrong'}, counter)).status, 401);
  assert.equal((await request('POST', {authorization:'Bearer test-secret'}, counter)).status, 400);
  assert.equal((await request('POST', {}, counter, '')).status, 503);
  assert.equal((await request('DELETE', {}, counter)).status, 405);
});

test('storage error details are not disclosed', async () => {
  const result = await request('GET', {}, {current: () => {throw new Error('secret credentials');}});
  assert.equal(result.status, 503);
  assert.ok(!JSON.stringify(result).includes('secret credentials'));
});
