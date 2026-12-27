import datetime
import importlib.util
import json
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).parent))

spec = importlib.util.spec_from_file_location('packager', Path(__file__).with_name('package.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PackagingTests(unittest.TestCase):
    def test_plans_separate_projects_and_platforms(self):
        config = {'project': 'Phone.xcodeproj', 'targets': [
            {'id': 'phone', 'platform': 'ios', 'scheme': 'Phone'},
            {'id': 'desktop', 'platform': 'macos', 'scheme': 'Desktop', 'project': 'Mac.xcodeproj', 'notary_profile': 'developer-profile'},
            {'id': 'catalyst', 'platform': 'catalyst', 'scheme': 'Phone', 'notary_profile': 'developer-profile'}]}
        result = module.plan(config, Path('/source'), Path('/artifacts'), '12', 'a' * 40)
        self.assertIn('/source/Mac.xcodeproj', result['targets'][1]['archive_command'])
        self.assertIn('generic/platform=macOS,variant=Mac Catalyst', result['targets'][2]['archive_command'])
        self.assertEqual(result['status'], 'planned')

    def test_rejects_duplicate_ids_and_unreserved_builds(self):
        target = {'id': 'phone', 'platform': 'ios', 'scheme': 'Phone'}
        for build, targets in [('0', [target]), ('1', [target, target])]:
            with self.assertRaises(ValueError):
                module.plan({'project': 'App.xcodeproj', 'targets': targets}, Path('/source'), Path('/output'), build, 'a' * 40)

    def test_ad_hoc_profile_checks(self):
        now = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        info = {'CFBundleIdentifier': 'example.fixture'}
        entitlements = {'application-identifier': 'TESTTEAM.example.fixture', 'com.apple.developer.team-identifier': 'TESTTEAM', 'get-task-allow': False}
        profile = {'ExpirationDate': now + datetime.timedelta(days=1), 'ProvisionedDevices': ['fixture-device'], 'TeamIdentifier': ['TESTTEAM'], 'ApplicationIdentifierPrefix': ['TESTTEAM'], 'Entitlements': {'get-task-allow': False, 'application-identifier': 'TESTTEAM.example.fixture'}}
        module.validate_profile(profile, info, entitlements, now)
        for field, value in [('ExpirationDate', now), ('ProvisionedDevices', []), ('TeamIdentifier', ['OTHERTEAM']), ('Entitlements', {'get-task-allow': True})]:
            with self.assertRaises(ValueError):
                module.validate_profile({**profile, field: value}, info, entitlements, now)
        with self.assertRaises(ValueError):
            module.validate_profile(profile, {'CFBundleIdentifier': 'another.fixture'}, entitlements, now)

    def test_legacy_application_prefix_can_differ_from_signing_team(self):
        now = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        info = {'CFBundleIdentifier': 'example.fixture'}
        entitlements = {'application-identifier': 'LEGACYPREFIX.example.fixture', 'com.apple.developer.team-identifier': 'TESTTEAM', 'get-task-allow': False}
        profile = {'ExpirationDate': now + datetime.timedelta(days=1), 'ProvisionedDevices': ['fixture-device'], 'TeamIdentifier': ['TESTTEAM'], 'ApplicationIdentifierPrefix': ['LEGACYPREFIX'], 'Entitlements': {'get-task-allow': False, 'application-identifier': 'LEGACYPREFIX.*'}}
        module.validate_profile(profile, info, entitlements, now)
        with self.assertRaises(ValueError):
            module.validate_profile({**profile, 'ApplicationIdentifierPrefix': ['OTHERPREFIX']}, info, entitlements, now)

    def test_mac_reextraction_verification_checks_signature_ticket_and_architectures(self):
        info = {'CFBundleIdentifier': 'example.fixture', 'CFBundleVersion': '12', 'CFBundleShortVersionString': '1.0', 'CFBundleExecutable': 'Fixture'}
        calls = []
        with patch.object(module, 'app_info', return_value=info), patch.object(module.subprocess, 'check_output', return_value='arm64 x86_64'):
            self.assertEqual(module.verify_mac(Path('/fixture/App.app'), Path('/logs'), info, lambda command, log: calls.append(command)), ['arm64', 'x86_64'])
        self.assertEqual([command[0] for command in calls], ['codesign', 'xcrun', 'spctl'])
        with patch.object(module, 'app_info', return_value=info), patch.object(module.subprocess, 'check_output', return_value='i386'):
            with self.assertRaises(ValueError):
                module.verify_mac(Path('/fixture/App.app'), Path('/logs'), info, lambda command, log: None)

    def test_source_stamp_plan_and_migration_keys(self):
        target = {'id': 'ios', 'platform': 'ios', 'scheme': 'App'}
        config = {'project': 'App.xcodeproj', 'source_commit_key': 'BetaSourceCommit', 'targets': [target]}
        planned = module.plan(config, Path('/source'), Path('/artifacts'), '12', 'a' * 40)
        self.assertIn('BETA_SOURCE_COMMIT=' + 'a' * 40, planned['targets'][0]['archive_command'])
        self.assertTrue(module.verify_source({'BetaSourceCommit': 'a' * 40}, config, target, 'a' * 40))
        for info in [{}, {'BetaSourceCommit': 'b' * 40}]:
            with self.assertRaises(ValueError):
                module.verify_source(info, config, target, 'a' * 40)
        config['legacy_source_commit_keys'] = ['LegacySourceCommit']
        self.assertTrue(module.verify_source({'LegacySourceCommit': 'a' * 40}, config, target, 'a' * 40))
        with self.assertRaises(ValueError):
            module.verify_source({'LegacySourceCommit': 'a' * 40, 'BetaSourceCommit': 'b' * 40}, config, target, 'a' * 40)

    def test_unsigned_fixture_packages_identity_and_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'options.plist').write_bytes(plistlib.dumps({'method': 'release-testing', 'signingStyle': 'automatic'}))
            info = {'CFBundleIdentifier': 'example.fixture', 'CFBundleVersion': '12', 'CFBundleShortVersionString': '1.0'}
            def execute(command, log):
                command = [str(x) for x in command]
                log.write_text('fixture only')
                if 'archive' == command[-1]:
                    archive = Path(command[command.index('-archivePath') + 1])
                    app = archive / 'Products/Applications/Fixture.app'
                    app.mkdir(parents=True)
                    (app / 'Info.plist').write_bytes(plistlib.dumps(info))
                elif '-exportArchive' in command:
                    dest = Path(command[command.index('-exportPath') + 1])
                    dest.mkdir()
                    with zipfile.ZipFile(dest / 'Fixture.ipa', 'w') as archive:
                        archive.writestr('Payload/Fixture.app/Info.plist', plistlib.dumps(info))
            config = {'project': 'Fixture.xcodeproj', 'targets': [{'id': 'phone', 'platform': 'ios', 'scheme': 'Fixture', 'export_options': 'options.plist'}]}
            with patch.object(module.subprocess, 'check_output', side_effect=['a' * 40, '']), patch.object(module, 'verify_ios'):
                result = module.package(config, root, root / 'output', '12', 'a' * 40, execute)
            self.assertEqual(result['status'], 'packaged')
            self.assertEqual(result['targets'][0]['bundle_identifier'], 'example.fixture')
            self.assertEqual(len(result['targets'][0]['sha256']), 64)
            self.assertEqual(json.loads((root / 'output/result.json').read_text()), result)


if __name__ == '__main__':
    unittest.main()
