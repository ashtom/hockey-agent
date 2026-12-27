import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sparkle_package as signing


class SparkleTests(unittest.TestCase):
    def test_historical_app_needs_no_signer(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(signing.sign_package(Path(temporary), {}, Path('unused'), {}, {}, Path(temporary)), {})

    def test_updater_requires_signing_and_matching_feed(self):
        public = base64.b64encode(bytes(32)).decode()
        signature = base64.b64encode(bytes(64)).decode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'Sparkle.framework').mkdir()
            tool = root / 'sign_update'
            tool.write_text('fixture')
            tool.chmod(0o700)
            archive = root / 'App.zip'
            archive.write_bytes(b'final stapled zip fixture')
            info = {'SUPublicEDKey': public, 'SUFeedURL': 'https://downloads.example/appcast.xml'}
            config = {'install_origin': 'https://downloads.example'}
            with self.assertRaises(ValueError):
                signing.sign_package(root, info, archive, config, {}, root)
            target = {'sparkle': {'sign_update': 'sign_update'}}
            with patch.object(signing.subprocess, 'check_output', return_value=signature), patch.object(signing, 'verify_signature') as verify:
                result = signing.sign_package(root, info, archive, config, target, root)
                verify.assert_called_once()
                self.assertEqual(result['sparkle']['public_ed_key'], public)
            with self.assertRaises(ValueError):
                signing.sign_package(root, info, archive, {'install_origin': 'http://downloads.example'}, target, root)
            with self.assertRaises(ValueError):
                signing.sign_package(root, {**info, 'SUFeedURL': 'https://another.example/appcast.xml'}, archive, config, target, root)


if __name__ == '__main__':
    unittest.main()
