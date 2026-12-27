#!/usr/bin/env python3
"""Verify existing signed exports using explicit developer-trusted source metadata."""
from archive_contents import check_archive
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import sys
import zipfile

from package import app_info, require, run, verify_ios, verify_mac, symbol_receipt, verify_source
from mac_audit import audit
from sparkle_package import sign_package
from capability_gate import verify_cloudkit


def import_artifacts(config, metadata, root, output, execute=run):
    source = metadata.get('source_commit', '')
    build = str(metadata.get('build_number', ''))
    require(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', source), 'Trusted full source commit required')
    require(re.fullmatch(r'[1-9][0-9]{0,3}', build), 'Trusted reserved build number required')
    require(metadata.get('trusted_by_developer') is True, 'Explicit developer trust in source provenance required')
    require(not output.exists(), 'Choose a new verification output directory')
    configured = {target['id']: target for target in config['targets']}
    require(set(configured) == {target['id'] for target in metadata['targets']}, 'Artifact target set differs from configuration')
    output.mkdir(parents=True)
    results = []
    for value in metadata['targets']:
        target = configured[value['id']]
        platform = target['platform']
        require(platform in ('ios', 'macos', 'catalyst'), 'Unsupported artifact platform')
        artifact = (root / value['artifact']).resolve()
        require(hashlib.sha256(artifact.read_bytes()).hexdigest() == value['sha256'], 'Trusted artifact checksum differs')
        directory = output / target['id']
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', target['id']), 'Invalid target identifier')
        directory.mkdir()
        check_archive(artifact, platform)
        extracted = directory / 'extracted'
        execute(['ditto', '-x', '-k', artifact, extracted], directory / 'extract.log')
        apps = list((extracted / 'Payload').glob('*.app')) if platform == 'ios' else list(extracted.glob('*.app'))
        require(len(apps) == 1, 'Expected exactly one exported app')
        app = apps[0]
        info = app_info(app)
        require(info['CFBundleIdentifier'] == value['bundle_identifier'] and info['CFBundleShortVersionString'] == value['version'] and str(info['CFBundleVersion']) == build, 'Signed artifact identity differs from trusted metadata')
        entry = {'id': target['id'], 'platform': platform, 'artifact': str(artifact), 'sha256': value['sha256'], 'size_bytes': artifact.stat().st_size, 'bundle_identifier': info['CFBundleIdentifier'], 'version': info['CFBundleShortVersionString'], 'build_number': build, 'source_commit': source, 'source_provenance': 'developer_asserted', 'minimum_os_version': info.get('MinimumOSVersion', info.get('LSMinimumSystemVersion')), 'display_name': info.get('CFBundleDisplayName', info.get('CFBundleName')), 'executable': info.get('CFBundleExecutable')}
        if verify_source(info, config, target, source):
            entry['source_provenance'] = 'signed_metadata'
        confirmation = root / target['cloudkit_confirmation'] if target.get('cloudkit_confirmation') else None
        if platform == 'ios':
            verify_ios(app, directory, build, target.get('expected_entitlements', {}), execute, target.get('required_devices', []), confirmation, source)
        else:
            entry['architectures'] = verify_mac(app, directory, info, execute)
            entry['signing_evidence'] = audit(app, platform, target.get('expected_entitlements'))
            for evidence in entry['signing_evidence']:
                verify_cloudkit(evidence['entitlements'], confirmation, source, evidence.get('profile_entitlements'))
            entry.update(sign_package(app, info, artifact, config, target, root))
            entry['notarized'] = True
        for key in ['symbols', 'symbol_maps']:
            if value.get(key):
                path = (root / value[key]).resolve()
                require(path.exists(), 'Declared symbol artifact is missing')
                entry[key] = str(path)
        require(value.get('symbols_status') in ('provided', 'unavailable'), 'Explicit symbols_status provided/unavailable required')
        if value['symbols_status'] == 'provided':
            require(bool(entry.get('symbols')), 'Provided dSYMs must have a path')
        else:
            print('Imported artifact has no supplied dSYMs; retaining explicit unavailable status', file=sys.stderr)
        entry['symbols_status'] = value['symbols_status']
        symbol_receipt(entry)
        for key in ['symbols_sha256', 'symbol_maps_manifest']:
            if key in entry:
                require(value.get(key) == entry[key], 'Symbol bytes differ from trusted import metadata')
        require(hashlib.sha256(artifact.read_bytes()).hexdigest() == value['sha256'], 'Artifact changed during verification')
        results.append(entry)
    result = {'schema_version': 1, 'status': 'packaged', 'source_commit': source, 'build_number': build, 'targets': results}
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--metadata', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--reservation', type=Path, help='Optional existing service reservation to cross-check')
    args = parser.parse_args()
    metadata = json.loads(args.metadata.read_text())
    if args.reservation:
        reservation = json.loads(args.reservation.read_text())
        require(str(reservation['build_number']) == str(metadata['build_number']) and reservation['source_commit'] == metadata['source_commit'], 'Reservation differs from trusted import metadata')
    print(json.dumps(import_artifacts(json.loads(args.config.read_text()), metadata, args.config.resolve().parent, args.output.resolve()), indent=2))


if __name__ == '__main__':
    main()
