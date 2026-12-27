process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { createHandler, renderCount } from '../api/installer.js';

const current = { build_number: '34', sha256: 'a'.repeat(64), notes: ['Keep </script> text inert.'] };
const timestamp = '2026-11-28T09:00:00.000Z';
function page() {
  return '<!doctype html><body data-current-build="34">'
    + '<dd data-current-download-count data-count-state="pending">—</dd>'
    + '<small data-current-tracking>Checking download count…</small>'
    + '<script type="application/json" id="release-data">'
    + JSON.stringify({ releases: [current, { build_number: '33', notes: ['Earlier build.'] }] }).replaceAll('<', '\\u003c')
    + '</script></body>';
}
function response() {
  return { headers: {}, statusCode: undefined, body: undefined,
    setHeader(key, value) { this.headers[key] = value; },
    status(code) { this.statusCode = code; return this; },
    end(body) { this.body = body; return this; } };
}
function metrics(count) {
  return { ...current, download_count: count, download_tracking_started_at: timestamp };
}

test('initial HTML contains the authoritative count, including zero, before JavaScript runs', async () => {
  for (const count of [0, 1234]) {
    const history = { async list(trusted) { assert.equal(trusted, current); return { releases: [metrics(count)] }; },
      recordDownload() { assert.fail('Reading the installer must not count a download'); } };
    const res = response();
    await createHandler(history, async () => current, async () => page())({ method: 'GET' }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.headers['Cache-Control'], 'no-store');
    assert.match(res.headers['Content-Type'], /^text\/html/);
    assert.ok(res.body.includes(`data-count-state="ready">${count.toLocaleString('en-US')}</dd>`));
    assert.ok(res.body.includes(`<time datetime="${timestamp}">`));
    const data = JSON.parse(res.body.match(/id="release-data">([\s\S]*?)<\/script>/)[1]);
    assert.equal(data.releases[0].download_count, count);
    assert.equal(data.releases[1].notes[0], 'Earlier build.');
    assert.equal(data.releases[0].notes[0], current.notes[0]);
    assert.ok(!res.body.includes('</script> text inert'));
  }
});

test('statistics errors preserve the install page and its honest pending state', async () => {
  const res = response(), fallback = page();
  await createHandler({ list: async () => { throw new Error('private storage diagnostics'); } },
    async () => current, async () => fallback)({ method: 'GET' }, res);
  assert.equal(res.statusCode, 200);
  assert.equal(res.body, fallback);
  assert.ok(!res.body.includes('private storage diagnostics'));
  assert.match(res.body, /data-count-state="pending">—<\/dd>/);
});

test('a stalled statistics lookup has a bounded deadline and does not prevent installation', async () => {
  const keepAlive = setTimeout(() => {}, 1000);
  try {
    const res = response();
    await createHandler({ list: () => new Promise(() => {}) }, async () => current,
      async () => page(), { timeoutMs: 5 })({ method: 'GET' }, res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.body, page());
  } finally { clearTimeout(keepAlive); }
});

test('another build or IPA cannot populate this page’s count', async () => {
  for (const wrong of [{ ...metrics(8), build_number: '35' }, { ...metrics(8), sha256: 'b'.repeat(64) }]) {
    const res = response();
    await createHandler({ list: async () => ({ releases: [wrong] }) }, async () => current,
      async () => page())({ method: 'GET' }, res);
    assert.equal(res.body, page());
  }
});

test('malformed counts and tracking text cannot become executable HTML', () => {
  for (const count of [-1, null, '1', 1.5, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(renderCount(page(), metrics(count)), page());
  }
  const output = renderCount(page(), { ...metrics(1), download_tracking_started_at: '"><script>bad()</script>' });
  assert.ok(!output.includes('<script>bad()'));
  assert.match(output, /data-count-state="ready">1<\/dd>/);
});

test('HEAD returns headers without a response body or a download increment', async () => {
  const res = response();
  await createHandler({ list: async () => ({ releases: [metrics(3)] }) }, async () => current,
    async () => page())({ method: 'HEAD' }, res);
  assert.equal(res.statusCode, 200);
  assert.equal(res.body, undefined);
});

test('unsupported methods and a missing template return bounded generic errors', async () => {
  const res = response();
  await createHandler({}, () => assert.fail(), () => assert.fail())({ method: 'POST' }, res);
  assert.equal(res.statusCode, 405);
  assert.equal(res.headers.Allow, 'GET, HEAD');
  const missing = response();
  await createHandler({}, () => assert.fail(), async () => { throw new Error('private path'); })({ method: 'GET' }, missing);
  assert.equal(missing.statusCode, 503);
  assert.ok(!missing.body.includes('private path'));
});
