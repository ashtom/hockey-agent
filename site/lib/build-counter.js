import { get, put, BlobPreconditionFailedError } from '@vercel/blob';
import { setTimeout as delay } from 'node:timers/promises';

export const COUNTER_PATH = 'build-number.json';

export class CounterError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// Private origin reads plus conditional writes make reservations safe across
// concurrent function instances. Never recreate missing state automatically.
export function createCounter(storage = { get, put }, wait = delay) {
  async function read() {
    // Compression can turn the HTTP ETag into a weak validator that conditional
    // writes reject. Read the identity representation so its body and strong ETag
    // remain one atomic snapshot for the compare-and-swap below.
    const blob = await storage.get(COUNTER_PATH, {
      access: 'private', useCache: false, headers: { 'Accept-Encoding': 'identity' },
    });
    if (!blob || blob.statusCode !== 200 || !blob.blob.etag) {
      throw new CounterError(503, 'Build counter is not initialized.');
    }
    const state = await new Response(blob.stream).json();
    if (!Number.isInteger(state.build_number) || state.build_number < 0
        || state.build_number > 9999 || !state.reservations
        || typeof state.reservations !== 'object' || Array.isArray(state.reservations)) {
      throw new CounterError(503, 'Build counter state is invalid.');
    }
    return { state, etag: blob.blob.etag };
  }

  return {
    async current() {
      return (await read()).state.build_number;
    },
    async reserve(key) {
      for (let attempt = 0; attempt < 12; attempt++) {
        const { state, etag } = await read();
        if (Object.hasOwn(state.reservations, key)) return state.reservations[key];
        if (state.build_number >= 9999) {
          throw new CounterError(409, 'Build number limit reached.');
        }
        const next = state.build_number + 1;
        state.build_number = next;
        state.reservations[key] = next;
        try {
          await storage.put(COUNTER_PATH, JSON.stringify(state), {
            access: 'private', addRandomSuffix: false, allowOverwrite: true,
            contentType: 'application/json', ifMatch: etag,
          });
          return next;
        } catch (error) {
          if (!(error instanceof BlobPreconditionFailedError)) throw error;
          await wait(20 + Math.random() * 80);
        }
      }
      throw new CounterError(503, 'Build counter is busy; retry with the same Idempotency-Key.');
    },
  };
}
