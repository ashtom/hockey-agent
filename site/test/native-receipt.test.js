import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import test from 'node:test';
process.env.APP_BUNDLE_IDS = 'test.app';
const { createHandler } = await import('../api/diagnostics.js');
const fixture = JSON.parse(await readFile(new URL('../../native/Tests/BetaDiagnosticsTests/Fixtures/diagnostics-receipt.json', import.meta.url), 'utf8'));
for (const duplicate of [false, true]) {
  test(`actual diagnostics receipt matches native fixture, duplicate=${duplicate}`, async () => {
    const handler = createHandler(async () => {}, async () => true, async () => ['3'], async () => {}, async () => duplicate);
    const response = await handler(new Request('https://fixture.invalid/api/diagnostics', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: fixture.requestUTF8,
    }));
    assert.equal(response.status, fixture.status);
    assert.equal(await response.text(), fixture.responseUTF8);
  });
}
