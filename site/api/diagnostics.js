import { createHash } from 'node:crypto';
import { get, head, put, BlobPreconditionFailedError } from '@vercel/blob';
import { readFile } from 'node:fs/promises';
import { createAnnotator, parseReport } from '../lib/symbolicate.js';

export const MAXIMUM_BYTES = 2 * 1024 * 1024;
const ANNOTATION_MILLISECONDS = 5000;
const CLAIM_MILLISECONDS = 10 * 60 * 1000;
const CLIENT_REPORTS = 32;
const CLIENT_BYTES = 8 * 1024 * 1024;
const KINDS = ['crashDiagnostics', 'hangDiagnostics', 'cpuExceptionDiagnostics', 'diskWriteExceptionDiagnostics', 'appLaunchDiagnostics'];
const BUILD = /^[0-9]{1,4}(\.[0-9]{1,2}){0,2}$/;

// The build a report belongs to, or null when the body is not one of the app's system
// diagnostic reports (MetricKit's `MXDiagnosticPayload` JSON).
export function reportBuild(report) {
  if (!report || typeof report !== 'object' || Array.isArray(report) || typeof report.timeStampEnd !== 'string') return null;
  const entries = KINDS.flatMap((kind) => (Array.isArray(report[kind]) ? report[kind] : []));
  if (entries.length === 0 || entries.length > 200) return null;
  let build = null;
  for (const entry of entries) {
    const meta = entry?.diagnosticMetaData;
    if (!Array.isArray(entry?.callStackTree?.callStacks)) return null;
    if (!meta || typeof meta !== 'object' || typeof meta.appBuildVersion !== 'string' || !BUILD.test(meta.appBuildVersion)) return null;
    if (meta.bundleIdentifier !== undefined && !(process.env.APP_BUNDLE_IDS || process.env.APP_BUNDLE_ID || '').split(',').filter(Boolean).includes(meta.bundleIdentifier)) return null;
    if (build !== null && build !== meta.appBuildVersion) return null;
    build = meta.appBuildVersion;
  }
  return build;
}

// A reservation can be skipped. Use the build numbers packaged from the release history.
async function publishedBuilds() {
  return JSON.parse(await readFile(new URL('../lib/published-builds.json', import.meta.url), 'utf8'));
}

// Reserve before writing, so simultaneous requests on different instances cannot overrun
// the shared allowance. Failed writes consume their reservation. A short-lived UTC bucket
// resets without a scheduled job. Each client has a share of it, kept in the same bucket under
// a short digest of the day and its address. The digest keeps keys small and changes daily; it
// does not hide the address from someone who can read the bucket and tries every address.
// Many addresses together can still use up the whole allowance.
// `report` is false for a readable copy, whose bytes count against the client but which is
// not another report.
export function createBudget(storage = { get, put }, now = () => new Date()) {
  async function update(day, change) {
    const path = `diagnostics-budget/${day}.json`;
    for (let attempt = 0; attempt < 4; attempt++) {
      const current = await storage.get(path, { access: 'private', useCache: false, headers: { 'Accept-Encoding': 'identity' } });
      if (current && (current.statusCode !== 200 || !current.blob?.etag)) throw new Error('Unreadable diagnostic allowance');
      const state = current ? await new Response(current.stream).json() : { count: 0, bytes: 0 };
      if (![state.count, state.bytes].every(n => Number.isSafeInteger(n) && n >= 0)) throw new Error('Invalid diagnostic allowance');
      const result = change(state);
      if (result === false) return false;
      try {
        await storage.put(path, JSON.stringify(state), {
          access: 'private', addRandomSuffix: false, allowOverwrite: !!current, ttlDays: 2,
          contentType: 'application/json', ...(current ? { ifMatch: current.blob.etag } : {}),
        });
        return result;
      } catch (error) {
        // A concurrent first write can create the bucket. Subsequent writes require its ETag.
        if (current && !(error instanceof BlobPreconditionFailedError)) throw error;
      }
    }
    throw new Error('Diagnostic allowance is busy');
  }
  return async function reserve(bytes, client, report = true, digest) {
    const day = now().toISOString().slice(0, 10);
    const key = createHash('sha256').update(`${day}\n${client}`).digest('hex').slice(0, 16);
    return update(day, (state) => {
      const claim = digest && state.reports?.[digest];
      if (claim) {
        if (!Number.isSafeInteger(claim.until)) throw new Error('Invalid diagnostic claim');
        if (claim.until > now().getTime()) throw new Error('Diagnostic report is being stored');
      }
      if (state.count >= 512 || state.bytes + bytes > 64 * 1024 * 1024) return false;
      const clients = state.clients ??= {};
      const share = clients[key] ?? { count: 0, bytes: 0 };
      if (![share.count, share.bytes].every(n => Number.isSafeInteger(n) && n >= 0)) throw new Error('Invalid diagnostic allowance');
      if ((report && share.count >= CLIENT_REPORTS) || share.bytes + bytes > CLIENT_BYTES) return false;
      clients[key] = { count: share.count + (report ? 1 : 0), bytes: share.bytes + bytes };
      state.count++;
      state.bytes += bytes;
      // At most 512 charged writes fit a day, so the in-flight map stays bounded. A crashed
      // worker expires in ten minutes. Retry attempts after failure or expiry still consume
      // allowance, retaining the shared cap even when storage repeatedly fails.
      if (digest) (state.reports ??= {})[digest] = { until: now().getTime() + CLAIM_MILLISECONDS };
      return true;
    });
  };
}

