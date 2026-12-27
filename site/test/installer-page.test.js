process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import test from 'node:test';
import assert from 'node:assert/strict';
import { formatLocalDate, formatFileSize, formatDownloadCount, sortReleases, mergeReleases } from '../public/installer.js';

test('release dates use the visitor timezone, including a different local calendar day', () => {
  const date = '2026-11-28T01:30:00+00:00';
  assert.equal(formatLocalDate(date, 'en-US', 'America/Los_Angeles'), 'Nov 27, 2026, 5:30 PM');
  assert.equal(formatLocalDate(date, 'en-GB', 'Europe/Berlin'), '28 Nov 2026, 02:30');
  for (const unavailable of [null, undefined, '', 'not a date']) assert.equal(formatLocalDate(unavailable), null);
});

test('file size uses recorded bytes and does not invent missing sizes', () => {
  assert.equal(formatFileSize(54167096, 'en-US'), '54.2 MB');
  assert.equal(formatFileSize(0, 'en-US'), '0 B');
  assert.equal(formatFileSize(1500, 'de-DE'), '1,5 KB');
  for (const unavailable of [null, undefined, -1, '1000']) assert.equal(formatFileSize(unavailable), null);
});

test('a missing or failed counter is distinct from a recorded zero', () => {
  assert.equal(formatDownloadCount(0, 'en-US'), '0');
  assert.equal(formatDownloadCount(1234, 'en-US'), '1,234');
  for (const unavailable of [null, undefined, -1, '0', NaN]) assert.equal(formatDownloadCount(unavailable), 'Unavailable');
});

test('version history orders numeric builds rather than publication or string order', () => {
  const history = [{ build_number: '9' }, { build_number: '34' }, { build_number: '10' }];
  assert.deepEqual(sortReleases(history).map(release => release.build_number), ['34', '10', '9']);
  assert.deepEqual(history.map(release => release.build_number), ['9', '34', '10']);
});

test('API refresh preserves backfilled history while replacing authoritative current counts', () => {
  const first = [{ build_number: '34', notes: ['Current'] }, { build_number: '33', notes: ['Older'] }];
  const refreshed = mergeReleases(first, [{ build_number: '34', notes: ['Current'], download_count: 7 }]);
  assert.deepEqual(refreshed, [{ build_number: '34', notes: ['Current'], download_count: 7 }, { build_number: '33', notes: ['Older'] }]);
});
