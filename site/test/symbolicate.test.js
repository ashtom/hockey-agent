process.env.APP_BUNDLE_IDS = 'com.example.app';
process.env.APP_BINARY_NAMES = 'ExampleApp,ExampleAppWidgets';
import assert from 'node:assert/strict';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { createAnnotator, createMapLoader, lookup, mapPath, MAP_PATH, parseReport, readMap, symbolicate } from '../lib/symbolicate.js';

const UUID = '70B89F27-1634-3580-A695-57CDB41D7743';
// 0x100…0x140 `main` at a.swift:3; 0x140…0x180 `helper` inlined into `main` (called at
// a.swift:4) at b.swift:9; 0x180…0x200 nothing; 0x200…0x240 `other` without a source line.
export const sample = (extra = {}) => ({
  version: 1, uuid: UUID, arch: 'arm64', binary: 'ExampleApp', size: 0x240,
  strings: ['main', 'a.swift', 'helper', 'b.swift', 'other'],
  frames: [0, 1, 3, 2, 3, 9, 0, 1, 4, 4, -1, 0],
  chains: [[0], [1, 2], [3]],
  starts: [0, 0x100, 0x40, 0x40, 0x80, 0x40], chain: [-1, 0, 1, -1, 2, -1], ...extra,
});
const packed = (value = sample()) => gzipSync(JSON.stringify(value));
const frame = (offset, extra = {}) => ({ binaryUUID: UUID, binaryName: 'ExampleApp', address: 0x104000000 + offset,
  offsetIntoBinaryTextSegment: offset, sampleCount: 1, ...extra });
const crash = (roots, perThread = true) => ({ timeStampEnd: 'x', crashDiagnostics: [{
  diagnosticMetaData: { appBuildVersion: '42' },
  callStackTree: { callStackPerThread: perThread, callStacks: [{ threadAttributed: true, callStackRootFrames: roots }] } }] });

test('an offset is named with its function, file, line and inlined calls', () => {
  const map = readMap(packed());
  assert.deepEqual(lookup(map, 0x100), [{ function: 'main', file: 'a.swift', line: 3 }]);
  assert.deepEqual(lookup(map, 0x13f), [{ function: 'main', file: 'a.swift', line: 3 }]);
  assert.deepEqual(lookup(map, 0x140), [{ function: 'helper', file: 'b.swift', line: 9 }, { function: 'main', file: 'a.swift', line: 4 }]);
  assert.deepEqual(lookup(map, 0x23f), [{ function: 'other' }]);
  for (const offset of [-1, 0, 0xff, 0x180, 0x1ff, 0x240, 1e12, 1.5, NaN, '256']) assert.equal(lookup(map, offset), null, String(offset));
});

test('a file that is not a map of this version is refused', () => {
  for (const broken of [{ version: 2 }, { starts: [0] }, { frames: [0, 1] }, { strings: 'x' }, { chain: ['0', 0, 0, 0, 0, 0] }, { size: 1.5 }]) {
    assert.throws(() => readMap(packed(sample(broken))), JSON.stringify(broken));
  }
  assert.throws(() => readMap(Buffer.from('not gzip')));
  assert.match(mapPath(UUID), MAP_PATH);
  for (const path of ['symbolmaps/x.json.gz', `symbolmaps/${UUID.toLowerCase()}.json.gz`, `symbolmaps/${UUID}.json`, `symbols/${UUID}.json.gz`,
    `symbolmaps/../${UUID}.json.gz`]) assert.doesNotMatch(path, MAP_PATH);
});

test('app frames are named; a return address is read inside its call', async () => {
  // The thread stopped at 0x140 (exact). Its caller's return address 0x140 belongs to the
  // call before it, which is on main's own line.
  const report = crash([frame(0x140, { subFrames: [frame(0x140, { subFrames: [
    { binaryUUID: '11111111-2222-3333-4444-555555555555', binaryName: 'UIKitCore', address: 5, offsetIntoBinaryTextSegment: 5 }] })] })]);
  const loads = [];
  const result = await symbolicate(report, async (uuid) => { loads.push(uuid); return packed(); });
  const top = result.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames[0];
  assert.deepEqual(top.symbols.map((symbol) => symbol.function), ['helper', 'main']);
  assert.deepEqual(top.subFrames[0].symbols, [{ function: 'main', file: 'a.swift', line: 3 }]);
  assert.equal(top.subFrames[0].subFrames[0].symbols, undefined, 'System frames are left as they are');
  assert.deepEqual(result.symbolication, { version: 1, appFrames: 2, named: 2, missingSymbols: [] });
  assert.deepEqual(loads, [UUID], 'One read per app binary, none for system libraries');
  assert.equal(report.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames[0].symbols, undefined, 'The report itself is not changed');
});

