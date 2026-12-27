"""Audit Developer ID signatures and provisioning for each Mac executable slice."""
import datetime
from fnmatch import fnmatchcase
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile


def require(value, message):
    if not value:
        raise ValueError(message)


def permitted(value, allowed):
    if isinstance(allowed, list) and not isinstance(value, list):
        return any(permitted(value, candidate) for candidate in allowed)
    if isinstance(value, str) and isinstance(allowed, str):
        return fnmatchcase(value, allowed)
    if isinstance(value, list) and isinstance(allowed, list):
        return all(any(permitted(item, candidate) for candidate in allowed) for item in value)
    return value == allowed


def audit(app, platform, expected=None, output=subprocess.check_output):
    bundles = [app]
    for child in app.rglob('*'):
        if child.is_symlink() or child.suffix not in {'.app', '.appex', '.bundle', '.xpc'}:
            continue
        plist = child / 'Contents/Info.plist'
        if plist.is_file() and plistlib.loads(plist.read_bytes()).get('CFBundleExecutable'):
            bundles.append(child)
    evidence = []
    main_team = None
    main_info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    main_architectures = set()
    for bundle in bundles:
        contents = bundle / 'Contents'
        info = plistlib.loads((contents / 'Info.plist').read_bytes())
        identifier = info['CFBundleIdentifier']
        require(re.fullmatch(r'[A-Za-z0-9.-]+', identifier), 'Invalid bundle identifier')
        # A Sparkle helper is native AppKit code with its own framework version even
        # inside a Catalyst host. App extensions track the containing app's version.
        product = bundle == app or bundle.suffix == '.appex'
        if product:
            require(all(info.get(key) == main_info.get(key) for key in ['CFBundleVersion', 'CFBundleShortVersionString']), 'Embedded Mac app versions differ')
        executable = contents / 'MacOS' / info['CFBundleExecutable']
        archs = output(['lipo', '-archs', str(executable)], text=True).split()
        require(bool(archs) and set(archs).issubset({'arm64', 'x86_64'}), 'Unsupported executable architecture')
        if bundle == app:
            main_architectures = set(archs)
        require(main_architectures.issubset(archs), 'Embedded executable lacks a shipping architecture')
        profile_path = contents / 'embedded.provisionprofile'
        profile = plistlib.loads(output(['security', 'cms', '-D', '-i', str(profile_path)])) if profile_path.exists() else None
        if profile:
            require(profile['ExpirationDate'].replace(tzinfo=datetime.timezone.utc) > datetime.datetime.now(datetime.timezone.utc), 'Expired Mac profile')
            require(not profile.get('ProvisionedDevices'), 'Device-restricted Mac distribution profile')
        for arch in archs:
            load = output(['xcrun', 'vtool', '-arch', arch, '-show-build', str(executable)], text=True)
            match = re.search(r'^\s*platform (\w+)\s*$', load, re.M)
            desired = match[1] if match else None
            expected_platform = 'MACCATALYST' if platform == 'catalyst' else 'MACOS'
            allowed_platforms = {expected_platform} if product else {expected_platform, 'MACOS'}
            require(desired in allowed_platforms, 'Executable platform differs from packaging target')
            signing = subprocess.run(['codesign', '-dvvv', '--architecture', arch, str(bundle)], check=True, capture_output=True).stderr.decode()
            require(re.search(r'flags=0x[0-9a-f]+\([^)]*\bruntime\b', signing) and 'Timestamp=' in signing, 'Missing hardened runtime or secure timestamp')
            entitlement_bytes = output(['codesign', '-d', '--entitlements', ':-', '--architecture', arch, str(bundle)])
            signed = plistlib.loads(entitlement_bytes) if entitlement_bytes.strip() else {}
            require(not signed.get('get-task-allow') and not signed.get('com.apple.security.get-task-allow'), 'Debug entitlement in distribution bundle')
            team_match = re.search(r'^TeamIdentifier=(.+)$', signing, re.M)
            require(team_match and team_match[1] != 'not set', 'Missing signing team')
            team = team_match[1]
            require(re.fullmatch(r'[A-Za-z0-9]+', team), 'Invalid signing team')
            if main_team is None:
                main_team = team
            require(team == main_team, 'Embedded Mac signing teams differ')
            requirement = f'anchor apple generic and identifier "{identifier}" and certificate leaf[subject.OU] = "{team}" and certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
            output(['codesign', '--verify', '--strict', '--architecture', arch, '-R=' + requirement, str(bundle)])
            for key, value in (expected or {}).get(identifier, {}).items():
                require(signed.get(key) == value, 'Expected Mac capability differs from signature')
            if profile:
                require(team in profile.get('TeamIdentifier', []), 'Profile team differs from signature')
                application = signed.get('com.apple.application-identifier')
                if application is not None:
                    require(any(application == prefix.rstrip('.') + '.' + identifier for prefix in profile.get('ApplicationIdentifierPrefix', [])), 'Profile app prefix differs from signed app identity')
                allowed = profile.get('Entitlements', {})
                for key, value in signed.items():
                    if key.startswith('com.apple.security.') and key != 'com.apple.security.application-groups':
                        continue
                    require(key in allowed and permitted(value, allowed[key]), 'Signed capability not authorized by profile')
                with tempfile.TemporaryDirectory(prefix='mac-signer-') as temporary:
                    prefix = Path(temporary) / 'certificate'
                    output(['codesign', '-d', '--extract-certificates=' + str(prefix), '--architecture', arch, str(bundle)])
                    require(Path(str(prefix) + '0').read_bytes() in profile.get('DeveloperCertificates', []), 'Profile does not authorize signing certificate')
            else:
                require(not signed.get('com.apple.security.application-groups'), 'App Groups require a distribution profile')
                require(not any(key.startswith(('com.apple.developer.', 'com.apple.application-identifier')) and key != 'com.apple.developer.team-identifier' for key in signed), 'Capability-bearing bundle requires a distribution profile')
            evidence.append({'bundle_identifier': identifier, 'architecture': arch, 'platform': desired, 'team_identifier': team, 'hardened_runtime': True, 'secure_timestamp': True, 'profile_verified': profile is not None, 'entitlements': signed, 'profile_entitlements': profile.get('Entitlements', {}) if profile else None})
    return evidence
