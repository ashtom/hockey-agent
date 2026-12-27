"""Verify the public entry points from a prepared release without recording downloads."""
from html.parser import HTMLParser
import plistlib
from urllib.error import HTTPError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.destinations = set()

    def handle_starttag(self, tag, attrs):
        if tag == 'a' and (href := dict(attrs).get('href')):
            self.destinations.add(href)


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def verify_links(page, release, origin, manifest_bytes=None):
    links = Links()
    links.feed(page)
    counted = '/api/download?build=' + release['build_number']
    if release['ios']:
        manifest_url = origin + '/' + release['manifest']
        expected = {'action': ['download-manifest'], 'url': [manifest_url]}
        if not any(urlsplit(link).scheme == 'itms-services' and parse_qs(urlsplit(link).query) == expected
                   for link in links.destinations) or counted not in links.destinations:
            raise ValueError('Installer page lacks the current iOS install or direct IPA link')
        item, = plistlib.loads(manifest_bytes)['items']
        asset, = item['assets']
        if (asset != {'kind': 'software-package', 'url': origin + counted}
                or item['metadata']['bundle-identifier'] != release['bundle_identifier']
                or item['metadata']['bundle-version'] != release['build_number']):
            raise ValueError('iOS manifest differs from the release identity')
    if release.get('macos') and counted + '&platform=mac' not in links.destinations:
        raise ValueError('Installer page lacks the current Mac download link')


def verify_live(output, origin, release):
    client = build_opener(Direct())

    def read(path, content_types, limit):
        with client.open(Request(origin + path, headers={'Cache-Control': 'no-cache'}), timeout=60) as response:
            if response.status != 200 or response.headers.get_content_type() not in content_types:
                raise ValueError('Unexpected public content type at ' + path)
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError('Unexpected public response length at ' + path)
            return data

    manifest = None
    if release['ios']:
        name = release['manifest']
        expected = (output / 'public' / name).read_bytes()
        manifest = read('/' + name, {'text/xml', 'application/xml'}, len(expected))
        if manifest != expected:
            raise ValueError('Public manifest differs from prepared manifest')
    verify_links(read('/', {'text/html'}, 4 * 1024 * 1024).decode(), release, origin, manifest)
    base = '/api/download?build=' + release['build_number']
    destinations = []
    if release['ios']:
        destinations.append((base, release['ipa']))
    if release.get('macos'):
        destinations.append((base + '&platform=mac', release['macos']['zip']))
    for path, immutable in destinations:
        try:
            with client.open(Request(origin + path, method='HEAD'), timeout=60):
                raise ValueError('Expected download redirect at ' + path)
        except HTTPError as error:
            with error:
                if error.code not in (302, 307) or urljoin(origin + path, error.headers.get('Location', '')) != origin + '/' + immutable:
                    raise ValueError('Incorrect download redirect at ' + path) from error