// Whether this report is already kept. When storage cannot say, it is treated as new.
async function isStored(path) {
  try { return Boolean(await head(path)); }
  catch { return false; }
}

// Vercel sets this from the connection and replaces whatever a client sends. Requests
// without it share one client's allowance.
const clientAddress = (request) => request.headers.get('x-vercel-forwarded-for') ?? '';

export function createHandler(store = put, reserve = createBudget(), published = publishedBuilds, annotate = createAnnotator(store, undefined, reserve), stored = isStored) {
  return async function handle(request) {
    const send = (status, data, headers = {}) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store', ...headers } });
    if (request.method !== 'POST') return send(405, { error: 'Use POST to send a diagnostic report.' }, { Allow: 'POST' });
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
      return send(415, { error: 'Send the report as application/json.' });
    }
    const tooLarge = () => send(413, { error: 'The report is too large.' });
    if (Number(request.headers.get('content-length')) > MAXIMUM_BYTES) return tooLarge();
    let report, bytes;
    try {
      const chunks = [];
      let size = 0;
      for await (const chunk of request.body ?? []) {
        size += chunk.length;
        if (size > MAXIMUM_BYTES) return tooLarge();
        chunks.push(chunk);
      }
      bytes = Buffer.concat(chunks, size);
      report = parseReport(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
    } catch { return send(400, { error: 'The report is not valid UTF-8 JSON.' }); }
    const build = reportBuild(report);
    if (!build) return send(400, { error: 'The body is not a diagnostic report of this app.' });
    let builds;
    try { builds = await published(); }
    catch { return send(503, { error: 'Diagnostics are unavailable; retry the request.' }); }
    // Not a permanent refusal: a site republished with an older build would turn real reports
    // away, so the app may try again. Checked before the allowance, which it must not consume.
    if (!builds.includes(build)) return send(409, { error: 'This site has not published that build.' });
    // Hash and retain the original bytes. Re-encoding parsed JSON rounds 64-bit exception codes.
    const id = createHash('sha256').update(bytes).digest('hex');
    const path = `diagnostics/build-${build}/${id}.json`;
    const client = clientAddress(request);
    try {
      // Sent before: already kept and named, so it costs nothing and nothing is written.
      if (await stored(path)) return send(201, { id });
      if (!await reserve(bytes.length, client, true, id)) return send(429, { error: 'Daily diagnostic allowance reached.' });
      await store(path, bytes, {
        access: 'private', addRandomSuffix: false, allowOverwrite: true, contentType: 'application/json', ttlDays: 30,
      });
    } catch {
      return send(503, { error: 'Diagnostics are unavailable; retry the request.' });
    }
    // The report is kept. Naming its frames is a convenience that must neither fail nor
    // hold up the receipt: reading a report names them again (`/api/reports`).
    let timer;
    await Promise.race([
      Promise.resolve().then(() => annotate(report, build, id, client)).catch(() => {}),
      new Promise((resolve) => { timer = setTimeout(resolve, ANNOTATION_MILLISECONDS); }),
    ]);
    clearTimeout(timer);
    return send(201, { id });
  };
}

export default { fetch: createHandler() };
