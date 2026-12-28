import { timingSafeEqual } from 'node:crypto';
import { head } from '@vercel/blob';
import { SYMBOLS_PATH } from './symbols.js';

export function createHandler(storage = { head }, secret = () => process.env.OTA_BUILD_TOKEN) {
  return async function handler(request, response) {
    response.setHeader('Cache-Control', 'no-store');
    const token = secret();
    const expected = Buffer.from(`Bearer ${token || ''}`);
    const supplied = Buffer.from(typeof request.headers.authorization === 'string' ? request.headers.authorization : '');
    if (!token || expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) {
      return response.status(401).json({ error: 'Unauthorized' });
    }
    const pathname = request.query?.pathname;
    if (request.method !== 'GET' || typeof pathname !== 'string' || !SYMBOLS_PATH.test(pathname)) {
      return response.status(400).json({ error: 'Specify one symbols pathname' });
    }
    try {
      const item = await storage.head(pathname);
      return response.status(200).json({ exists: true, size_bytes: item.size });
    } catch (error) {
      if (error?.name === 'BlobNotFoundError') return response.status(200).json({ exists: false });
      return response.status(503).json({ error: 'Storage unavailable' });
    }
  };
}

export default createHandler();
