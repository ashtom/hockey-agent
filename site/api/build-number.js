import { timingSafeEqual } from 'node:crypto';
import { createCounter, CounterError } from '../lib/build-counter.js';

export function createHandler(counter = createCounter(), token = () => process.env.OTA_BUILD_TOKEN) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    response.setHeader('Content-Type', 'application/json');
    const send = (status, value) => response.status(status).json(value);
    if (!['GET', 'POST'].includes(request.method)) {
      response.setHeader('Allow', 'GET, POST');
      return send(405, { error: 'Use GET to read or POST to reserve a build number.' });
    }
    if (request.method === 'POST') {
      const secret = token();
      if (!secret) return send(503, { error: 'Build reservation is not configured.' });
      const expected = Buffer.from(`Bearer ${secret}`);
      const supplied = Buffer.from(request.headers.authorization || '');
      if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) {
        return send(401, { error: 'A valid bearer token is required.' });
      }
      const key = request.headers['idempotency-key'];
      if (typeof key !== 'string' || !/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(key)) {
        return send(400, { error: 'Idempotency-Key must be a UUID; reuse it when retrying.' });
      }
    }
    try {
      const build = request.method === 'GET' ? await counter.current()
        : await counter.reserve(request.headers['idempotency-key'].toLowerCase());
      return send(200, { build_number: build });
    } catch (error) {
      // Do not return storage credentials or SDK error details to callers.
      return send(error instanceof CounterError ? error.status : 503, {
        error: error instanceof CounterError ? error.message : 'Build counter unavailable; retry with the same Idempotency-Key.',
      });
    }
  };
}

export default createHandler();
