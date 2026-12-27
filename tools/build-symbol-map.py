#!/usr/bin/env python3
"""Build the symbol maps the install site uses to name the frames of a diagnostic report.

    python3 tools/build-symbol-map.py App.xcarchive/dSYMs out/

Writes one `<UUID>.json.gz` per binary and architecture found in the dSYMs. A map answers
"what code is at this offset into the binary" without Apple's tools, which the install site
(Linux) cannot run: function, file and line, and the chain of inlined calls. Use `check-symbol-map.py`
to compare against `atos -i`, including its documented inline-name exceptions.

Format (version 1), gzip-compressed JSON:
    uuid, arch, binary   the binary the map belongs to
    size                 bytes of the binary the map covers, from its load address
    strings              function names and source paths
    frames               flat triples: name index, file index (-1 none), line
    chains               each a list of frame indices, innermost call first
    starts               offsets where the code changes, each as the distance from the previous
    chain                for each start, the chain from there to the next start (-1: unknown)
"""
import bisect
import gzip
import json
import pathlib
import re
import subprocess
import sys

VERSION = 1
SYMBOL = re.compile(r"^\s+0x([0-9a-f]+) \(\s*0x([0-9a-f]+)\) (.*) \[([^\[\]]*)\]\s*$")
SOURCE = re.compile(r"^\s+0x([0-9a-f]+) \(\s*0x([0-9a-f]+)\) (.+):(\d+)\s*$")
DIE = re.compile(r"^0x[0-9a-f]+:(\s+)(DW_TAG_\w+|NULL)")
ATTRIBUTE = re.compile(r"^\s+(DW_AT_\w+)\s+\((.*)$")
RANGE = re.compile(r"\[0x([0-9a-f]+), 0x([0-9a-f]+)\)")


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def slices(dsym):
    """(uuid, arch, DWARF file) of every binary in a .dSYM bundle."""
    found = []
    for binary in sorted((dsym / "Contents/Resources/DWARF").iterdir()):
        for line in run("xcrun", "dwarfdump", "--uuid", str(binary)).splitlines():
            match = re.match(r"UUID: ([0-9A-F-]{36}) \((\w+)\) ", line)
            if match:
                found.append((match.group(1), match.group(2), binary))
    return found


def load_address(binary, arch):
    """Where the binary's code is linked to start (its __TEXT segment)."""
    lines = run("xcrun", "otool", "-arch", arch, "-l", str(binary)).splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "segname __TEXT":
            return int(lines[index + 1].split()[1], 16)
    raise RuntimeError(f"{binary} has no __TEXT segment")


