#!/usr/bin/env python3
"""Archive Apple apps from a JSON config. Reservation and publication are separate steps."""
from archive_contents import check_archive
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import zipfile

from sparkle_package import sign_package
from notarization import notarize
from mac_audit import audit as audit_mac
from capability_gate import verify_cloudkit

DESTINATIONS = {'ios': 'generic/platform=iOS', 'macos': 'generic/platform=macOS',
                'catalyst': 'generic/platform=macOS,variant=Mac Catalyst'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project_args(config, target, root):
    project = target.get('project', config.get('project'))
    workspace = target.get('workspace', config.get('workspace'))
    if 'project' in target:
        workspace = None
    if 'workspace' in target:
        project = None
    require(bool(project) != bool(workspace), 'Choose one project or workspace per target')
    return ['-project' if project else '-workspace', str((root / (project or workspace)).resolve())]


def plan(config, root, output, build, source):
    require(re.fullmatch(r'[1-9][0-9]{0,3}', build), 'Use the service-reserved build number (1–9999)')
    require(re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', source), 'Use a full source commit hash')
    require(isinstance(config.get('targets'), list) and config['targets'], 'Configure at least one target')
    ids = set()
    plans = []
    for target in config['targets']:
        identity = target.get('id', '')
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', identity) and identity not in ids, 'Target IDs must be unique safe path components')
        ids.add(identity)
        platform = target.get('platform')
        require(platform in DESTINATIONS, 'Platform must be ios, macos or catalyst')
        require(bool(target.get('scheme')), 'Each target needs a scheme')
        require(platform == 'ios' or target.get('notary_profile'), 'Mac targets need a notary_profile Keychain alias')
        directory = output / identity
        args = project_args(config, target, root) + ['-scheme', target['scheme'], '-configuration', target.get('configuration', 'Release'), '-destination', DESTINATIONS[platform]]
        command = ['xcrun', 'xcodebuild', *args, '-derivedDataPath', str((root / target.get('derived_data', f'build/beta-{identity}')).resolve()), '-archivePath', str(directory / 'App.xcarchive'), '-jobs', str(config.get('jobs', 4)), f'CURRENT_PROJECT_VERSION={build}', f'BETA_SOURCE_COMMIT={source}']
        source_setting = target.get('source_commit_build_setting', config.get('source_commit_build_setting', 'BETA_SOURCE_COMMIT'))
        require(isinstance(source_setting, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', source_setting), 'Source build setting must be an identifier')
        if source_setting != 'BETA_SOURCE_COMMIT':
            command.append(f'{source_setting}={source}')
        if config.get('allow_provisioning_updates', False):
            command.append('-allowProvisioningUpdates')
        command.append('archive')
        plans.append({'id': identity, 'platform': platform, 'archive_command': command, 'settings_arguments': args})
    return {'schema_version': 1, 'status': 'planned', 'source_commit': source, 'build_number': build, 'targets': plans}


def run(command, log):
    with log.open('wb') as stream:
        subprocess.run([str(x) for x in command], check=True, stdout=stream, stderr=subprocess.STDOUT)


def verify_source(info, configuration, target, source):
    primary = target.get('source_commit_key', configuration.get('source_commit_key'))
    legacy = target.get('legacy_source_commit_keys', configuration.get('legacy_source_commit_keys', []))
    keys = ([primary] if primary else []) + legacy
    if not keys:
        return False
    values = [info[key] for key in keys if key in info]
    require(values and all(value == source for value in values), 'Signed source commit metadata differs or is missing')
    return True


def app_info(app):
    path = app / 'Contents/Info.plist'
    return plistlib.loads((path if path.exists() else app / 'Info.plist').read_bytes())


def validate_profile(profile, info, entitlements, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    expiry = profile.get('ExpirationDate')
    require(isinstance(expiry, datetime.datetime), 'Provisioning profile has no expiry')
    require(expiry.replace(tzinfo=datetime.timezone.utc) > now, 'Provisioning profile expired')
    require(bool(profile.get('ProvisionedDevices')) and not profile.get('ProvisionsAllDevices', False), 'Ad hoc export needs a device-bearing distribution profile')
    allowed = profile.get('Entitlements', {})
    require(allowed.get('get-task-allow') is False and entitlements.get('get-task-allow', False) is False, 'Development signing is not distributable')
    team = entitlements.get('com.apple.developer.team-identifier')
    require(team and team in profile.get('TeamIdentifier', []), 'Signed team differs from profile')
    application = entitlements.get('application-identifier')
    prefixes = profile.get('ApplicationIdentifierPrefix', [])
    require(isinstance(application, str) and any(application == prefix.rstrip('.') + '.' + info['CFBundleIdentifier'] for prefix in prefixes), 'Signed app identity differs from bundle or profile prefix')
    permitted = allowed.get('application-identifier', '')
    require(permitted == application or (permitted.endswith('.*') and application.startswith(permitted[:-1])), 'Profile does not authorize app identity')


def verify_ios(app, directory, build, expected_entitlements, execute, required_devices=(), cloudkit_confirmation=None, source=None):
    devices_by_platform = {}
    bundle_versions = app_info(app)
    bundles = [app, *app.glob('PlugIns/*.appex'), *app.glob('Watch/*.app'), *app.glob('Watch/*.app/PlugIns/*.appex')]
    for index, bundle in enumerate(bundles):
        info = app_info(bundle)
        require(str(info.get('CFBundleVersion')) == build, 'Embedded bundle build differs from reservation')
        require(info.get('CFBundleSupportedPlatforms') == ['iPhoneOS'] or info.get('CFBundleSupportedPlatforms') == ['WatchOS'], 'Simulator or unsupported bundle platform')
        execute(['codesign', '--verify', '--deep', '--strict', bundle], directory / f'ios-signature-{index}.log')
        raw = subprocess.check_output(['codesign', '-d', '--entitlements', ':-', str(bundle)], stderr=subprocess.DEVNULL)
        entitlements = plistlib.loads(raw)
        profile = plistlib.loads(subprocess.check_output(['security', 'cms', '-D', '-i', str(bundle / 'embedded.mobileprovision')]))
        validate_profile(profile, info, entitlements)
        team = entitlements['com.apple.developer.team-identifier']
        require(re.fullmatch(r'[A-Za-z0-9]+', team), 'Invalid iOS signing team')
        execute(['codesign', '--verify', '--strict', '-R=anchor apple generic and certificate leaf[subject.OU] = "' + team + '"', bundle], directory / f'ios-chain-{index}.log')
        executable = bundle / info['CFBundleExecutable']
        architectures = subprocess.check_output(['lipo', '-archs', str(executable)], text=True).split()
        require(bool(architectures) and set(architectures).issubset({'arm64', 'arm64e', 'armv7k', 'arm64_32'}), 'Unsupported iOS/watch architecture')
        for architecture in architectures:
            platform = subprocess.check_output(['xcrun', 'vtool', '-arch', architecture, '-show-build', str(executable)], text=True)
            desired = 'WATCHOS' if info['CFBundleSupportedPlatforms'] == ['WatchOS'] else 'IOS'
            require(re.search(r'^\s*platform ' + desired + r'\s*$', platform, re.M), 'Executable is not a device-platform slice')
            with tempfile.TemporaryDirectory(prefix='ios-signer-') as temporary:
                prefix = Path(temporary) / 'certificate'
                subprocess.check_output(['codesign', '-d', '--extract-certificates=' + str(prefix), '--architecture', architecture, str(bundle)], stderr=subprocess.DEVNULL)
                require(Path(str(prefix) + '0').read_bytes() in profile.get('DeveloperCertificates', []), 'Profile does not authorize signed executable certificate')
        verify_cloudkit(entitlements, cloudkit_confirmation, source, profile.get('Entitlements', {}))
        devices = set(profile['ProvisionedDevices'])
        device_platform = info['CFBundleSupportedPlatforms'][0]
        if device_platform == bundle_versions['CFBundleSupportedPlatforms'][0]:
            require(set(required_devices).issubset(devices), 'Provisioning profile omits a configured required device')
        if device_platform not in devices_by_platform:
            devices_by_platform[device_platform] = devices
        else:
            require(devices_by_platform[device_platform].issubset(devices), 'Embedded profile omits devices admitted by its platform app profile')
        require(info.get('CFBundleShortVersionString') == bundle_versions.get('CFBundleShortVersionString'), 'Embedded bundle version differs from main app')
        for key, value in expected_entitlements.get(info['CFBundleIdentifier'], {}).items():
            require(entitlements.get(key) == value, 'Signed entitlements differ from configured expectations')


def verify_mac(app, directory, info, execute):
    require(all(app_info(app).get(key) == info.get(key) for key in ['CFBundleIdentifier', 'CFBundleVersion', 'CFBundleShortVersionString']), 'Mac package identity differs from archive')
    execute(['codesign', '--verify', '--deep', '--strict', app], directory / 'zip-codesign.log')
    execute(['xcrun', 'stapler', 'validate', app], directory / 'zip-stapler.log')
    execute(['spctl', '--assess', '--type', 'execute', '--verbose=4', app], directory / 'zip-gatekeeper.log')
    executable = app / 'Contents/MacOS' / app_info(app)['CFBundleExecutable']
    architectures = subprocess.check_output(['lipo', '-archs', str(executable)], text=True).split()
    require(architectures and set(architectures).issubset({'arm64', 'x86_64'}), 'Unexpected Mac architectures')
    return architectures


def export_options(config, target, root, arguments, directory):
    if target.get('export_options'):
        options = plistlib.loads((root / target['export_options']).read_bytes())
    else:
        data = subprocess.check_output(['xcrun', 'xcodebuild', *arguments, '-showBuildSettings', '-json'])
        settings = json.loads(data)
        teams = {item['buildSettings'].get('DEVELOPMENT_TEAM') for item in settings if item['buildSettings'].get('WRAPPER_EXTENSION') == 'app'} - {None, ''}
        require(len(teams) == 1, 'Set one signing team in the project or supply export_options')
        options = {'method': 'release-testing' if target['platform'] == 'ios' else 'developer-id', 'teamID': teams.pop(), 'signingStyle': 'automatic'}
    require(options.get('method') in (('ad-hoc', 'release-testing') if target['platform'] == 'ios' else ('developer-id',)), 'Export method must match the target platform')
    options.update(destination='export', manageAppVersionAndBuildNumber=False)
    path = directory / 'ExportOptions.plist'
    path.write_bytes(plistlib.dumps(options))
    return path


def package(config, root, output, build, source, execute=run, resume=False):
    result = plan(config, root, output, build, source)
    for target in config['targets']:
        project = Path(project_args(config, target, root)[1])
        actual = subprocess.check_output(['git', '-C', str(project.parent), 'rev-parse', 'HEAD'], text=True).strip()
        require(actual == source, 'Project checkout differs from the requested source commit')
        require(not subprocess.check_output(['git', '-C', str(project.parent), 'status', '--porcelain'], text=True).strip(), 'Archive from a clean source checkout')
    request = {**result, 'configuration': config}
    if resume:
        require(output.exists() and json.loads((output / 'request.json').read_text()) == request, 'Resume requires the identical source, build, paths and configuration')
    else:
        require(not output.exists(), 'Choose a new output directory; preserve previous artifacts for recovery')
        output.mkdir(parents=True)
        (output / 'request.json').write_text(json.dumps(request, indent=2) + '\n')
    targets = []
    for target, planned in zip(config['targets'], result['targets']):
        directory = output / target['id']
        directory.mkdir(exist_ok=resume)
        archive = directory / 'App.xcarchive'
        if not (resume and (directory / 'archive-complete').exists()):
            execute(planned['archive_command'], directory / 'archive.log')
            (directory / 'archive-complete').touch()
        options = export_options(config, target, root, planned['settings_arguments'], directory)
        destination = directory / 'export'
        command = ['xcrun', 'xcodebuild', '-exportArchive', '-archivePath', archive, '-exportOptionsPlist', options, '-exportPath', destination]
        if config.get('allow_provisioning_updates', False):
            command.append('-allowProvisioningUpdates')
        if not (resume and (directory / 'export-complete').exists()):
            execute(command, directory / 'export.log')
            (directory / 'export-complete').touch()
        apps = list((archive / 'Products/Applications').glob('*.app'))
        require(len(apps) == 1, 'Each archive must contain one primary application')
        info = app_info(apps[0])
        verify_source(info, config, target, source)
        require(str(info.get('CFBundleVersion')) == build, 'Archived build differs from reservation')
        entry = {'id': target['id'], 'platform': target['platform'], 'bundle_identifier': info['CFBundleIdentifier'], 'version': info['CFBundleShortVersionString'], 'build_number': build, 'source_commit': source, 'minimum_os_version': info.get('MinimumOSVersion', info.get('LSMinimumSystemVersion'))}
        if target['platform'] == 'ios':
            files = list(destination.glob('*.ipa'))
            require(len(files) == 1, 'Expected one exported IPA')
            artifact = files[0]
        else:
            files = list(destination.glob('*.app'))
            require(len(files) == 1, 'Expected one exported Mac app')
            app = files[0]
            execute(['codesign', '--verify', '--deep', '--strict', app], directory / 'codesign.log')
            submission = directory / 'notary-upload.zip'
            if not (resume and submission.exists()):
                execute(['ditto', '-c', '-k', '--keepParent', app, submission], directory / 'notary-zip.log')
            notarize(submission, directory, target['notary_profile'], execute)
            execute(['xcrun', 'stapler', 'staple', app], directory / 'staple.log')
            execute(['xcrun', 'stapler', 'validate', app], directory / 'stapler-validate.log')
            execute(['spctl', '--assess', '--type', 'execute', '--verbose=4', app], directory / 'gatekeeper.log')
            artifact = directory / 'App-Mac.zip'
            execute(['ditto', '-c', '-k', '--keepParent', app, artifact], directory / 'package.log')
            entry['notarized'] = True
        check_archive(artifact, target['platform'])
        if target['platform'] == 'ios':
            with zipfile.ZipFile(artifact) as ipa:
                main = [name for name in ipa.namelist() if re.fullmatch(r'Payload/[^/]+[.]app/Info[.]plist', name)]
                require(len(main) == 1, 'IPA must contain one primary app')
                exported = plistlib.loads(ipa.read(main[0]))
                require(all(exported.get(key) == info.get(key) for key in ['CFBundleIdentifier', 'CFBundleVersion', 'CFBundleShortVersionString']), 'Exported IPA identity differs from archive')
            extracted = directory / 'verify-ipa'
            execute(['ditto', '-x', '-k', artifact, extracted], directory / 'extract-ipa.log')
            verify_ios(extracted / main[0].removesuffix('/Info.plist'), directory, build, target.get('expected_entitlements', {}), execute, target.get('required_devices', []), (root / target['cloudkit_confirmation']) if target.get('cloudkit_confirmation') else None, source)
        else:
            extracted = directory / 'verify-mac'
            execute(['ditto', '-x', '-k', artifact, extracted], directory / 'extract-mac.log')
            restored = list(extracted.glob('*.app'))
            require(len(restored) == 1, 'Mac ZIP must contain one app')
            entry['architectures'] = verify_mac(restored[0], directory, info, execute)
            entry['signing_evidence'] = audit_mac(restored[0], target['platform'], target.get('expected_entitlements'))
            for evidence in entry['signing_evidence']:
                verify_cloudkit(evidence['entitlements'], (root / target['cloudkit_confirmation']) if target.get('cloudkit_confirmation') else None, source, evidence.get('profile_entitlements'))
            entry.update(sign_package(restored[0], app_info(restored[0]), artifact, config, target, root))
        exported_info = exported if target['platform'] == 'ios' else app_info(restored[0])
        entry['source_provenance'] = 'signed_metadata' if verify_source(exported_info, config, target, source) else 'verified_checkout'
        entry.update(version=exported_info['CFBundleShortVersionString'], executable=exported_info.get('CFBundleExecutable'), display_name=exported_info.get('CFBundleDisplayName', exported_info.get('CFBundleName')), minimum_os_version=exported_info.get('MinimumOSVersion', exported_info.get('LSMinimumSystemVersion')))
        entry.update(artifact=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(), size_bytes=artifact.stat().st_size)
        dsyms = archive / 'dSYMs'
        if dsyms.exists():
            symbols = directory / 'dSYMs.zip'
            execute(['ditto', '-c', '-k', '--keepParent', dsyms, symbols], directory / 'symbols.log')
            entry['symbols'] = str(symbols)
            maps = directory / 'symbol-maps'
            execute([sys.executable, Path(__file__).with_name('build-symbol-map.py'), dsyms, maps, root], directory / 'symbol-maps.log')
            entry['symbol_maps'] = str(maps)
        symbol_receipt(entry)
        targets.append(entry)
        (directory / 'result.json').write_text(json.dumps(entry, indent=2) + '\n')
    result.update(status='packaged', targets=targets)
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def symbol_receipt(entry):
    if entry.get('symbols'):
        entry['symbols_sha256'] = hashlib.sha256(Path(entry['symbols']).read_bytes()).hexdigest()
    if entry.get('symbol_maps'):
        entry['symbol_maps_manifest'] = [
            {'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size_bytes': path.stat().st_size}
            for path in sorted(Path(entry['symbol_maps']).glob('*.json.gz'))]
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--build-number', required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    root = args.config.resolve().parent
    if args.dry_run:
        result = plan(config, root, args.output.resolve(), args.build_number, args.source_commit)
    else:
        result = package(config, root, args.output.resolve(), args.build_number, args.source_commit, resume=args.resume)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
