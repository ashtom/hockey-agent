process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { BlobPreconditionFailedError } from '@vercel/blob';
import { createReleaseHistory, HISTORY_PATH, releaseMetadata } from '../lib/release-history.js';
import { createHandler as releaseHandler } from '../api/releases.js';
import { createHandler as downloadHandler } from '../api/download.js';

const now = '2026-11-28T10:00:00.000Z';
const clock = () => new Date(now), noWait = async () => {};
function release(build = '34', hash = 'a'.repeat(64)) {
  return { ios:true, bundle_identifier: 'com.example.app', version: '0.1.0', build_number: build,
    minimum_os_version: '26.0', published_at: '2026-11-28T09:00:00+00:00',
    sha256: hash, ipa: `app-${hash.slice(0, 16)}.ipa`, manifest: `manifest-${hash.slice(0, 16)}.plist`,
    size_bytes: 54167096, source_commit: null, notes: ['Improved filters and search.'] };
}
function storage(initial = null) {
  let state = initial, version = initial ? 1 : 0;
  return {
    writes: 0,
    async get(path, options) {
      assert.equal(path, HISTORY_PATH);
      assert.equal(options.useCache, false);
      assert.equal(options.access, 'private');
      assert.equal(options.headers['Accept-Encoding'], 'identity');
      if (!state) return null;
      return { statusCode: 200, stream: new Response(JSON.stringify(state)).body,
        blob: { etag: `"${version}"` } };
    },
    async put(path, value, options) {
      assert.equal(path, HISTORY_PATH);
      assert.equal(options.access, 'private');
      assert.equal(options.addRandomSuffix, false);
      if (state && options.allowOverwrite === false) throw new Error('Blob already exists');
      if (state && options.ifMatch !== `"${version}"`) throw new BlobPreconditionFailedError();
      assert.equal(options.allowOverwrite, Boolean(state));
      state = JSON.parse(value); version++; this.writes++;
    },
    state: () => structuredClone(state),
  };
}
const history = store => createReleaseHistory(store, noWait, clock);

test('first public read seeds trusted current release once, preserving unknown historical totals', async () => {
  const store = storage(), current = release(), old = release('33', 'b'.repeat(64));
  const initial = await history(store).list(current);
  assert.equal(initial.latest_build_number, '34');
  assert.equal(initial.releases[0].download_count, 0);
  assert.equal(initial.releases[0].download_tracking_started_at, now);
  await history(store).register([old, current], current);
  const read = await history(store).list(current);
  assert.deepEqual(read.releases.map(r => r.build_number), ['34', '33']);
  assert.equal(read.releases[1].download_count, null);
  assert.equal(read.releases[1].download_tracking_started_at, null);
  assert.equal(store.writes, 2);
});

