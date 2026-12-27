import unittest
from publish import verify_update_continuity


class ContinuityTests(unittest.TestCase):
    def test_updater_key_and_bundle_identity_stay_compatible(self):
        previous = {'build_number': '12', 'bundle_identifier': 'example.phone', 'macos': {'bundle_identifier': 'example.mac', 'sparkle': {'public_ed_key': 'fixture-key'}}}
        result = {'build_number': '13', 'targets': [{'platform': 'ios', 'bundle_identifier': 'example.phone'}, {'platform': 'macos', 'bundle_identifier': 'example.mac', 'sparkle': {'public_ed_key': 'fixture-key'}}]}
        verify_update_continuity(previous, result)
        result['targets'][1]['sparkle']['public_ed_key'] = 'another-key'
        with self.assertRaises(ValueError):
            verify_update_continuity(previous, result)
        result['targets'][1].pop('sparkle')
        with self.assertRaises(ValueError):
            verify_update_continuity(previous, result)
        with self.assertRaises(ValueError):
            verify_update_continuity(previous, {**result, 'build_number': '11'})


if __name__ == '__main__':
    unittest.main()
