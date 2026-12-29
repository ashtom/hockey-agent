#!/usr/bin/env python3
"""Read candidate Xcode containers, schemes and selected Release build settings."""
import argparse
import json
import os
import plistlib
import re
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from xml.parsers.expat import ExpatError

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
        "SDKROOT", "DEPLOYMENT_LOCATION", "SKIP_INSTALL", "INSTALL_PATH",
        "WRAPPER_EXTENSION", "SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD", "TARGET_NAME",
        "EFFECTIVE_PLATFORM_NAME", "SDK_VARIANT", "SDK_NAME")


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
    report = json.loads(result.stdout)
    # Xcode can exit successfully with a per-target error and empty settings.
    if isinstance(report, list) and any(item.get('error') for item in report):
        raise ValueError('Xcode could not read target build settings')
    return report


def inspect_project(path, scheme, platform, configuration):
    if path.suffix not in CONTAINERS or not path.is_dir():
        raise ValueError(f"Expected an existing .xcodeproj or .xcworkspace: {path}")
    base = [CONTAINERS[path.suffix], str(path.resolve())]
    if not scheme:
        listing = read_xcode([*base, "-list"])
        info = listing["project" if path.suffix == ".xcodeproj" else "workspace"]
        return {key: info[key] for key in ("name", "schemes", "targets", "configurations") if key in info}
    mac_product = platform in ('macos', 'catalyst')
    if mac_product:
        if configuration is None:
            shared = archive_scheme(path, scheme)
            configuration = shared['configuration'] if shared else 'Release'
        items = inspect_archive(path, scheme, platform, configuration)
    else:
        configuration = configuration or 'Release'
        items = read_xcode([*base, '-scheme', scheme, '-configuration', configuration,
                            '-destination', DESTINATIONS[platform], '-showBuildSettings'])
    targets = []
    for item in items:
        settings = item["buildSettings"]
        target = {"target": item.get("target", settings.get("TARGET_NAME")),
                  **{key: settings[key] for key in KEYS if settings.get(key)}}
        if mac_product:
            candidates, _ = shipping_candidates([item], platform)
            if candidates:
                target['app_sandbox'] = candidates[0]['app_sandbox']
        targets.append(target)
    if not targets:
        raise ValueError(f"No settings found for scheme {scheme} on {platform}")
    return {"scheme": scheme, "platform": platform, "configuration": configuration, "targets": targets}


def archive_scheme(path, scheme):
    possible = [path / 'xcshareddata/xcschemes' / (scheme + '.xcscheme')]
    if path.suffix == '.xcworkspace':
        document = path / 'contents.xcworkspacedata'
        if document.is_file():
            def references(element, base):
                location = element.get('location', '')
                kind, _, relative = location.partition(':')
                resolved = (Path(relative) if kind == 'absolute' else (path.parent if kind == 'container' else base) / relative).resolve() if location else base
                if element.tag == 'FileRef' and resolved.suffix == '.xcodeproj':
                    possible.append(resolved / 'xcshareddata/xcschemes' / (scheme + '.xcscheme'))
                for child in element:
                    references(child, resolved if element.tag == 'Group' else base)
            references(ET.parse(document).getroot(), path.parent)
    matches = sorted({candidate.resolve() for candidate in possible if candidate.is_file()})
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError('Ambiguous shared scheme definition')
    document = ET.parse(matches[0]).getroot()
    action = document.find('ArchiveAction')
    if action is None:
        raise ValueError('Shared scheme has no Archive action')
    names = {reference.get('BlueprintName') for entry in document.findall('./BuildAction/BuildActionEntries/BuildActionEntry')
             if entry.get('buildForArchiving') == 'YES'
             for reference in entry.findall('BuildableReference')}
    return {'configuration': action.get('buildConfiguration', 'Release'), 'targets': names}


