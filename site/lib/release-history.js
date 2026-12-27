import { get, put, BlobPreconditionFailedError } from '@vercel/blob';
import { setTimeout as delay } from 'node:timers/promises';

export const HISTORY_PATH = 'ota-releases.json';

export class ReleaseError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

const metadataKeys = ['bundle_identifier', 'version', 'build_number', 'minimum_os_version',
  'manifest', 'published_at', 'ipa', 'size_bytes', 'sha256', 'source_commit', 'notes', 'ios'];
const identityKeys = metadataKeys.filter(key => !['source_commit', 'notes'].includes(key));
const versionPattern = /^\d{1,4}(?:\.\d{1,4}){0,2}$/;
const timestampPattern = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;
const timestamp = value => {
  if (typeof value !== 'string' || !timestampPattern.test(value) || !Number.isFinite(Date.parse(value))) return false;
  const [year, month, day] = value.slice(0, 10).split('-').map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return year > 0 && month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1];
};

function macMetadata(mac, release) {
  if (!mac || typeof mac !== 'object' || Array.isArray(mac)
      || !(process.env.APP_BUNDLE_IDS || process.env.APP_BUNDLE_ID || '').split(',').filter(Boolean).includes(mac.bundle_identifier) || mac.build_number !== release.build_number
      || typeof mac.version !== 'string' || !versionPattern.test(mac.version) || !release.source_commit || mac.source_commit !== release.source_commit
      || typeof mac.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(mac.sha256)
      || mac.zip !== `app-mac-${mac.sha256.slice(0, 16)}.zip`
      || !Number.isSafeInteger(mac.size_bytes) || mac.size_bytes <= 0 || mac.size_bytes > 1073741824
      || typeof mac.minimum_os_version !== 'string' || !versionPattern.test(mac.minimum_os_version)
      || !Array.isArray(mac.architectures) || !mac.architectures.length
      || mac.architectures.some(arch => !['arm64', 'x86_64'].includes(arch))
      || new Set(mac.architectures).size !== mac.architectures.length) {
    throw new ReleaseError(400, 'Mac release metadata is invalid.');
  }
  let sparkle;
  if (Object.hasOwn(mac, 'sparkle')) {
    const value = mac.sparkle;
    const encoded = (text, length) => typeof text === 'string'
      && Buffer.from(text, 'base64').length === length && Buffer.from(text, 'base64').toString('base64') === text;
    if (!value || typeof value !== 'object' || Array.isArray(value)
        || Object.keys(value).sort().join(',') !== 'ed_signature,public_ed_key'
        || !encoded(value.public_ed_key, 32) || !encoded(value.ed_signature, 64)) {
      throw new ReleaseError(400, 'Sparkle release metadata is invalid.');
    }
    sparkle = { public_ed_key: value.public_ed_key, ed_signature: value.ed_signature };
  }
  return { bundle_identifier: mac.bundle_identifier, version: mac.version, build_number: mac.build_number,
    source_commit: mac.source_commit, zip: mac.zip, sha256: mac.sha256, size_bytes: mac.size_bytes,
    minimum_os_version: mac.minimum_os_version, architectures: [...mac.architectures].sort(),
    ...(sparkle ? { sparkle, ...(typeof mac.feed_url === 'string' ? {feed_url:mac.feed_url} : {}) } : {}) };
}

export function releaseMetadata(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)
      || !(process.env.APP_BUNDLE_IDS || process.env.APP_BUNDLE_ID || '').split(',').filter(Boolean).includes(value.bundle_identifier)
      || typeof value.build_number !== 'string' || !/^[1-9]\d{0,3}$/.test(value.build_number)
      || typeof value.version !== 'string' || !versionPattern.test(value.version)
      || typeof value.minimum_os_version !== 'string' || !versionPattern.test(value.minimum_os_version)
      || !timestamp(value.published_at)
      || !Number.isSafeInteger(value.size_bytes) || value.size_bytes <= 0 || value.size_bytes > 1073741824
      || typeof value.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(value.sha256)
      || value.ipa !== (value.ios === false ? `app-mac-${value.sha256.slice(0, 16)}.zip` : `app-${value.sha256.slice(0, 16)}.ipa`)
      || (value.ios !== undefined && typeof value.ios !== 'boolean')
      || value.manifest !== `manifest-${value.sha256.slice(0, 16)}.plist`
      || !(value.source_commit === null || typeof value.source_commit === 'string'
        && /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(value.source_commit))
      || !Array.isArray(value.notes) || value.notes.length > 100
      || value.notes.some(note => typeof note !== 'string' || !note.trim() || note.length > 2000)) {
    throw new ReleaseError(400, 'Release metadata is invalid.');
  }
  const record = Object.fromEntries(metadataKeys.map(key => [key, key === 'ios' ? value.ios !== false : value[key]]));
  if (Object.hasOwn(value, 'macos')) record.macos = macMetadata(value.macos, record);
  if (!record.ios && (!record.macos || ['bundle_identifier','version','minimum_os_version','sha256','size_bytes'].some(key => record[key] !== record.macos[key]) || record.ipa !== record.macos.zip)) {
    throw new ReleaseError(400, 'Mac-only primary metadata must match its Mac artifact.');
  }
  return record;
}

