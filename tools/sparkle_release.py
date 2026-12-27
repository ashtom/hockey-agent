"""Public Sparkle metadata validation; signing is delegated to the official tool."""

import base64
from pathlib import Path
import subprocess


def encoded_bytes(value, length):
    try:
        return (isinstance(value, str) and len(base64.b64decode(value, validate=True)) == length
                and base64.b64encode(base64.b64decode(value)).decode() == value)
    except (ValueError, TypeError):
        return False


def validate_sparkle(value):
    if (not isinstance(value, dict) or set(value) != {"public_ed_key", "ed_signature"}
            or not encoded_bytes(value["public_ed_key"], 32)
            or not encoded_bytes(value["ed_signature"], 64)):
        raise ValueError("Invalid Sparkle public key or EdDSA signature.")
    return dict(value)


def verify_signature(package, sparkle, *, env=None):
    value = validate_sparkle(sparkle)
    subprocess.run(["xcrun", "swift", Path(__file__).with_name("verify-sparkle-signature.swift"),
                    package, value["public_ed_key"], value["ed_signature"]],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