def read_destinations(path, scheme):
    command = ['xcodebuild', CONTAINERS[path.suffix], str(path.resolve()), '-scheme', scheme, '-showdestinations']
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True)
    available = re.split(r'Ineligible(?: build)? destinations', result.stdout, maxsplit=1, flags=re.I)[0]
    found = set()
    for block in re.findall(r'\{([^{}]+)\}', available):
        if re.search(r'(?:^|,)\s*error:', block):
            continue
        match = re.search(r'(?:^|,)\s*platform:([^,}]+)', block)
        if not match:
            continue
        platform = match[1].strip()
        if platform == 'iOS':
            found.add('ios')
        elif platform == 'macOS':
            variant = re.search(r'(?:^|,)\s*variant:([^,}]+)', block)
            if variant and variant[1].strip() == 'Mac Catalyst':
                found.add('catalyst')
            elif variant and ('Designed for' in variant[1]):
                found.add('designed_for_ipad')
            elif not variant:
                found.add('macos')
    return found


def inspect_archive(path, scheme, platform, configuration):
    destination = DESTINATIONS['ios' if platform == 'designed_for_ipad' else platform]
    return read_xcode([CONTAINERS[path.suffix], str(path.resolve()), '-scheme', scheme,
                       '-configuration', configuration, '-destination', destination,
                       'archive', '-showBuildSettings'])


def expand_setting(value, settings):
    """Expand ordinary Xcode references; leave unresolved or cyclic inputs unknown."""
    for _ in range(10):
        if '$' not in value:
            return value
        def replace(match):
            return settings.get(match[1] or match[2], match[0])
        expanded = re.sub(r'\$\((\w+)\)|\$\{(\w+)\}', replace, value)
        if expanded == value:
            break
        value = expanded
    return None


def app_sandbox(settings):
    enabled = settings.get('ENABLE_APP_SANDBOX')
    if enabled == 'YES':
        return 'enabled'
    # A custom signing invocation can supply entitlements outside Xcode's plist.
    if '--entitlements' in settings.get('OTHER_CODE_SIGN_FLAGS', ''):
        return 'unknown'
    negative = 'disabled' if enabled == 'NO' else 'unknown'
    path_text = expand_setting(settings.get('CODE_SIGN_ENTITLEMENTS', ''), settings)
    if path_text is None:
        return 'unknown'
    path_text = path_text.strip().strip('"')
    if not path_text:
        return negative
    path = Path(path_text)
    if not path.is_absolute():
        root = expand_setting(settings.get('SRCROOT') or settings.get('PROJECT_DIR', ''), settings)
        if not root or not Path(root).is_absolute():
            return 'unknown'
        path = Path(root) / path
    try:
        if not path.is_file():
            return 'unknown'
        with path.open('rb') as stream:
            entitlements = plistlib.load(stream)
        if not isinstance(entitlements, dict):
            return 'unknown'
        value = entitlements.get('com.apple.security.app-sandbox', False)
        if isinstance(value, str):
            value = expand_setting(value, settings)
            if value in ('YES', 'true'):
                return 'enabled'
            if value not in ('NO', 'false'):
                return 'unknown'
        elif value is True:
            return 'enabled'
        elif value is not False:
            return 'unknown'
        return negative
    except (OSError, ValueError, plistlib.InvalidFileException, ExpatError):
        return 'unknown'


def shipping_candidates(items, platform):
    candidates = []
    uncertain = False
    for item in items:
        settings = item.get('buildSettings', {})
        if settings.get('PRODUCT_TYPE') != 'com.apple.product-type.application':
            continue
        if settings.get('SKIP_INSTALL') == 'YES':
            continue
        if settings.get('INSTALL_PATH') not in (None, '', '/Applications'):
            continue
        if (settings.get('SKIP_INSTALL') != 'NO' or settings.get('INSTALL_PATH') != '/Applications'
                or settings.get('DEPLOYMENT_LOCATION') != 'YES' or not settings.get('PRODUCT_BUNDLE_IDENTIFIER')):
            uncertain = True
            continue
        sdk = str(settings.get('SDKROOT', '')).lower()
        declared = settings.get('SUPPORTED_PLATFORMS', '').split()
        effective = settings.get('EFFECTIVE_PLATFORM_NAME', '')
        if platform in ('ios', 'designed_for_ipad'):
            matched = ('iphoneos' in sdk and 'simulator' not in sdk and 'iphoneos' in declared)
        elif platform == 'catalyst':
            matched = ('macosx' in sdk and settings.get('SUPPORTS_MACCATALYST') == 'YES' and (effective == '-maccatalyst' or settings.get('SDK_VARIANT') == 'macabi'))
        else:
            matched = ('macosx' in sdk and 'macosx' in declared and effective != '-maccatalyst' and settings.get('SDK_VARIANT') != 'macabi')
        if not matched:
            uncertain = True
            continue
        if platform == 'designed_for_ipad':
            enabled = settings.get('SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD')
            if enabled == 'NO':
                continue
            if enabled != 'YES':
                uncertain = True
                continue
        candidates.append({'target': item.get('target', settings.get('TARGET_NAME')),
                           'bundle_identifier': settings['PRODUCT_BUNDLE_IDENTIFIER'],
                           'product_name': settings.get('PRODUCT_NAME'),
                           'settings': {key: settings[key] for key in KEYS if settings.get(key)}})
        if platform in ('macos', 'catalyst'):
            candidates[-1]['app_sandbox'] = app_sandbox(settings)
    return candidates, uncertain


