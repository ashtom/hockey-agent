import plistlib
from unittest import TestCase
from urllib.parse import quote
from verify_installer import verify_links


class InstallerTests(TestCase):
    def setUp(self):
        self.release = {'ios': True, 'build_number': '12', 'bundle_identifier': 'org.example.notes',
                        'manifest': 'manifest-test.plist', 'macos': {'zip': 'app-mac-test.zip'}}
        self.origin = 'https://test.example'
        self.base = '/api/download?build=12'
        self.manifest = {'items': [{'metadata': {'bundle-identifier': 'org.example.notes', 'bundle-version': '12'},
                                    'assets': [{'kind': 'software-package', 'url': self.origin + self.base}]}]}
        install = 'itms-services://?action=download-manifest&url=' + quote(self.origin + '/manifest-test.plist', safe='')
        self.page = ''.join(f'<a href="{href}">Get app</a>' for href in [self.base, self.base + '&amp;platform=mac', install])

    def test_platform_links_and_identity(self):
        verify_links(self.page, self.release, self.origin, plistlib.dumps(self.manifest))
        self.manifest['items'][0]['metadata']['bundle-identifier'] = 'org.example.other'
        with self.assertRaisesRegex(ValueError, 'identity'):
            verify_links(self.page, self.release, self.origin, plistlib.dumps(self.manifest))

    def test_old_build_and_wrong_origin_manifest_are_rejected(self):
        for page in [self.page.replace('build=12', 'build=11'), self.page.replace('test.example', 'elsewhere.example')]:
            with self.assertRaises(ValueError):
                verify_links(page, self.release, self.origin, plistlib.dumps(self.manifest))
