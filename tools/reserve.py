#!/usr/bin/env python3
"""Reserve a build once per receipt; reuse the receipt on every retry."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib import error, parse, request
import uuid


def save(path, record):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(record, tmp, indent=2)
        tmp.write("\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(origin, key, token):
    req = request.Request(origin + "/api/build-number", method="POST", data=b"{}",
                          headers={"Authorization": "Bearer " + token, "Idempotency-Key": key,
                                   "Content-Type": "application/json"})
    with request.build_opener(NoRedirect()).open(req, timeout=30) as reply:
        return json.load(reply)["build_number"]


def reserve(origin, source, path, token, send=post):
    url = parse.urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or url.username is not None or
            url.password is not None or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Provide the confirmed production HTTPS origin without a path or credentials")
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", source):
        raise ValueError("Use the full Git SHA of the candidate")
    origin = origin.rstrip("/")
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            record = json.loads(path.read_text())
            if (record["origin"], record["source_commit"]) != (origin, source):
                raise ValueError("Receipt belongs to another origin or commit; choose a fresh release directory")
        else:
            record = {"origin": origin, "source_commit": source, "idempotency_key": str(uuid.uuid4())}
            save(path, record)
        if "build_number" not in record:
            if not token:
                raise ValueError("Load OTA_BUILD_TOKEN from the developer's secret store")
            number = send(origin, record["idempotency_key"], token)
            if not str(number).isdigit() or not 1 <= int(number) <= 9999:
                raise ValueError("Unexpected reservation response; retain the receipt and retry")
            record["build_number"] = int(number)
            save(path, record)
        return record["build_number"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    print(reserve(args.origin, args.source_commit, args.receipt, os.getenv("OTA_BUILD_TOKEN")))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, error.URLError) as exc:
        sys.exit(f"Reservation failed: {exc}")