def discover_platforms(path, configuration=None, scheme=None):
    path = path.resolve()
    if path.suffix in CONTAINERS:
        paths = [path]
    else:
        if not path.is_dir():
            raise ValueError('Choose an app directory or Xcode container')
        paths = [path / relative for relative in containers(path)]
    report = {'schema_version': 1, 'containers': [], 'selection_required': False}
    for container in paths:
        record = {'path': str(container), 'schemes': []}
        report['containers'].append(record)
        try:
            listing = inspect_project(container, None, None, configuration or 'Release')
            schemes = listing.get('schemes', [])
            if scheme:
                if scheme not in schemes:
                    raise ValueError('Requested scheme is absent from Xcode listing')
                schemes = [scheme]
        except (ValueError, KeyError, OSError, subprocess.SubprocessError, ET.ParseError):
            record.update(status='unknown', reason='Xcode container listing failed; inspect local diagnostics')
            report['selection_required'] = True
            continue
        for name in schemes:
            entry = {'scheme': name, 'platforms': [], 'selection_required': False}
            record['schemes'].append(entry)
            try:
                shared = archive_scheme(container, name)
                selected_configuration = configuration or (shared['configuration'] if shared else 'Release')
                entry['configuration'] = selected_configuration
                if shared is not None and not shared['targets']:
                    entry.update(status='unsupported', reason='No targets enabled for archiving', archive_inspected=True, app_products_found=False)
                    entry['platforms'] = [{'platform': value, 'status': 'unsupported', 'candidates': [], 'reason': 'No targets enabled for archiving', 'evidence': {'action': 'archive', 'configuration': selected_configuration}} for value in ['ios', 'macos', 'catalyst', 'designed_for_ipad']]
                    continue
                available = read_destinations(container, name)
            except (ValueError, OSError, subprocess.SubprocessError, ET.ParseError):
                entry.update(status='unknown', reason='Xcode destination inspection failed; inspect local diagnostics', selection_required=True)
                report['selection_required'] = True
                continue
            archive_settings = {}
            for platform in ['ios', 'macos', 'catalyst', 'designed_for_ipad']:
                destination = DESTINATIONS['ios' if platform == 'designed_for_ipad' else platform]
                value = {'platform': platform, 'status': 'unsupported', 'candidates': [],
                         'evidence': {'destination': destination, 'action': 'archive', 'configuration': selected_configuration, 'shared_scheme': shared is not None}}
                entry['platforms'].append(value)
                if platform not in available:
                    value['reason'] = 'No eligible Xcode destination'
                    continue
                try:
                    archive_platform = 'ios' if platform == 'designed_for_ipad' else platform
                    if archive_platform not in archive_settings:
                        archive_settings[archive_platform] = inspect_archive(container, name, archive_platform, selected_configuration)
                    items = archive_settings[archive_platform]
                    if shared is not None:
                        items = [item for item in items if item.get('target', item.get('buildSettings', {}).get('TARGET_NAME')) in shared['targets']]
                    entry['archive_inspected'] = True
                    entry['app_products_found'] = entry.get('app_products_found', False) or any(item.get('buildSettings', {}).get('PRODUCT_TYPE') == 'com.apple.product-type.application' and item.get('buildSettings', {}).get('SKIP_INSTALL') != 'YES' for item in items)
                    candidates, uncertain = shipping_candidates(items, platform)
                    value['candidates'] = candidates
                    value['status'] = 'unknown' if uncertain else ('supported' if candidates else 'unsupported')
                    if uncertain:
                        value['reason'] = 'Application archive installation flags are incomplete'
                    elif not candidates:
                        value['reason'] = 'No installable application product in this archive action'
                    if platform == 'designed_for_ipad':
                        value['distribution'] = 'ios_compatibility'
                    if platform != 'designed_for_ipad' and (uncertain or len(candidates) > 1):
                        entry['selection_required'] = True
                except (ValueError, KeyError, OSError, subprocess.SubprocessError):
                    value.update(status='unknown', reason='Xcode archive settings failed; inspect local diagnostics')
                    if platform != 'designed_for_ipad':
                        entry['selection_required'] = True
            report['selection_required'] |= entry['selection_required']
    supported = set()
    identities = {}
    uncertain = False
    for container in report['containers']:
        uncertain |= container.get('status') == 'unknown'
        for entry in container['schemes']:
            uncertain |= entry.get('status') == 'unknown'
            evidence = [candidate['settings'] for value in entry['platforms'] for candidate in value['candidates']]
            for value in entry['platforms']:
                platform = value['platform']
                if value['status'] == 'unsupported' and value.get('reason') == 'No eligible Xcode destination':
                    # Installation SDKs can be absent even when the project supports a platform.
                    # Only explicit target settings may establish non-support.
                    def configured(settings):
                        platforms = settings.get('SUPPORTED_PLATFORMS', '').split()
                        if platform == 'ios':
                            return 'iphoneos' in platforms or settings.get('SUPPORTS_MACCATALYST') == 'YES'
                        if platform == 'catalyst':
                            return settings.get('SUPPORTS_MACCATALYST') == 'YES'
                        if platform == 'designed_for_ipad':
                            return 'iphoneos' in platforms and settings.get('SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD') == 'YES'
                        return 'macosx' in platforms and settings.get('EFFECTIVE_PLATFORM_NAME') != '-maccatalyst' and settings.get('SDK_VARIANT') != 'macabi'
                    if entry.get('archive_inspected') and not entry.get('app_products_found'):
                        value['reason'] = 'No installable application product in this archive action'
                    elif not evidence or any(configured(settings) for settings in evidence):
                        value.update(status='unknown', reason='Eligible destination unavailable; support may require another SDK or host')
                uncertain |= platform != 'designed_for_ipad' and value['status'] == 'unknown'
                if value['status'] == 'supported':
                    supported.add(platform)
                    identities.setdefault(platform, set()).update(candidate['bundle_identifier'] for candidate in value['candidates'])
    report['detected_platforms'] = sorted(supported - {'designed_for_ipad'})
    report['ambiguous_platforms'] = sorted(platform for platform, values in identities.items() if len(values) > 1)
    ios = 'ios' in supported
    mac = bool(supported & {'macos', 'catalyst'})
    report['classification'] = ('both' if ios and mac else 'unknown' if uncertain else 'no_shipping_app' if not (ios or mac)
                                else 'ios_only' if ios else 'mac_only')
    report['designed_for_ipad'] = 'designed_for_ipad' in supported
    if ios and 'macos' in supported and not (identities.get('ios', set()) & identities.get('macos', set())):
        # Distinct native Mac products may belong to separate applications even in one checkout.
        report['selection_required'] = True
        report['family_confirmation_required'] = True
    report['selection_required'] |= uncertain or bool(report['ambiguous_platforms']) or not supported
    if not paths:
        report.update(status='unknown', reason='No Xcode containers found', selection_required=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="App repo directory, .xcworkspace or .xcodeproj")
    parser.add_argument("--scheme")
    parser.add_argument("--detect-platforms", action="store_true", help="Inspect eligible destinations and archive products without building")
    parser.add_argument("--platform", choices=DESTINATIONS)
    parser.add_argument("--configuration", help="Override the Archive configuration (iOS scheme inspection defaults to Release)")
    args = parser.parse_args()
    if args.detect_platforms:
        if args.platform:
            parser.error("--detect-platforms determines platforms; omit --platform")
        print(json.dumps(discover_platforms(args.path, args.configuration, args.scheme), indent=2))
        return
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
