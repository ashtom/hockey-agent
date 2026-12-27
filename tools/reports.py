#!/usr/bin/env python3
"""Read the diagnostic reports installed builds sent to the install site, frames named.

    python3 tools/reports.py                 builds that have reports
    python3 tools/reports.py 42              build 42's reports, newest first
    python3 tools/reports.py 42 0c1d2e       one report (any unique start of its id)
    python3 tools/reports.py 42 0c1d2e --json

Uses OTA_INSTALL_ORIGIN and OTA_BUILD_TOKEN from the release machine's environment. The site
names a report's app frames from the build's symbol maps each time it is read.
"""
import argparse
import os
from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

KINDS = {"crashDiagnostics": "crash", "hangDiagnostics": "hang", "cpuExceptionDiagnostics": "cpu",
         "diskWriteExceptionDiagnostics": "disk writes", "appLaunchDiagnostics": "launch"}


def read(origin, token, query):
    url = urllib.parse.urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or url.username or url.password or url.path or url.query or url.fragment):
        raise ValueError("OTA_INSTALL_ORIGIN must be an HTTPS origin without a path or query.")
    request = urllib.request.Request(origin + "/api/reports" + ("?" + urllib.parse.urlencode(query) if query else ""),
                                     headers={"Authorization": "Bearer " + token})

    # Do not forward the token to a redirected endpoint.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        error.close()
        raise RuntimeError(f"The install site answered HTTP {error.code}.") from None


def text(value):
    """Reports are untrusted input: print only plain single-line text."""
    return "".join(ch if ch.isprintable() else "?" for ch in str(value))[:200]


def rendered(report):
    """A report as lines: each diagnostic, then each stack with its frames, callers below."""
    lines = []
    for key, kind in KINDS.items():
        for entry in report.get(key) if isinstance(report.get(key), list) else []:
            if not isinstance(entry, dict):
                continue
            meta = entry.get("diagnosticMetaData") if isinstance(entry.get("diagnosticMetaData"), dict) else {}
            facts = "  ".join(f"{text(name)}={text(value)}" for name, value in meta.items() if not isinstance(value, (dict, list)))
            lines.append(f"{kind}  {text(report.get('timeStampEnd', ''))}  {facts}")
            tree = entry.get("callStackTree") if isinstance(entry.get("callStackTree"), dict) else {}
            for number, stack in enumerate(tree.get("callStacks") if isinstance(tree.get("callStacks"), list) else []):
                if not isinstance(stack, dict):
                    continue
                lines.append(f"  stack {number}" + ("  (attributed)" if stack.get("threadAttributed") is True else ""))
                roots = stack.get("callStackRootFrames")
                pending = [(frame, 0) for frame in reversed(roots)] if isinstance(roots, list) else []
                while pending:
                    frame, depth = pending.pop()
                    if not isinstance(frame, dict):
                        continue
                    indent = "    " + "  " * min(depth, 40)
                    symbols = frame.get("symbols")
                    symbols = [s for s in symbols if isinstance(s, dict)] if isinstance(symbols, list) else []
                    if symbols:
                        for position, symbol in enumerate(symbols):
                            where = f"  {text(symbol.get('file'))}:{text(symbol.get('line'))}" if symbol.get("file") else ""
                            inlined = "  [inlined]" if position < len(symbols) - 1 else ""
                            lines.append(f"{indent}{text(frame.get('binaryName')):24s} {text(symbol.get('function'))}{where}{inlined}")
                    else:
                        offset = frame.get("offsetIntoBinaryTextSegment")
                        place = f"+0x{offset:x}" if type(offset) is int and offset >= 0 else "?"
                        lines.append(f"{indent}{text(frame.get('binaryName')):24s} {place}")
                    subs = frame.get("subFrames") if isinstance(frame.get("subFrames"), list) else []
                    # One caller continues the same stack; several are branches of a sampled tree.
                    pending += [(sub, depth + (1 if len(subs) > 1 else 0)) for sub in reversed(subs)]
    summary = report.get("symbolication") if isinstance(report.get("symbolication"), dict) else {}
    if summary.get("unreadableSymbols"):
        lines.append("The site's symbol map could not be read for: " + ", ".join(text(uuid) for uuid in summary["unreadableSymbols"]))
    if summary.get("missingSymbols"):
        lines.append("No symbol map on the site for: " + ", ".join(text(uuid) for uuid in summary["missingSymbols"]))
    return lines


def local_reports(directory, search=None):
    """Read an exported diagnostics directory. Never send local files to the service."""
    if not directory.is_dir():
        raise ValueError("Choose the directory containing the exported MetricKit JSON files.")
    reports = []
    for path in directory.rglob("*.json"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            value = json.loads(path.read_bytes())
        except (OSError, ValueError, RecursionError):
            print(f"Unreadable local JSON file: {text(path.name)}", file=sys.stderr)
            continue
        if not isinstance(value, dict) or not any(kind in value for kind in KINDS):
            continue
        lines = rendered(value)
        label = text(path.relative_to(directory))
        if search and search.casefold() not in (" ".join([label, *lines])).casefold():
            continue
        try:
            date = datetime.fromisoformat(value.get("timeStampEnd", "").replace("Z", "+00:00"))
            timestamp = date.replace(tzinfo=date.tzinfo or timezone.utc).timestamp()
        except (AttributeError, ValueError, OSError, OverflowError):
            timestamp = float("-inf")
        reports.append((timestamp, label, value, lines))
    return sorted(reports, key=lambda report: (report[0], report[1]), reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("build", nargs="?")
    parser.add_argument("report", nargs="?", help="A report id, or any unique start of one")
    parser.add_argument("--json", action="store_true", help="Print the site's answer as JSON")
    parser.add_argument("--local", type=Path, help="Read a local export offline, newest first")
    parser.add_argument("--grep", help="Filter local reports by filename, diagnostic kind, fact or frame")
    args = parser.parse_args()
    if args.local:
        if args.build or args.report:
            parser.error("Use --local with an export directory instead of server build and report IDs.")
        records = local_reports(args.local, args.grep)
        if args.json:
            print(json.dumps([record for _, _, record, _ in records], indent=2))
        elif records:
            for _, label, _, lines in records:
                print(label)
                print("\n".join(lines))
        else:
            print("No matching local diagnostic reports.")
        return
    if args.grep:
        parser.error("--grep requires --local")
    origin = os.environ["OTA_INSTALL_ORIGIN"].rstrip("/")
    token = os.environ["OTA_BUILD_TOKEN"]
    if not args.build:
        answer = read(origin, token, {})
    elif not args.report:
        answer = read(origin, token, {"build": args.build})
    else:
        matches = [item["id"] for item in read(origin, token, {"build": args.build})["reports"] if item["id"].startswith(args.report)]
        if len(matches) != 1:
            sys.exit(f"{len(matches)} reports of build {args.build} start with {args.report}.")
        answer = read(origin, token, {"build": args.build, "id": matches[0]})
    if args.json:
        print(json.dumps(answer, indent=2))
    elif not args.build:
        print("\n".join(answer["builds"]) or "No reports.")
    elif not args.report:
        for item in answer["reports"]:
            print(f"{item['id'][:12]}  {item['received']}  {item['bytes']} bytes")
        if answer.get("truncated"):
            print("More reports exist than one listing returns.")
    else:
        print("\n".join(rendered(answer)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        sys.exit(f"Reading reports failed: {error}")