def functions(binary, arch):
    """Functions as [start, end, name, [(start, end, file, line)…]], sorted by address."""
    result, current = [], None
    process = subprocess.Popen(["symbols", "-arch", arch, "-fullSourcePath", "-w", str(binary)],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    for line in process.stdout:
        symbol = SYMBOL.match(line)
        if symbol:
            start, length = int(symbol.group(1), 16), int(symbol.group(2), 16)
            current = None
            if "FUNC" in symbol.group(4).split(", ") and length > 0:
                current = [start, start + length, symbol.group(3), []]
                result.append(current)
            continue
        source = SOURCE.match(line)
        if source and current:
            start, length = int(source.group(1), 16), int(source.group(2), 16)
            current[3].append((start, start + length, source.group(3), int(source.group(4))))
        elif not source:
            current = None
    if process.wait() != 0:
        raise RuntimeError(f"symbols failed for {binary}")
    result.sort(key=lambda item: item[0])
    return result


def inlined_calls(binary, arch):
    """Inlined calls as (start, end, depth, name, call file, call line)."""
    result, entry = [], None

    def finish():
        if entry and entry.get("name") is not None:
            for start, end in entry["ranges"]:
                if end > start:
                    result.append((start, end, entry["depth"], entry["name"], entry.get("file"), entry.get("line", 0)))

    process = subprocess.Popen(["xcrun", "dwarfdump", "--debug-info", "--arch", arch, str(binary)],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    ranges = False
    for line in process.stdout:
        die = DIE.match(line)
        if die:
            finish()
            entry, ranges = None, False
            if die.group(2) == "DW_TAG_inlined_subroutine":
                entry = {"depth": len(die.group(1)), "ranges": []}
            continue
        if entry is None:
            continue
        attribute = ATTRIBUTE.match(line)
        if attribute:
            name, value = attribute.group(1), attribute.group(2)
            ranges = name == "DW_AT_ranges"
            if name == "DW_AT_abstract_origin":
                quoted = re.search(r'"(.*)"\)\s*$', value)
                entry["name"] = quoted.group(1) if quoted else None
            elif name == "DW_AT_low_pc":
                entry["low"] = int(value.rstrip(")\n"), 16)
            elif name == "DW_AT_high_pc" and "low" in entry:
                entry["ranges"].append((entry["low"], int(value.rstrip(")\n"), 16)))
            elif name == "DW_AT_call_file":
                quoted = re.search(r'"(.*)"\)\s*$', value)
                entry["file"] = quoted.group(1) if quoted else None
            elif name == "DW_AT_call_line":
                entry["line"] = int(value.rstrip(")\n"))
        if ranges:
            entry["ranges"] += [(int(a, 16), int(b, 16)) for a, b in RANGE.findall(line)]
    finish()
    if process.wait() != 0:
        raise RuntimeError(f"dwarfdump failed for {binary}")
    return result


def demangled(names):
    """Readable names, as atos and Xcode print them."""
    names = sorted(names)
    if not names:
        return {}
    # dwarfdump prints a linkage name without the leading underscore of its symbol.
    process = subprocess.run(["xcrun", "swift-demangle", "--simplified"], input="\n".join(names) + "\n",
                             check=True, capture_output=True, text=True)
    readable = process.stdout.split("\n")[:len(names)]
    cxx = [index for index, name in enumerate(names) if name.startswith(("_Z", "__Z"))]
    if cxx:
        process = subprocess.run(["xcrun", "c++filt"], check=True, capture_output=True, text=True,
                                 input="\n".join(("_" + names[i]) if names[i].startswith("_Z") else names[i] for i in cxx) + "\n")
        for index, name in zip(cxx, process.stdout.split("\n")):
            readable[index] = name
    return dict(zip(names, readable))


def trimmed(path, root):
    if path is None:
        return None
    return path[len(root):] if root and path.startswith(root) else path


def build(binary, arch, uuid, root=""):
    base = load_address(binary, arch)
    known = functions(binary, arch)
    calls = sorted(inlined_calls(binary, arch))
    names = demangled({call[3] for call in calls})
    strings, frames, chains = {}, {}, {}

    def string(value):
        return -1 if value is None else strings.setdefault(value, len(strings))

    def frame(name, file, line):
        return frames.setdefault((string(name), string(trimmed(file, root)), line), len(frames))

    starts, chain_of = [], []

    def emit(start, chain):
        identifier = -1 if chain is None else chains.setdefault(chain, len(chains))
        if chain_of and chain_of[-1] == identifier:
            return
        if starts and starts[-1] == start:
            chain_of[-1] = identifier
            if len(chain_of) > 1 and chain_of[-2] == identifier:
                starts.pop(), chain_of.pop()
            return
        starts.append(start)
        chain_of.append(identifier)

    call_starts = [call[0] for call in calls]
    covered = base
    for start, end, name, lines in known:
        if start < covered:  # an alias or a symbol inside the previous function
            continue
        if start > covered:
            emit(covered - base, None)
        inside = calls[bisect.bisect_left(call_starts, start):bisect.bisect_left(call_starts, end)]
        cuts = {start, end}
        cuts.update(point for line in lines for point in line[:2] if start < point < end)
        cuts.update(point for call in inside for point in call[:2] if start < point < end)
        cuts = sorted(cuts)
        line_starts = [line[0] for line in lines]
        for index, cut in enumerate(cuts[:-1]):
            position = bisect.bisect_right(line_starts, cut) - 1
            here = lines[position] if position >= 0 and lines[position][1] > cut else None
            file, line = (here[2], here[3]) if here else (None, 0)
            active = sorted((call for call in inside if call[0] <= cut < call[1]), key=lambda call: call[2])
            chain = []
            for call in reversed(active):
                chain.append(frame(names[call[3]], file, line))
                file, line = call[4], call[5]
            chain.append(frame(name, file, line))
            emit(cut - base, tuple(chain))
        covered = end
    emit(covered - base, None)
    flat = [0] * (3 * len(frames))
    for (name, file, line), index in frames.items():
        flat[3 * index:3 * index + 3] = [name, file, line]
    return {
        "version": VERSION, "uuid": uuid, "arch": arch, "binary": binary.name, "size": covered - base,
        "strings": list(strings), "frames": flat, "chains": [list(chain) for chain in chains],
        "starts": [start - (starts[index - 1] if index else 0) for index, start in enumerate(starts)],
        "chain": chain_of,
    }


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit("Usage: build-symbol-map.py <dSYMs folder or .dSYM> <output folder> [source root to trim]")
    source, output = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    root = sys.argv[3].rstrip("/") + "/" if len(sys.argv) == 4 else ""
    bundles = [source] if source.suffix == ".dSYM" else sorted(source.glob("*.dSYM"))
    if not bundles:
        sys.exit(f"No .dSYM found at {source}")
    output.mkdir(parents=True, exist_ok=True)
    written = []
    for bundle in bundles:
        for uuid, arch, binary in slices(bundle):
            path = output / f"{uuid}.json.gz"
            data = json.dumps(build(binary, arch, uuid, root), separators=(",", ":")).encode()
            # A fixed timestamp keeps the same symbols producing the same bytes.
            with open(path, "wb") as handle, gzip.GzipFile(fileobj=handle, mode="wb", mtime=0, filename="") as packed:
                packed.write(data)
            written.append({"uuid": uuid, "arch": arch, "binary": binary.name, "path": str(path), "bytes": path.stat().st_size})
    print(json.dumps(written, indent=2))


if __name__ == "__main__":
    main()