function stateFrom(value) {
  if (!value || value.schema_version !== 1 || !Array.isArray(value.releases)) {
    throw new ReleaseError(503, 'Release history state is invalid.');
  }
  try {
    const seen = new Set();
    const releases = value.releases.map(entry => {
      const record = releaseMetadata(entry);
      if (seen.has(record.build_number)
          || !(entry.download_count === null || Number.isSafeInteger(entry.download_count) && entry.download_count >= 0)
          || !(entry.download_tracking_started_at === null || timestamp(entry.download_tracking_started_at))
          || (entry.download_count === null) !== (entry.download_tracking_started_at === null)) {
        throw new Error('Invalid metrics');
      }
      seen.add(record.build_number);
      return { ...record, download_count: entry.download_count,
        download_tracking_started_at: entry.download_tracking_started_at };
    });
    return { schema_version: 1, releases };
  } catch {
    throw new ReleaseError(503, 'Release history state is invalid.');
  }
}

function mergeRecord(state, incoming, { editNotes, tracked, now }) {
  let stored = state.releases.find(entry => entry.build_number === incoming.build_number);
  if (stored) {
    if (identityKeys.some(key => stored[key] !== incoming[key])
        || stored.macos && incoming.macos && JSON.stringify(stored.macos) !== JSON.stringify(incoming.macos)
        || stored.source_commit && incoming.source_commit && stored.source_commit !== incoming.source_commit) {
      throw new ReleaseError(409, 'A different artifact is already registered for this build.');
    }
    if (incoming.macos && !stored.macos) {
      stored.macos = incoming.macos;
      stored.source_commit ??= incoming.source_commit;
    }
    if (editNotes) {
      stored.notes = incoming.notes;
      stored.source_commit ??= incoming.source_commit;
    }
  } else {
    stored = { ...incoming, download_count: null, download_tracking_started_at: null };
    state.releases.push(stored);
  }
  if (tracked && stored.download_count === null) {
    stored.download_count = 0;
    stored.download_tracking_started_at = now;
  }
  return stored;
}

// History and counters share one atomic snapshot. Registering notes or a retry must
// never reset a download count, including when separate function instances race.
export function createReleaseHistory(storage = { get, put }, wait = delay, clock = () => new Date()) {
  async function read() {
    const blob = await storage.get(HISTORY_PATH, {
      access: 'private', useCache: false, headers: { 'Accept-Encoding': 'identity' },
    });
    if (!blob) return { state: { schema_version: 1, releases: [] }, etag: null };
    if (blob.statusCode !== 200 || !blob.blob?.etag) {
      throw new ReleaseError(503, 'Release history is unavailable.');
    }
    let value;
    try { value = await new Response(blob.stream).json(); }
    catch { throw new ReleaseError(503, 'Release history state is invalid.'); }
    return { state: stateFrom(value), etag: blob.blob.etag };
  }
  async function update(change) {
    for (let attempt = 0; attempt < 16; attempt++) {
      const { state, etag } = await read();
      const before = JSON.stringify(state);
      const result = change(state, clock().toISOString());
      if (before === JSON.stringify(state)) return result;
      try {
        await storage.put(HISTORY_PATH, JSON.stringify(state), {
          access: 'private', addRandomSuffix: false, allowOverwrite: etag !== null,
          contentType: 'application/json', ...(etag ? { ifMatch: etag } : {}),
        });
        return result;
      } catch (error) {
        // A missing catalog is initialized with a create-only write. A racing
        // creator must reread instead of overwriting the newly created state.
        if (etag !== null && !(error instanceof BlobPreconditionFailedError)) throw error;
        await wait(20 + Math.random() * 80);
      }
    }
    throw new ReleaseError(503, 'Release history is busy; retry the request.');
  }
  function listing(state) {
    const releases = [...state.releases].sort((a, b) => Number(b.build_number) - Number(a.build_number));
    return { releases, latest_build_number: releases[0]?.build_number ?? null };
  }
  return {
    async list(current) {
      const trusted = releaseMetadata(current);
      return update((state, now) => {
        mergeRecord(state, trusted, { editNotes: false, tracked: true, now });
        return listing(state);
      });
    },
    async register(records, current) {
      if (!Array.isArray(records) || records.length === 0 || records.length > 1000) {
        throw new ReleaseError(400, 'Provide between one and 1000 release records.');
      }
      const incoming = records.map(releaseMetadata), trusted = releaseMetadata(current);
      return update((state, now) => {
        mergeRecord(state, trusted, { editNotes: false, tracked: true, now });
        for (const record of incoming) {
          mergeRecord(state, record, { editNotes: true, tracked: record.build_number === trusted.build_number, now });
        }
        return listing(state);
      });
    },
    async recordDownload(current) {
      const trusted = releaseMetadata(current);
      return update((state, now) => {
        const record = mergeRecord(state, trusted, { editNotes: false, tracked: true, now });
        if (record.download_count >= Number.MAX_SAFE_INTEGER) {
          throw new ReleaseError(503, 'Download count limit reached.');
        }
        record.download_count++;
        return record.download_count;
      });
    },
  };
}