test('concurrent catalog creation and downloads cannot overwrite each other', async () => {
  const store = storage(), current = release();
  const counts = await Promise.all(Array.from({ length: 10 }, () => history(store).recordDownload(current)));
  assert.deepEqual(counts.sort((a, b) => a - b), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.equal((await history(store).list(current)).releases[0].download_count, 10);
});

test('idempotent registration, notes corrections and concurrent downloads preserve counts', async () => {
  const store = storage(), current = release();
  await history(store).list(current);
  const edited = { ...current, source_commit: 'c'.repeat(40), notes: ['Corrected release notes.'] };
  await Promise.all([history(store).recordDownload(current), history(store).register([edited], current),
    history(store).recordDownload(current)]);
  await history(store).register([edited], current);
  // An older function deployment must not overwrite the stored notes or source.
  const entry = (await history(store).list(current)).releases[0];
  assert.equal(entry.download_count, 2);
  assert.equal(entry.download_tracking_started_at, now);
  assert.deepEqual(entry.notes, edited.notes);
  assert.equal(entry.source_commit, edited.source_commit);
  await history(store).register([{ ...current, notes: [] }], current);
  assert.equal((await history(store).list(current)).releases[0].source_commit, edited.source_commit);
});

test('auth registration rejects changed artifact identity and known source without partial writes', async () => {
  const store = storage(), current = { ...release(), source_commit: 'c'.repeat(40) };
  await history(store).list(current);
  for (const changed of [{ ...current, size_bytes: 1 }, { ...current, published_at: now },
    { ...current, source_commit: 'd'.repeat(40) }, release('34', 'e'.repeat(64))]) {
    await assert.rejects(history(store).register([release('33'), changed], current), /different artifact/);
  }
  assert.equal(store.writes, 1);
  assert.equal((await history(store).list(current)).releases.length, 1);
});

test('corrupted storage is never reset and underlying failures do not become empty history', async () => {
  for (const bad of [{}, { schema_version: 1, releases: [{}] },
    { schema_version: 1, releases: [{ ...release(), download_count: -1, download_tracking_started_at: now }] },
    { schema_version: 1, releases: [{ ...release(), download_count: null, download_tracking_started_at: now }] }]) {
    const store = storage(bad);
    await assert.rejects(history(store).list(release()), /state is invalid/);
    assert.equal(store.writes, 0);
  }
  await assert.rejects(history({ get: async () => { throw new Error('credential secret'); } }).list(release()), /credential secret/);
});

test('conditional update contention is bounded and cannot pretend a count was recorded', async () => {
  const store = storage();
  await history(store).list(release());
  let attempts = 0;
  store.put = async () => { attempts++; throw new BlobPreconditionFailedError(); };
  await assert.rejects(history(store).recordDownload(release()), /busy/);
  assert.equal(attempts, 16);
  assert.equal(store.state().releases[0].download_count, 0);
});

test('metadata constrains filenames, identity, dates, sizes and plain notes', () => {
  assert.deepEqual(releaseMetadata({ ...release(), download_count: 99, unknown: true }), release());
  for (const invalid of [{ build_number: '034' }, { build_number: 34 }, { ipa: '//evil.test/ExampleApp.ipa' },
    { manifest: '../manifest.plist' }, { sha256: 'x'.repeat(64) }, { published_at: 'yesterday' },
    { size_bytes: -1 }, { size_bytes: 1.5 }, { notes: [''] }, { notes: ['x'.repeat(2001)] },
    { source_commit: 'main' }, { bundle_identifier: 'other.app' }]) {
    assert.throws(() => releaseMetadata({ ...release(), ...invalid }), /metadata is invalid/);
  }
});

async function invoke(handler, method, { headers = {}, query = {}, body } = {}) {
  const result = { headers: {} };
  const response = {
    setHeader(key, value) { result.headers[key] = value; },
    status(value) { result.status = value; return this; },
    json(value) { result.body = value; return result; },
    end() { return result; },
  };
  return handler({ method, headers, query, body }, response);
}

test('release API serves history and accepts authenticated retryable registration', async () => {
  const store = storage(), current = release();
  const handler = releaseHandler(history(store), async () => current, () => 'test-secret');
  const initial = await invoke(handler, 'GET');
  assert.equal(initial.status, 200);
  assert.equal(initial.headers['Cache-Control'], 'no-store');
  for (let i = 0; i < 2; i++) {
    const response = await invoke(handler, 'POST', { headers: { authorization: 'Bearer test-secret' },
      body: JSON.stringify({ releases: [release('33'), current] }) });
    assert.equal(response.status, 200);
    assert.equal(response.body.releases.length, 2);
  }
  assert.equal(store.writes, 2);
});

test('unauthorized or malformed requests cannot touch release storage or expose credentials', async () => {
  const counter = { register() { assert.fail('must not write'); } };
  const handler = releaseHandler(counter, () => { assert.fail('must not read current'); }, () => 'test-secret');
  for (const authorization of [undefined, 'Bearer wrong', ['Bearer test-secret']]) {
    assert.equal((await invoke(handler, 'POST', { headers: { authorization } })).status, 401);
  }
  assert.equal((await invoke(handler, 'DELETE')).status, 405);
  const missing = releaseHandler(counter, () => release(), () => '');
  assert.equal((await invoke(missing, 'POST')).status, 503);
  const failing = releaseHandler({ list() { throw new Error('credential secret'); } }, async () => release());
  const response = await invoke(failing, 'GET');
  assert.equal(response.status, 503);
  assert.ok(!JSON.stringify(response).includes('credential secret'));
});

test('download GET records a request and redirects only to the trusted current artifact', async () => {
  const store = storage(), current = release(), handler = downloadHandler(history(store), async () => current);
  const response = await invoke(handler, 'GET', { query: { build: '34', url: 'https://evil.test/' } });
  assert.equal(response.status, 302);
  assert.equal(response.headers.Location, '/' + current.ipa);
  assert.equal(response.headers['X-Download-Tracking'], 'recorded');
  assert.equal(response.headers['Cache-Control'], 'no-store');
  assert.equal((await history(store).list(current)).releases[0].download_count, 1);
});

test('HEAD probes, unsupported builds and invalid methods do not create or increment metrics', async () => {
  const store = storage(), handler = downloadHandler(history(store), async () => release());
  assert.equal((await invoke(handler, 'HEAD', { query: { build: '34' } })).status, 302);
  assert.equal((await invoke(handler, 'GET', { query: { build: '33' } })).status, 404);
  assert.equal((await invoke(handler, 'POST', { query: { build: '34' } })).status, 405);
  for (const build of [undefined, ['34', '35'], '../34', '034', '//evil.test']) {
    assert.equal((await invoke(handler, 'GET', { query: { build } })).status, 400);
  }
  assert.equal(store.writes, 0);
});

test('Mac ZIP and unchanged OTA route count GETs only; missing and invalid platforms do not count', async () => {
  const store = storage(), ios = { ...release(), source_commit: 'c'.repeat(40) };
  const macos = { bundle_identifier: ios.bundle_identifier, version: ios.version, build_number: ios.build_number,
    source_commit: ios.source_commit, minimum_os_version: '26.0', architectures: ['x86_64', 'arm64'],
    sha256: 'b'.repeat(64), zip: `app-mac-${'b'.repeat(16)}.zip`, size_bytes: 43210 };
  const dual = { ...ios, macos }, handler = downloadHandler(history(store), async () => dual);
  const legacyHandler = downloadHandler(history(store), async () => ios);
  const request = (method, query, target = handler) => invoke(target, method, { query: { build: '34', ...query } });
  assert.equal((await request('HEAD', { platform: 'mac' })).headers.Location, '/' + macos.zip);
  assert.equal((await request('HEAD', {})).headers.Location, '/' + ios.ipa);
  assert.equal((await request('GET', { platform: 'mac' }, legacyHandler)).status, 404);
  for (const platform of ['', 'windows', ['mac', 'ios']]) assert.equal((await request('GET', { platform })).status, 400);
  assert.equal(store.writes, 0);
  // An existing single-platform build may already have a nonzero counter when
  // the verified Mac package is added. Concurrent notes and requests retain it.
  assert.equal((await request('GET', {}, legacyHandler)).headers.Location, '/' + ios.ipa);
  const response = await request('GET', { platform: 'mac' });
  assert.equal(response.headers.Location, '/' + macos.zip);
  assert.equal(response.headers['X-Download-Tracking'], 'recorded');
  await Promise.all([history(store).register([ios], dual), request('GET', {}), request('GET', { platform: 'mac' }),
    request('HEAD', { platform: 'mac' }), request('GET', {}, legacyHandler)]);
  const result = await history(store).list(dual);
  assert.equal(result.releases[0].download_count, 5);
  assert.equal(result.releases[0].download_tracking_started_at, now);
  assert.deepEqual(result.releases[0].macos.architectures, ['arm64', 'x86_64']);
  await assert.rejects(history(store).register([{ ...dual, macos: { ...macos, size_bytes: 43211 } }], dual), /different artifact/);
  for (const changed of [{ zip: '//other.example/file.zip' }, { sha256: ios.sha256 },
    { source_commit: 'd'.repeat(40) }, { build_number: '33' }, { architectures: [] }]) {
    assert.throws(() => releaseMetadata({ ...dual, macos: { ...macos, ...changed } }), /Mac release/);
  }
});

test('analytics outage cannot prevent a valid download or leak storage secrets', async () => {
  const handler = downloadHandler({ recordDownload() { throw new Error('credential secret'); } }, async () => release());
  const response = await invoke(handler, 'GET', { query: { build: '34' } });
  assert.equal(response.status, 302);
  assert.equal(response.headers.Location, '/' + release().ipa);
  assert.equal(response.headers['X-Download-Tracking'], 'unavailable');
  assert.ok(!JSON.stringify(response).includes('credential secret'));
});

test('invalid deployment metadata cannot be used as an open redirect', async () => {
  const handler = downloadHandler({ recordDownload() { assert.fail('must not count'); } },
    async () => ({ ...release(), ipa: '//evil.test/file.ipa' }));
  const response = await invoke(handler, 'GET', { query: { build: '34' } });
  assert.equal(response.status, 400);
  assert.equal(response.headers.Location, undefined);
});

test('legacy ios defaults normalize without resetting persisted artifact identity', async () => {
  const legacy=release();delete legacy.ios;
  assert.equal(releaseMetadata(legacy).ios,true);
  const store=storage({schema_version:1,releases:[{...legacy,download_count:7,download_tracking_started_at:now}]});
  const result=await history(store).list({...legacy,ios:true});
  assert.equal(result.releases[0].download_count,7);
  for(const invalid of [null,'false',0])assert.throws(()=>releaseMetadata({...legacy,ios:invalid}));
});
test('different platform identities and Mac-only history validate independently', () => {
  const previous=process.env.APP_BUNDLE_IDS;process.env.APP_BUNDLE_IDS='com.example.phone,com.example.mac';
  try {
    const mac={bundle_identifier:'com.example.mac',version:'9.0',build_number:'34',source_commit:'a'.repeat(40),sha256:'b'.repeat(64),zip:'app-mac-'+ 'b'.repeat(16)+'.zip',size_bytes:500,minimum_os_version:'14',architectures:['x86_64','arm64']};
    const dual={...release(),bundle_identifier:'com.example.phone',source_commit:'a'.repeat(40),macos:mac};
    assert.equal(releaseMetadata(dual).macos.version,'9.0');
    const only={...dual,ios:false,bundle_identifier:mac.bundle_identifier,version:mac.version,minimum_os_version:mac.minimum_os_version,ipa:mac.zip,sha256:mac.sha256,manifest:'manifest-'+ 'b'.repeat(16)+'.plist',size_bytes:mac.size_bytes};
    assert.equal(releaseMetadata(only).ios,false);
    assert.equal(releaseMetadata(only).macos.bundle_identifier,'com.example.mac');
    assert.throws(()=>releaseMetadata({...dual,published_at:'2026-02-31T10:00:00+00:00'}));
    assert.throws(()=>releaseMetadata({...dual,size_bytes:1073741825}));
  } finally {process.env.APP_BUNDLE_IDS=previous;}
});
