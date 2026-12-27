import { timingSafeEqual } from 'node:crypto';
import { get, list } from '@vercel/blob';
import { createMapLoader, parseReport, symbolicate } from '../lib/symbolicate.js';

const BUILD = /^[0-9]{1,4}(\.[0-9]{1,2}){0,2}$/;
const ID = /^[a-f0-9]{64}$/;
// A build's reports and their readable copies, 1,000 names a page.
const MAXIMUM_PAGES = 50;

// Reads stored diagnostic reports back, for whoever holds the build token.
//   GET /api/reports                     builds that have reports
//   GET /api/reports?build=42            that build's reports, newest first
//   GET /api/reports?build=42&id=<id>    one report, its app frames named
// Frames are named on every read, so a report received before its build's symbols were
// uploaded becomes readable once they are.
export function createHandler(storage = { get, list }, loadMap = createMapLoader(storage.get), token = () => process.env.OTA_BUILD_TOKEN) {
  return async function handle(request) {
    const send = (status, data, headers = {}) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store', ...headers } });
    if (request.method !== 'GET') return send(405, { error: 'Use GET to read diagnostic reports.' }, { Allow: 'GET' });
    const secret = token();
    if (!secret) return send(503, { error: 'Reading reports is not configured.' });
    const expected = Buffer.from(`Bearer ${secret}`);
    const supplied = Buffer.from(request.headers.get('authorization') ?? '');
    if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) {
      return send(401, { error: 'A valid bearer token is required.' });
    }
    const query = new URL(request.url).searchParams;
    const build = query.get('build'), id = query.get('id');
    if ((build !== null && !BUILD.test(build)) || (id !== null && (!ID.test(id) || build === null))) {
      return send(400, { error: 'Name a build, or a build and a report id.' });
    }
    try {
      if (build === null) {
        const builds = new Set();
        let cursor;
        do {
          const page = await storage.list({ prefix: 'diagnostics/', mode: 'folded', limit: 1000, cursor });
          for (const folder of page.folders ?? []) {
            const number = /^diagnostics\/build-([0-9.]+)\/$/.exec(folder)?.[1];
            if (number && BUILD.test(number)) builds.add(number);
          }
          cursor = page.hasMore ? page.cursor : undefined;
        } while (cursor);
        return send(200, { builds: [...builds].sort((a, b) => b.localeCompare(a, 'en', { numeric: true })) });
      }
      if (id === null) {
        // Storage lists by name, and a report's readable copy sits beside it: every page is
        // read before sorting, so "newest first" holds for the whole build.
        const reports = [];
        let cursor, pages = 0, more = false;
        do {
          const page = await storage.list({ prefix: `diagnostics/build-${build}/`, limit: 1000, cursor });
          for (const blob of page.blobs) {
            const name = /\/([a-f0-9]{64})\.json$/.exec(blob.pathname)?.[1];
            if (name) reports.push({ id: name, bytes: blob.size, received: new Date(blob.uploadedAt).toISOString() });
          }
          cursor = page.cursor; more = page.hasMore === true && Boolean(cursor);
        } while (more && ++pages < MAXIMUM_PAGES);
        return send(200, { build, reports: reports.sort((a, b) => b.received.localeCompare(a.received)), truncated: more });
      }
      const found = await storage.get(`diagnostics/build-${build}/${id}.json`, { access: 'private', useCache: false });
      if (!found) return send(404, { error: 'No such report.' });
      if (found.statusCode !== 200) throw new Error('Unreadable report');
      const report = parseReport(await new Response(found.stream).text());
      return send(200, await symbolicate(report, loadMap));
    } catch {
      return send(503, { error: 'Reports are unavailable; retry the request.' });
    }
  };
}

export default { fetch: createHandler() };
