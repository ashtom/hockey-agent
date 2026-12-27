from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import mac_audit


class MacAuditTests(unittest.TestCase):
    def test_slice_platform_and_hardened_runtime_are_required(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary) / 'Fixture.app'
            (app / 'Contents').mkdir(parents=True)
            info = {'CFBundleIdentifier': 'example.fixture', 'CFBundleExecutable': 'Fixture'}
            (app / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))
            def output(command, **kwargs):
                if command[0] == 'lipo':
                    return 'arm64'
                if 'vtool' in command:
                    return 'platform MACOS\n'
                if '--entitlements' in command:
                    return plistlib.dumps({'com.apple.developer.team-identifier': 'TESTTEAM'})
                return b''
            completed = subprocess.CompletedProcess([], 0, stderr=b'flags=0x10000(runtime)\nTimestamp=fixture\nTeamIdentifier=TESTTEAM\n')
            with patch.object(mac_audit.subprocess, 'run', return_value=completed):
                evidence = mac_audit.audit(app, 'macos', output=output)
                self.assertEqual(evidence[0]['architecture'], 'arm64')
                with self.assertRaises(ValueError):
                    mac_audit.audit(app, 'catalyst', output=output)
            with patch.object(mac_audit.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stderr=b'TeamIdentifier=TESTTEAM\n')):
                with self.assertRaises(ValueError):
                    mac_audit.audit(app, 'macos', output=output)

    def test_native_sparkle_helper_keeps_its_own_version_inside_catalyst(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary)/'Notebook.app'
            helper = app/'Contents/PlugIns/HockeyUpdater.bundle/Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app'
            for bundle, identifier, version in [(app, 'example.notes', '17'), (helper, 'example.updater', '2')]:
                contents = bundle/'Contents'
                contents.mkdir(parents=True, exist_ok=True)
                (contents/'Info.plist').write_bytes(plistlib.dumps({
                    'CFBundleIdentifier': identifier, 'CFBundleVersion': version,
                    'CFBundleExecutable': 'Main', 'CFBundleShortVersionString': version
                }))
            def output(command, **kwargs):
                if command[0] == 'lipo':
                    return 'arm64'
                if 'vtool' in command:
                    return 'platform MACOS' if str(helper) in command[-1] else 'platform MACCATALYST'
                return b''
            valid = subprocess.CompletedProcess([], 0, stderr=b'flags=0x10000(runtime)\nTimestamp=fixture\nTeamIdentifier=FIXTURE\n')
            with patch.object(mac_audit.subprocess, 'run', return_value=valid):
                rows = mac_audit.audit(app, 'catalyst', output=output)
            self.assertEqual([(r['platform'], r['entitlements']) for r in rows], [('MACCATALYST', {}), ('MACOS', {})])

    def test_capability_values_use_profile_allowlists(self):
        self.assertTrue(mac_audit.permitted(['TEAM.group.one'], ['TEAM.group.*']))
        self.assertFalse(mac_audit.permitted(['OTHER.group.one'], ['TEAM.group.*']))


if __name__ == '__main__':
    unittest.main()
