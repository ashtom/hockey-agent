import { timingSafeEqual } from 'node:crypto';
import { createReleaseHistory, ReleaseError } from '../lib/release-history.js';
import { currentRelease } from '../lib/current-release.js';

export function createHandler(history = createReleaseHistory(), current = currentRelease,
  token = () => process.env.OTA_BUILD_TOKEN) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('Content-Type', 'application/json');
    const send = (status, value) => response.status(status).json(value);
    if (!['GET', 'POST'].includes(request.method)) {
      response.setHeader('Allow', 'GET, POST');
      return send(405, { error: 'Use GET to read or POST to register releases.' });
    }
    if (request.method === 'POST') {
      const secret = token();
      if (!secret) return send(503, { error: 'Release registration is not configured.' });
      const expected = Buffer.from(`Bearer ${secret}`);
      const supplied = Buffer.from(typeof request.headers.authorization === 'string' ? request.headers.authorization : '');
      if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) {
        return send(401, { error: 'A valid bearer token is required.' });
      }
    }
    try {
      let records;
      if (request.method === 'POST') {
        let body = request.body;
        if (typeof body === 'string' || Buffer.isBuffer(body)) {
          try { body = JSON.parse(body.toString()); }
          catch { return send(400, { error: 'Provide a JSON releases array.' }); }
        }
        records = body?.releases;
      }
      const trusted = await current();
      if (trusted === null) return send(request.method === 'GET' ? 200 : 409, request.method === 'GET' ? { releases: [] } : { error: 'Publish an artifact before registering history' });
      return send(200, request.method === 'GET' ? await history.list(trusted)
        : await history.register(records, trusted));
    } catch (error) {
      return send(error instanceof ReleaseError ? error.status : 503, {
        error: error instanceof ReleaseError ? error.message : 'Release history is unavailable; retry the request.',
      });
    }
  };
}

export default createHandler();
