import { timingSafeEqual } from 'node:crypto';
import { put, BlobPreconditionFailedError } from '@vercel/blob';

export function createHandler(storage = { put }, secret = () => process.env.OTA_BUILD_TOKEN) {
  return async (request, response) => {
    response.setHeader('Cache-Control', 'no-store');
    const token = secret();
    const expected = Buffer.from(`Bearer ${token || ''}`);
    const supplied = Buffer.from(request.headers.authorization || '');
    if (!token) return response.status(503).json({ error: 'Bootstrap is not configured' });
    if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) return response.status(401).json({ error: 'Unauthorized' });
    if (request.method !== 'POST') return response.status(405).json({ error: 'Use POST' });
    const build = request.body?.build_number;
    if (!Number.isInteger(build) || build < 0 || build >= 9999) return response.status(400).json({ error: 'Seed must be an integer from 0 to 9998' });
    try {
      await storage.put('build-number.json', JSON.stringify({ build_number: build, reservations: {} }), {
        access: 'private', addRandomSuffix: false, allowOverwrite: false, contentType: 'application/json',
      });
      return response.status(201).json({ build_number: build });
    } catch (error) {
      return response.status(error instanceof BlobPreconditionFailedError ? 409 : 503).json({ error: 'Counter already exists or storage unavailable; existing state was preserved' });
    }
  };
}
export default createHandler();
