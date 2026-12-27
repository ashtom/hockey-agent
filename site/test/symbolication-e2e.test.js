// End to end, with Apple's toolchain: an optimized Swift program records the stack it really
// ran, its dSYM becomes a symbol map, the report travels through the site's own handlers, and
// every named frame must equal what `atos -i` says for the same address.
// Skipped where Xcode is not installed (the map builder runs on the distributing Mac only).
import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHandler as createReceiver } from '../api/diagnostics.js';
import { createHandler as createReader } from '../api/reports.js';
import { createAnnotator, createMapLoader, mapPath } from '../lib/symbolicate.js';

process.env.APP_BINARY_NAMES = 'JournalFixture';
process.env.APP_BUNDLE_IDS = 'org.example.journal';

const here = fileURLToPath(new URL('.', import.meta.url));
const scripts = join(here, '../../tools');
const toolchain = process.platform === 'darwin' && spawnSync('xcrun', ['--find', 'swiftc']).status === 0
  && spawnSync('xcrun', ['--find', 'atos']).status === 0;

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, ...options });
  assert.equal(result.status, 0, `${command} ${args.join(' ')}\n${result.stderr}`);
  return result.stdout;
}

function memory() {
  const files = new Map();
  return { files,
    put: async (path, value) => { files.set(path, Buffer.from(value)); },
    get: async (path) => (files.has(path) ? { statusCode: 200, stream: new Blob([files.get(path)]).stream() } : null),
    list: async () => assert.fail('not listed here') };
}

