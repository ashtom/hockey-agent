import { timingSafeEqual } from 'node:crypto';
import { handleUpload } from '@vercel/blob/client';
import { MAP_PATH } from '../lib/symbolicate.js';

// A target's debug symbols: `symbols/build-<number>-<source commit>-<target>.dSYMs.zip`.
// Legacy paths without a target suffix remain valid for recovery.
export const SYMBOLS_PATH = /^symbols\/build-[1-9][0-9]{0,3}-[0-9a-f]{12}(?:-[a-zA-Z0-9_-]{1,64})?\.dSYMs\.zip$/;
export const MAXIMUM_BYTES = 1024 * 1024 * 1024;
// A binary's symbol map, which names a report's frames on this site: `symbolmaps/<UUID>.json.gz`.
export const MAXIMUM_MAP_BYTES = 128 * 1024 * 1024;

// Issues a short-lived token for one direct upload to private Blob storage. Symbols are too
// large to pass through a function, and they are never public: they name the app's internals.
export function createHandler(issue = handleUpload, token = () => process.env.OTA_BUILD_TOKEN) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('Content-Type', 'application/json');
    const send = (status, value) => response.status(status).json(value);
    if (request.method !== 'POST') {
      response.setHeader('Allow', 'POST');
      return send(405, { error: 'Use POST to request a symbols upload.' });
    }
    const secret = token();
    if (!secret) return send(503, { error: 'Symbols upload is not configured.' });
    const expected = Buffer.from(`Bearer ${secret}`);
    const supplied = Buffer.from(typeof request.headers.authorization === 'string' ? request.headers.authorization : '');
    if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) {
      return send(401, { error: 'A valid bearer token is required.' });
    }
    let body = request.body;
    if (typeof body === 'string' || Buffer.isBuffer(body)) {
      try { body = JSON.parse(body.toString()); }
      catch { return send(400, { error: 'Provide a JSON upload request.' }); }
    }
    // Only token requests are served: without a completion callback nothing else is expected.
    const pathname = body?.payload?.pathname ?? '';
    const map = MAP_PATH.test(pathname);
    if (body?.type !== 'blob.generate-client-token' || !(map || SYMBOLS_PATH.test(pathname))) {
      return send(400, { error: 'Request a token for symbols/build-<number>-<commit>.dSYMs.zip or symbolmaps/<UUID>.json.gz.' });
    }
    try {
      return send(200, await issue({
        body, request,
        // A published build's symbols are never replaced. A map is derived from them and
        // named by its binary, so writing it again (a rerun, a better builder) is safe.
        onBeforeGenerateToken: async () => (map
          ? { allowedContentTypes: ['application/gzip'], maximumSizeInBytes: MAXIMUM_MAP_BYTES, addRandomSuffix: false, allowOverwrite: true }
          : { allowedContentTypes: ['application/zip'], maximumSizeInBytes: MAXIMUM_BYTES, addRandomSuffix: false, allowOverwrite: false }),
      }));
    } catch {
      return send(503, { error: 'Symbols upload is unavailable; retry the request.' });
    }
  };
}

export default createHandler();
