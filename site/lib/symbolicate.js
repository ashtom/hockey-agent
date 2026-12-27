import { gunzipSync } from 'node:zlib';
import { get } from '@vercel/blob';

// Names the frames of a diagnostic report from the symbol maps `scripts/build-symbol-map.py`
// writes for each published build. Only the app's own binaries have maps: frames in system
// libraries keep their binary name and address.
export const MAP_VERSION = 1;
const UUID = /^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$/;
export const MAP_PATH = /^symbolmaps\/[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\.json\.gz$/;
export const mapPath = (uuid) => `symbolmaps/${uuid}.json.gz`;
// Binaries this app ships. Others are never looked up, so a report full of system frames
// costs no storage reads.
const OWN_BINARY = { test: name => (process.env.APP_BINARY_NAMES || '').split(',').filter(Boolean).includes(name) };
const KINDS = ['crashDiagnostics', 'hangDiagnostics', 'cpuExceptionDiagnostics', 'diskWriteExceptionDiagnostics', 'appLaunchDiagnostics'];
const MAXIMUM_MAP_BYTES = 512 * 1024 * 1024;
const MAXIMUM_BINARIES = 4;

// Parses a report keeping integers JavaScript cannot hold (64-bit exception codes) as their
// original digits, so a copy written from the result repeats them exactly. On a runtime
// without this (before Node 22) such numbers are rounded, as plain JSON.parse does.
const exact = typeof JSON.rawJSON === 'function' && typeof JSON.isRawJSON === 'function';
export function parseReport(text) {
  if (!exact) return JSON.parse(text);
  return JSON.parse(text, (key, value, context) => (typeof value === 'number' && !Number.isSafeInteger(value)
    && typeof context?.source === 'string' && /^-?[0-9]+$/.test(context.source) ? JSON.rawJSON(context.source) : value));
}

// structuredClone would drop the kept digits.
function clone(value) {
  if (value === null || typeof value !== 'object' || (exact && JSON.isRawJSON(value))) return value;
  if (Array.isArray(value)) return value.map(clone);
  return Object.fromEntries(Object.entries(value).map(([key, entry]) => [key, clone(entry)]));
}

const integers = (value) => Array.isArray(value) && value.every(Number.isSafeInteger);

// A map as stored (gzip JSON), ready for lookups. Throws when it is not a usable map.
export function readMap(bytes) {
  const map = JSON.parse(gunzipSync(bytes, { maxOutputLength: MAXIMUM_MAP_BYTES }).toString('utf8'));
  if (map?.version !== MAP_VERSION || !Array.isArray(map.strings) || !integers(map.frames) || !Array.isArray(map.chains)
      || !integers(map.starts) || !integers(map.chain) || map.starts.length !== map.chain.length
      || map.frames.length % 3 !== 0 || !Number.isSafeInteger(map.size)) {
    throw new Error('Not a symbol map this site can read');
  }
  const starts = new Float64Array(map.starts.length);
  let offset = 0;
  map.starts.forEach((distance, index) => { starts[index] = offset += distance; });
  return { ...map, starts };
}

// The calls at an offset into the binary, innermost first; null when the map has nothing there.
export function lookup(map, offset) {
  if (!Number.isSafeInteger(offset) || offset < 0 || offset >= map.size) return null;
  let low = 0, high = map.starts.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (map.starts[middle] <= offset) low = middle + 1; else high = middle;
  }
  const chain = map.chains[map.chain[low - 1]];
  if (!Array.isArray(chain)) return null;
  return chain.map((frame) => {
    const [name, file, line] = map.frames.slice(3 * frame, 3 * frame + 3);
    const symbol = { function: String(map.strings[name]) };
    if (typeof map.strings[file] === 'string') { symbol.file = map.strings[file]; symbol.line = line; }
    return symbol;
  });
}

// Where a frame's address lies in its binary. MetricKit gives it directly; some payloads
// carry the binary's load address in that field instead, which the map's size tells apart.
function frameOffset(frame, size) {
  const { offsetIntoBinaryTextSegment: offset, address } = frame;
  if (!Number.isSafeInteger(offset) || offset < 0) return null;
  if (offset < size) return offset;
  return Number.isSafeInteger(address) && address >= offset && address - offset < size ? address - offset : null;
}

