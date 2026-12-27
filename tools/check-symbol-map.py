#!/usr/bin/env python3
"""Check a symbol map against Apple's own symbolication of the same dSYM.

    python3 tools/check-symbol-map.py <UUID>.json.gz JournalFixture.dSYM [addresses]

Samples addresses across the binary (default 2000 ranges, their first and a random inner
instruction) and requires the map to answer every one as `atos -i` does: the same number of
calls, the same files and lines, and the same function for the real (outermost) frame.
Exits 1 on any such difference.

The name of an inlined call alone may differ without failing. In optimized builds atos
resolves a small share of inlined standard-library calls to the wrong entry (it prints a
type such as `String` where a function belongs); `lldb image lookup -v -a` gives the map's
name there. These are counted and the first few printed.
"""
import bisect
import gzip
import itertools
import json
import pathlib
import random
import re
import subprocess
import sys

ANSWER = re.compile(r"^(.*) \(in [^()]*\) (?:\((.*):(\d+)\)|\+ \d+)$")


def lookup(symbol_map, starts, offset):
    index = bisect.bisect_right(starts, offset) - 1
    if index < 0 or symbol_map["chain"][index] < 0:
        return None
    frames, strings = symbol_map["frames"], symbol_map["strings"]
    return [(strings[frames[3 * f]], strings[frames[3 * f + 1]] if frames[3 * f + 1] >= 0 else None, frames[3 * f + 2])
            for f in symbol_map["chains"][symbol_map["chain"][index]]]


def short(frames):
    # atos prints a file's last component, and nothing for code without a source line.
    return [(name, file.rsplit("/", 1)[-1], line) if file else (name, None, 0) for name, file, line in frames]


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    symbol_map = json.load(gzip.open(sys.argv[1]))
    dwarf = next(path for path in (pathlib.Path(sys.argv[2]) / "Contents/Resources/DWARF").iterdir()
                 if path.name == symbol_map["binary"])
    count = int(sys.argv[3]) if len(sys.argv) == 4 else 2000
    starts = list(itertools.accumulate(symbol_map["starts"]))
    named = [(starts[i], starts[i + 1]) for i in range(len(starts) - 1) if symbol_map["chain"][i] >= 0]
    generator = random.Random(7)
    offsets = set()
    for start, end in (named if count >= len(named) else generator.sample(named, count)):
        offsets.update((start, generator.randrange(start, end) & ~3 if end - start > 4 else start))
    offsets = sorted(offset for offset in offsets if lookup(symbol_map, starts, offset))
    base = 0x100000000
    answers = subprocess.run(["xcrun", "atos", "-i", "-arch", symbol_map["arch"], "-o", str(dwarf), "-l", hex(base)],
                             input="\n".join(hex(base + offset) for offset in offsets) + "\n",
                             capture_output=True, text=True, check=True).stdout
    # With -i every address is answered by one line per call, then an empty line.
    blocks = [block.split("\n") for block in answers.rstrip("\n").split("\n\n")]
    if len(blocks) != len(offsets):
        sys.exit(f"atos answered {len(blocks)} of {len(offsets)} addresses")
    differences = names = 0
    for offset, block in zip(offsets, blocks):
        theirs = []
        for line in block:
            match = ANSWER.match(line)
            theirs.append((match.group(1), match.group(2), int(match.group(3) or 0)) if match else (line, None, 0))
        ours, theirs = short(lookup(symbol_map, starts, offset)), short(theirs)
        if ours == theirs:
            continue
        if [frame[1:] for frame in ours] == [frame[1:] for frame in theirs] and ours[-1] == theirs[-1]:
            names += 1
            if names <= 3:
                changed = [(a[0], b[0]) for a, b in zip(ours, theirs) if a != b]
                print(f"0x{offset:x} inlined name: map {changed[0][0]!r}, atos {changed[0][1]!r}")
            continue
        differences += 1
        if differences <= 10:
            print(f"0x{offset:x}\n  map   {ours}\n  atos  {theirs}")
    inlined = sum(1 for chain in symbol_map["chains"] if len(chain) > 1)
    print(f"{len(offsets)} addresses checked against atos, {differences} differ, {names} differ only in an inlined call's name "
          f"({len(symbol_map['chains'])} call chains in the map, {inlined} with inlined calls)")
    sys.exit(1 if differences else 0)


if __name__ == "__main__":
    main()
