import json
from pathlib import Path
import tempfile
import unittest
from capability_gate import verify_cloudkit


class CapabilityTests(unittest.TestCase):
    def test_cloudkit_requires_production_profile_and_validates_optional_schema_receipt(self):
        entitlements = {'com.apple.developer.icloud-services': ['CloudKit'], 'com.apple.developer.icloud-container-identifiers': ['iCloud.example.fixture'], 'com.apple.developer.icloud-container-environment': 'Production'}
        with self.assertRaises(ValueError):
            verify_cloudkit(entitlements, None, 'a' * 40)
        with tempfile.TemporaryDirectory() as temporary:
            receipt = Path(temporary) / 'schema.json'
            receipt.write_text(json.dumps({'schema_version': 1, 'source_commit': 'a' * 40, 'environment': 'Production', 'containers': ['iCloud.example.fixture'], 'confirmed_by_developer': True}))
            verify_cloudkit(entitlements, receipt, 'a' * 40, entitlements)
            with self.assertRaises(ValueError):
                verify_cloudkit(entitlements, receipt, 'b' * 40, entitlements)
        verify_cloudkit(entitlements, None, 'a' * 40, entitlements)
        with self.assertRaises(ValueError):
            verify_cloudkit(entitlements, None, 'a' * 40, {**entitlements, 'com.apple.developer.icloud-container-environment': 'Development'})
        verify_cloudkit({}, None, None)


if __name__ == '__main__':
    unittest.main()
