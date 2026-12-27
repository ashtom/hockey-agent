#!/usr/bin/env python3
"""Read candidate Xcode containers, schemes and selected Release build settings."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

DESTINATIONS = {
    "ios": "generic/platform=iOS",
    "macos": "generic/platform=macOS",
    "catalyst": "generic/platform=macOS,variant=Mac Catalyst",
}
SKIP = {".build", ".git", ".swiftpm", "DerivedData", "SourcePackages", "Pods", "Carthage",
        "build", "artifacts", "node_modules", "xcuserdata", ".vercel"}
CONTAINERS = {".xcodeproj": "-project", ".xcworkspace": "-workspace"}
# Use an allowlist: custom Xcode settings can contain credentials.
KEYS = ("PRODUCT_NAME", "EXECUTABLE_NAME", "PRODUCT_BUNDLE_IDENTIFIER", "PRODUCT_TYPE", "MARKETING_VERSION",
        "CURRENT_PROJECT_VERSION", "DEVELOPMENT_TEAM", "CODE_SIGN_STYLE", "CODE_SIGN_IDENTITY",
        "PROVISIONING_PROFILE_SPECIFIER", "CODE_SIGN_ENTITLEMENTS", "INFOPLIST_FILE",
        "GENERATE_INFOPLIST_FILE", "SUPPORTED_PLATFORMS", "SUPPORTS_MACCATALYST",
        "SDKROOT", "DEPLOYMENT_LOCATION")


def containers(root):
    root = root.resolve()
    matches = []
    for current, dirs, _ in os.walk(root):
        descend = []
        for name in sorted(dirs):
            path = Path(current) / name
            if name in SKIP or name.startswith(".") or path.is_symlink():
                continue
            if path.suffix in CONTAINERS:
                matches.append(str(path.relative_to(root)))
            else:
                descend.append(name)
        dirs[:] = descend
    return sorted(matches)


def read_xcode(args):
    # Leave Xcode diagnostics on stderr for the developer to inspect locally.
    result = subprocess.run(["xcodebuild", *args, "-json"], stdout=subprocess.PIPE,
                            text=True, check=True)
    return json.loads(result.stdout)


def inspect_project(path, scheme, platform, configuration):
    if path.suffix not in CONTAINERS or not path.is_dir():
        raise ValueError(f"Expected an existing .xcodeproj or .xcworkspace: {path}")
    base = [CONTAINERS[path.suffix], str(path.resolve())]
    if not scheme:
        listing = read_xcode([*base, "-list"])
        info = listing["project" if path.suffix == ".xcodeproj" else "workspace"]
        return {key: info[key] for key in ("name", "schemes", "targets", "configurations") if key in info}
    command = [*base, "-scheme", scheme, "-configuration", configuration, "-destination",
               DESTINATIONS[platform], "-showBuildSettings"]
    targets = []
    for item in read_xcode(command):
        settings = item["buildSettings"]
        targets.append({"target": item.get("target", settings.get("TARGET_NAME")),
                        **{key: settings[key] for key in KEYS if settings.get(key)}})
    if not targets:
        raise ValueError(f"No settings found for scheme {scheme} on {platform}")
    return {"scheme": scheme, "platform": platform, "configuration": configuration, "targets": targets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="App repo directory, .xcworkspace or .xcodeproj")
    parser.add_argument("--scheme")
    parser.add_argument("--platform", choices=DESTINATIONS)
    parser.add_argument("--configuration", default="Release")
    args = parser.parse_args()
    if bool(args.scheme) != bool(args.platform):
        parser.error("Use --scheme and --platform together")
    if args.path.suffix in CONTAINERS:
        report = inspect_project(args.path, args.scheme, args.platform, args.configuration)
    else:
        if not args.path.is_dir() or args.scheme:
            parser.error("Choose an Xcode container for scheme inspection, or a directory to list containers")
        report = {"containers": containers(args.path)}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Discovery failed: {error}")
