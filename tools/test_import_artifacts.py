import hashlib
from pathlib import Path
import plistlib
import tempfile
import unittest
import zipfile
from unittest.mock import patch
import import_artifacts as importer


class ImportTests(unittest.TestCase):
    def test_existing_ios_native_mac_catalyst_and_pair(self):
        for platforms in [('ios',), ('macos',), ('catalyst',), ('ios', 'macos')]:
            with self.subTest(platforms=platforms), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                config = {'targets': []}
                metadata = {'source_commit': 'a' * 40, 'build_number': '12', 'trusted_by_developer': True, 'targets': []}
                for platform in platforms:
                    artifact = root / (platform + '.zip')
                    with zipfile.ZipFile(artifact, 'w') as archive:
                        path = 'Payload/Fixture.app/Info.plist' if platform == 'ios' else 'Fixture.app/Contents/Info.plist'
                        archive.writestr(path, platform)
                    config['targets'].append({'id': platform, 'platform': platform})
                    metadata['targets'].append({'id': platform, 'artifact': artifact.name, 'sha256': hashlib.sha256(artifact.read_bytes()).hexdigest(), 'bundle_identifier': 'example.' + platform, 'version': '1.0', 'symbols_status': 'unavailable'})
                def extract(command, log):
                    identity = Path(command[3]).stem
                    destination = Path(command[4])
                    app = destination / ('Payload/Fixture.app' if identity == 'ios' else 'Fixture.app/Contents')
                    app.mkdir(parents=True)
                    (app / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'example.' + identity, 'CFBundleVersion': '12', 'CFBundleShortVersionString': '1.0', 'MinimumOSVersion': '16.0'}))
                with patch.object(importer, 'verify_ios'), patch.object(importer, 'verify_mac', return_value=['arm64']), patch.object(importer, 'audit', return_value=[]), patch.object(importer, 'sign_package', return_value={}):
                    result = importer.import_artifacts(config, metadata, root, root / 'verified', extract)
                    self.assertEqual(len(result['targets']), len(platforms))
                    self.assertTrue(all(target['source_provenance'] == 'developer_asserted' for target in result['targets']))
                metadata['targets'][0]['sha256'] = '0' * 64
                with self.assertRaises(ValueError):
                    importer.import_artifacts(config, metadata, root, root / 'corrupt', extract)

    def test_source_trust_is_explicit(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                importer.import_artifacts({'targets': []}, {'source_commit': 'a' * 40, 'build_number': '12'}, Path(temporary), Path(temporary) / 'verified')


if __name__ == '__main__':
    unittest.main()