function* stackFrames(entry) {
  const stacks = entry?.callStackTree?.callStacks;
  if (!Array.isArray(stacks)) return;
  const perThread = entry.callStackTree.callStackPerThread === true;
  for (const stack of stacks) {
    const pending = (Array.isArray(stack?.callStackRootFrames) ? stack.callStackRootFrames : []).map((frame) => [frame, true]);
    while (pending.length) {
      const [frame, root] = pending.pop();
      if (!frame || typeof frame !== 'object' || Array.isArray(frame)) continue;
      // Every frame but the one a thread stopped in holds a return address, which points
      // after the call. One byte back is inside the call, and so on its line.
      yield [frame, !(perThread && root)];
      if (Array.isArray(frame.subFrames)) for (const sub of frame.subFrames) pending.push([sub, false]);
    }
  }
}

// Returns a copy of the report whose app frames carry `symbols`, and a `symbolication`
// summary. `loadMap(uuid)` resolves to a stored map's bytes, or null when there is none.
// Parse the report with `parseReport` so the copy repeats its 64-bit exception codes exactly.
export async function symbolicate(report, loadMap) {
  const copy = clone(report);
  const maps = new Map();
  const summary = { version: MAP_VERSION, appFrames: 0, named: 0, missingSymbols: [] };
  const frames = [], unreadable = [];
  for (const kind of KINDS) {
    for (const entry of Array.isArray(copy?.[kind]) ? copy[kind] : []) {
      for (const [frame, returns] of stackFrames(entry)) {
        delete frame.symbols;
        if (typeof frame.binaryName !== 'string' || !OWN_BINARY.test(frame.binaryName)) continue;
        const uuid = typeof frame.binaryUUID === 'string' ? frame.binaryUUID.toUpperCase() : '';
        if (!UUID.test(uuid)) continue;
        summary.appFrames++;
        if (!maps.has(uuid)) {
          if (maps.size >= MAXIMUM_BINARIES) continue;
          // Naming frames is optional: a map that cannot be read or decoded leaves its
          // frames unnamed and is reported, it never fails the report.
          maps.set(uuid, Promise.resolve().then(() => loadMap(uuid)).then((bytes) => (bytes ? readMap(bytes) : null))
            .catch(() => { unreadable.push(uuid); return null; }));
        }
        frames.push([frame, returns, uuid]);
      }
    }
  }
  for (const [frame, returns, uuid] of frames) {
    const map = await maps.get(uuid);
    if (!map) {
      const list = unreadable.includes(uuid) ? (summary.unreadableSymbols ??= []) : summary.missingSymbols;
      if (!list.includes(uuid)) list.push(uuid);
      continue;
    }
    const offset = frameOffset(frame, map.size);
    const symbols = offset === null ? null : lookup(map, returns && offset > 0 ? offset - 1 : offset);
    if (symbols) { frame.symbols = symbols; summary.named++; }
  }
  copy.symbolication = summary;
  return copy;
}

// Reads a build's map from private storage.
export function createMapLoader(read = get) {
  return async function loadMap(uuid) {
    const found = await read(mapPath(uuid), { access: 'private' });
    if (!found) return null;
    if (found.statusCode !== 200) throw new Error('Unreadable symbol map');
    return Buffer.from(await new Response(found.stream).arrayBuffer());
  };
}

export const symbolicatedPath = (build, id) => `diagnostics/build-${build}/${id}.symbolicated.json`;

// Stores the readable copy of a report beside it, when any of its frames could be named.
export function createAnnotator(store, loadMap = createMapLoader(), reserve = async () => true) {
  return async function annotate(report, build, id, client) {
    const copy = await symbolicate(report, loadMap);
    if (copy.symbolication.named > 0) {
      const body = JSON.stringify(copy);
      if (!await reserve(Buffer.byteLength(body), client, false)) return copy;
      await store(symbolicatedPath(build, id), body, {
        access: 'private', addRandomSuffix: false, allowOverwrite: true, contentType: 'application/json', ttlDays: 30,
      });
    }
    return copy;
  };
}
