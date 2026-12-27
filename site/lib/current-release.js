import { readFile } from 'node:fs/promises';
import { releaseMetadata } from './release-history.js';

// Generated alongside this module and explicitly included in both API bundles.
// Neither a query parameter nor caller-supplied metadata can choose a redirect.
export async function currentRelease() {
  const value = JSON.parse(await readFile(new URL('./current-release.json', import.meta.url), 'utf8'));
  return value === null ? null : releaseMetadata(value);
}