test('a real optimized stack is named exactly as atos names it', { skip: !toolchain && 'needs Xcode' }, async (t) => {
  const work = mkdtempSync(join(tmpdir(), 'hockey-symbolication-'));
  t.after(() => rmSync(work, { recursive: true, force: true }));
  const source = join(here, 'fixtures/JournalFixture.swift');
  run('xcrun', ['swiftc', '-O', '-g', '-c', source, '-module-name', 'JournalFixture', '-o', join(work, 'JournalFixture.o')]);
  run('xcrun', ['swiftc', join(work, 'JournalFixture.o'), '-o', join(work, 'JournalFixture')]);
  run('xcrun', ['dsymutil', join(work, 'JournalFixture'), '-o', join(work, 'JournalFixture.dSYM')]);
  const ran = JSON.parse(run(join(work, 'JournalFixture'), []));
  assert.equal(ran.total, 7, 'the program ran its loop');

  const [built] = JSON.parse(run('python3', [join(scripts, 'build-symbol-map.py'), join(work, 'JournalFixture.dSYM'), join(work, 'maps'), here]));
  assert.deepEqual(readdirSync(join(work, 'maps')), [`${built.uuid}.json.gz`]);
  // Every address of the binary, not only the ones on this stack.
  const checked = run('python3', [join(scripts, 'check-symbol-map.py'), built.path, join(work, 'JournalFixture.dSYM'), '1000000']);
  assert.match(checked, / 0 differ /);
  const again = JSON.parse(run('python3', [join(scripts, 'build-symbol-map.py'), join(work, 'JournalFixture.dSYM'), join(work, 'again'), here]));
  assert.deepEqual(readFileSync(again[0].path), readFileSync(built.path), 'the same symbols give the same map');

  // The stack as MetricKit reports it: the frame the thread stopped in, then its callers.
  const size = JSON.parse(run('python3', ['-c', `import gzip,json,sys;print(json.load(gzip.open(sys.argv[1]))["size"])`, built.path]));
  const own = (address) => address >= ran.load && address - ran.load < size;
  let frames = [];
  for (const address of [...ran.addresses].reverse()) {
    frames = [{ address, sampleCount: 1, subFrames: frames, ...(own(address)
      ? { binaryName: 'JournalFixture', binaryUUID: built.uuid, offsetIntoBinaryTextSegment: address - ran.load }
      : { binaryName: 'dyld', binaryUUID: '11111111-2222-3333-4444-555555555555', offsetIntoBinaryTextSegment: 64 }) }];
  }
  const stopped = { address: 6795280000, binaryName: 'libsystem_kernel.dylib', binaryUUID: '99999999-2222-3333-4444-555555555555',
    offsetIntoBinaryTextSegment: 37000, sampleCount: 1, subFrames: frames };
  const report = { timeStampBegin: '2026-12-05 17:00:00', timeStampEnd: '2026-12-05 17:49:45', crashDiagnostics: [{ version: '1.0.0',
    diagnosticMetaData: { appBuildVersion: '1', appVersion: '0.1.0', bundleIdentifier: 'org.example.journal', signal: 5, exceptionType: 6 },
    callStackTree: { callStackPerThread: true, callStacks: [{ threadAttributed: true, callStackRootFrames: [stopped] }] } }] };

  const store = memory();
  // Model an unavailable duplicate lookup locally, so the second receipt exercises naming.
  const receive = createReceiver(store.put, async () => true, async () => ['1'],
    createAnnotator(store.put, createMapLoader(store.get)), async () => false);
  const read = createReader(store, createMapLoader(store.get), () => 'secret');
  const post = () => receive(new Request('https://fixture.invalid/api/diagnostics', { method: 'POST',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(report) }));
  const fetched = async (id) => (await read(new Request(`https://fixture.invalid/api/reports?build=1&id=${id}`,
    { headers: { authorization: 'Bearer secret' } }))).json();
  const appFrames = (value) => {
    const found = [];
    for (let frame = value.crashDiagnostics[0].callStackTree.callStacks[0].callStackRootFrames[0]; frame; frame = frame.subFrames?.[0]) {
      if (frame.binaryName === 'JournalFixture') found.push(frame);
    }
    return found;
  };

  // Received before the build's symbols: kept as it is, and named once they arrive.
  const early = await post();
  assert.equal(early.status, 201);
  const { id } = await early.json();
  assert.deepEqual([...store.files.keys()], [`diagnostics/build-1/${id}.json`]);
  const unnamed = await fetched(id);
  assert.deepEqual(unnamed.symbolication.missingSymbols, [built.uuid]);
  assert.ok(appFrames(unnamed).length >= 4 && appFrames(unnamed).every((frame) => frame.symbols === undefined));

  store.files.set(mapPath(built.uuid), readFileSync(built.path));
  assert.equal((await post()).status, 201);
  const stored = JSON.parse(store.files.get(`diagnostics/build-1/${id}.symbolicated.json`));
  const named = await fetched(id);
  assert.deepEqual(named, stored, 'the copy stored on receipt is what a later read returns');
  assert.equal(named.symbolication.named, named.symbolication.appFrames);

  // The same addresses through Apple's symbolicator, one byte back as return addresses.
  const frameList = appFrames(named);
  const answers = run('xcrun', ['atos', '-i', '-o', join(work, 'JournalFixture.dSYM/Contents/Resources/DWARF/JournalFixture'),
    '-l', '0x' + ran.load.toString(16), ...frameList.map((frame) => '0x' + (frame.address - 1).toString(16))]);
  const expected = answers.trimEnd().split('\n\n').map((block) => block.split('\n').map((line) => {
    const match = /^(.*) \(in JournalFixture\) \((.*):(\d+)\)$/.exec(line);
    assert.ok(match, line);
    return { function: match[1], file: match[2], line: Number(match[3]) };
  }));
  const short = (symbols) => symbols.map((symbol) => ({ ...symbol, file: symbol.file.split('/').pop() }));
  assert.deepEqual(frameList.map((frame) => short(frame.symbols)), expected);

  // And as the source reads: `pick` exists only as an inlined call inside `outer`.
  const lines = readFileSync(source, 'utf8').split('\n');
  const marked = (name) => lines.findIndex((line) => line.includes(`// MARK: ${name}`)) + 1;
  const calls = frameList.flatMap((frame) => frame.symbols).map((symbol) => `${symbol.function} ${symbol.file}:${symbol.line}`);
  const position = calls.indexOf(`pick(_:_:) fixtures/JournalFixture.swift:${marked('pick')}`);
  assert.ok(position >= 0, calls.join('\n'));
  assert.deepEqual(calls.slice(position + 1, position + 3), [
    `outer(_:_:) fixtures/JournalFixture.swift:${marked('outer')}`, `entry(_:) fixtures/JournalFixture.swift:${marked('entry')}`], calls.join('\n'));
  const inlined = frameList.find((frame) => frame.symbols[0].function === 'pick(_:_:)');
  assert.equal(inlined.symbols.length, 2, 'one machine frame carries both calls');
});