test('in sampled stacks every frame is read as a return address', async () => {
  const result = await symbolicate(crash([frame(0x140)], false), async () => packed());
  assert.deepEqual(result.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames[0].symbols, [{ function: 'main', file: 'a.swift', line: 3 }]);
});

test('a load address in place of the offset is recognised', async () => {
  const result = await symbolicate(crash([frame(0x104000000, { address: 0x104000000 + 0x210 })]), async () => packed());
  assert.deepEqual(result.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames[0].symbols, [{ function: 'other' }]);
});

test('frames without symbols, or that cannot be placed, are counted and left alone', async () => {
  const report = crash([frame(0x100), frame(0x190), frame(0x100, { binaryUUID: 'nope' }), frame(0x100, { offsetIntoBinaryTextSegment: 'x' }),
    frame(0x100, { binaryName: 'ExampleAppWidgets', binaryUUID: UUID.replace('7', '8') }), null, 'frame', frame(0x100, { symbols: ['forged'] })]);
  const result = await symbolicate(report, async (uuid) => (uuid === UUID ? packed() : null));
  const frames = result.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames;
  assert.deepEqual(frames.map((entry) => entry?.symbols?.[0]?.function), ['main', undefined, undefined, undefined, undefined, undefined, undefined, 'main']);
  assert.deepEqual(result.symbolication, { version: 1, appFrames: 5, named: 2, missingSymbols: [UUID.replace('7', '8')] });
  const none = await symbolicate({ timeStampEnd: 'x', crashDiagnostics: [{ callStackTree: { callStacks: 'x' } }] }, async () => assert.fail('no read'));
  assert.equal(none.symbolication.appFrames, 0);
});

test('the readable copy is stored beside the report only when something was named', async () => {
  const writes = [];
  const store = async (path, value, options) => { writes.push({ path, value, options }); };
  const loader = createMapLoader(async (path, options) => {
    assert.deepEqual(options, { access: 'private' });
    return path === mapPath(UUID) ? { statusCode: 200, stream: new Blob([packed()]).stream() } : null;
  });
  const annotate = createAnnotator(store, loader);
  await annotate(crash([frame(0x100)]), '42', 'a'.repeat(64));
  await annotate(crash([frame(0x190)]), '42', 'b'.repeat(64));
  await annotate(crash([frame(0x100, { binaryUUID: UUID.replace('7', '8') })]), '42', 'c'.repeat(64));
  assert.equal(writes.length, 1);
  assert.equal(writes[0].path, `diagnostics/build-42/${'a'.repeat(64)}.symbolicated.json`);
  assert.deepEqual(writes[0].options, { access: 'private', addRandomSuffix: false, allowOverwrite: true, contentType: 'application/json', ttlDays: 30 });
  assert.equal(JSON.parse(writes[0].value).symbolication.named, 1);
  await assert.rejects(createMapLoader(async () => ({ statusCode: 304 }))(UUID));
});

test('readable copies respect the shared storage allowance', async () => {
  let bytes = 0;
  const annotate = createAnnotator(async () => assert.fail('quota reached'), async () => packed(),
    async (size) => { bytes = size; return false; });
  const result = await annotate(crash([frame(0x100)]), '42', 'a'.repeat(64));
  assert.equal(bytes, Buffer.byteLength(JSON.stringify(result)));
  assert.equal(result.symbolication.named, 1);
});

test('64-bit exception codes survive into the readable copy digit for digit', async () => {
  const text = `{"timeStampEnd":"x","crashDiagnostics":[{"diagnosticMetaData":{"appBuildVersion":"42",
    "exceptionCode":18446744073709551615,"other":-9007199254740993,"small":7,"ratio":1.5,"huge":1e400,"text":"18446744073709551615"},
    "callStackTree":{"callStackPerThread":true,"callStacks":[{"callStackRootFrames":[${JSON.stringify(frame(0x100))}]}]}}]}`;
  const writes = [];
  const annotate = createAnnotator(async (path, value) => { writes.push(value); }, async () => packed());
  const copy = await annotate(parseReport(text), '42', 'a'.repeat(64));
  for (const written of [writes[0], JSON.stringify(copy), await Response.json(copy).text()]) {
    assert.match(written, /"exceptionCode":18446744073709551615,"other":-9007199254740993,"small":7,"ratio":1\.5,"huge":null,"text":"18446744073709551615"/);
    assert.match(written, /"symbols":\[\{"function":"main"/);
  }
  assert.equal(copy.crashDiagnostics[0].diagnosticMetaData.small, 7, 'ordinary numbers stay numbers');
});
