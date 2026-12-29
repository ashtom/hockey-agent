import hashlib
from html.parser import HTMLParser
import importlib.util
import json
import pathlib
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('publish',pathlib.Path(__file__).parents[1]/'publish.py')
publish=importlib.util.module_from_spec(spec);spec.loader.exec_module(publish)

class PageElements(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags = []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def stylesheet(self):
        return next(attrs['href'] for tag, attrs in self.tags
                    if tag == 'link' and attrs.get('rel') == 'stylesheet')

    def main_action(self):
        return next(attrs for tag, attrs in self.tags
                    if tag == 'a' and 'button-primary' in attrs.get('class', '').split())


class PublishTests(unittest.TestCase):
    def test_platform_combinations_preserve_receipts_and_no_private_files(self):
        for platforms in [('ios',),('macos',),('ios','catalyst')]:
            with self.subTest(platforms=platforms),tempfile.TemporaryDirectory() as d:
                root=pathlib.Path(d);targets=[]
                for platform in platforms:
                    artifact=root/(platform+'.bin');artifact.write_bytes(platform.encode())
                    targets.append(dict(id=platform,platform=platform,bundle_identifier='com.example.'+platform,
                        display_name='Sample <Beta>',architectures=['arm64'],version='1.0',minimum_os_version='17.0',build_number='81',artifact=str(artifact),sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),size_bytes=artifact.stat().st_size))
                metadata=publish.prepare(dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='81',targets=targets),'https://beta.example',root/'site',['<safe>'])
                self.assertEqual(metadata['ios'],'ios' in platforms)
                self.assertEqual(metadata['bundle_identifier'],targets[0]['bundle_identifier'])
                self.assertTrue((root/'site/api/diagnostics.js').is_file())
                self.assertFalse((root/'site/upload-symbols.js').exists())
                self.assertFalse((root/'site/node_modules').exists())
                self.assertFalse((root/'site/package-lock.json').exists())
                self.assertFalse((root/'site/npm-shrinkwrap.json').exists())
                config = json.loads((root / 'site/vercel.json').read_text())
                self.assertEqual(config['installCommand'],'npm install --ignore-scripts --package-lock=false')
                page=(root/'site/lib/installer.html').read_text()
                self.assertIn('&lt;safe&gt;',page)
                self.assertIn('Sample &lt;Beta&gt;',page)
                self.assertIn('id="release-data"',page)
                self.assertIn('data-current-download-count',page)
                self.assertIn('src="/installer.js"',page)
                elements = PageElements(page)
                stylesheet = elements.stylesheet()
                bootstrap_page = (publish.KIT / 'site/lib/installer.html').read_text()
                self.assertEqual(stylesheet, PageElements(bootstrap_page).stylesheet())
                self.assertEqual(stylesheet, '/installer.css')
                self.assertEqual((root / 'site/public/installer.css').read_bytes(),
                                 (publish.KIT / 'site/public/installer.css').read_bytes())
                primary = elements.main_action()
                if 'ios' in platforms:
                    self.assertTrue(primary['href'].startswith('itms-services://'))
                else:
                    self.assertEqual(primary['href'], '/api/download?build=81&platform=mac')
                self.assertIn('Version 1.0',page)
                self.assertIn('Build 81',page)
                self.assertEqual('move the app to' in page, any(p in ('macos','catalyst') for p in platforms))
                if 'ios' in platforms:self.assertTrue((root/'site/public'/metadata['manifest']).is_file())
    def test_recovered_metadata_renders_original_notes_and_date(self):
        result={'targets':[dict(platform='ios',bundle_identifier='com.example.app',version='2.0',display_name='App',size_bytes=123)]}
        record=dict(build_number='81',version='2.0',published_at='2026-01-01T10:00:00+00:00',manifest='manifest.plist',notes=['Original <notes>'])
        page=publish.render_page(result,record,'https://beta.example')
        self.assertIn('Original &lt;notes&gt;',page)
        self.assertIn('2026-01-01T10:00:00+00:00',page)
        self.assertIn('install', PageElements(page).main_action()['class'].split())
        self.assertIn('123 bytes',page)

    def test_changed_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);a=root/'app.ipa';a.write_bytes(b'changed')
            result=dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='1',targets=[dict(id='ios',platform='ios',bundle_identifier='com.example.app',version='1.0',minimum_os_version='17.0',artifact=str(a),sha256='0'*64,size_bytes=7,build_number='1')])
            with self.assertRaisesRegex(ValueError,'Artifact differs'):publish.prepare(result,'https://beta.example',root/'site',[])


class SparkleTests(unittest.TestCase):
    def metadata(self):
        import base64
        return dict(notes=['Fix <layout>'],macos=dict(version='2.1',build_number='81',minimum_os_version='14',
            architectures=['arm64'],zip='app-mac-0123456789abcdef.zip',size_bytes=123,
            feed_url='https://beta.example/appcast.xml',sparkle=dict(public_ed_key=base64.b64encode(b'k'*32).decode(),ed_signature=base64.b64encode(b's'*64).decode())))
    def test_feed_matches_verified_immutable_identity(self):
        import xml.etree.ElementTree as ET
        metadata=self.metadata();feed=publish.appcast(metadata,'https://beta.example')
        item=ET.fromstring(feed).find('channel/item');enclosure=item.find('enclosure');ns='{http://www.andymatuschak.org/xml-namespaces/sparkle}'
        self.assertEqual(enclosure.get('url'),'https://beta.example/'+metadata['macos']['zip'])
        self.assertEqual(enclosure.get('length'),'123')
        self.assertEqual(enclosure.get(ns+'version'),'81')
        self.assertEqual(enclosure.get(ns+'shortVersionString'),'2.1')
        self.assertEqual(item.find(ns+'minimumSystemVersion').text,'14.0.0')
        self.assertEqual(enclosure.get(ns+'edSignature'),metadata['macos']['sparkle']['ed_signature'])
    def test_malformed_signature_and_wrong_signed_origin_fail(self):
        for field in ['ed_signature','public_ed_key']:
            metadata=self.metadata();metadata['macos']['sparkle'][field]='bad'
            with self.assertRaises(ValueError):publish.appcast(metadata,'https://beta.example')
        metadata=self.metadata();metadata['macos']['feed_url']='https://other.example/appcast.xml'
        with self.assertRaises(ValueError):publish.appcast(metadata,'https://beta.example')
    def test_ios_only_and_unsigned_mac_do_not_create_feed(self):
        self.assertIsNone(publish.appcast({'notes':[]},'https://beta.example'))
        metadata=self.metadata();del metadata['macos']['sparkle']
        self.assertIsNone(publish.appcast(metadata,'https://beta.example'))

    def test_preparation_independently_verifies_signed_zip(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);artifact=root/'app.zip';artifact.write_bytes(b'zip')
            target=dict(id='mac',platform='macos',artifact=str(artifact),sha256=hashlib.sha256(b'zip').hexdigest(),size_bytes=3,
                bundle_identifier='com.example.mac',architectures=['arm64'],version='2.1',minimum_os_version='14',build_number='81',
                sparkle=self.metadata()['macos']['sparkle'],feed_url='https://beta.example/appcast.xml')
            result=dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='81',targets=[target])
            with patch.object(publish,'verify_signature',side_effect=ValueError('Tampered signed ZIP')) as verifier:
                with self.assertRaisesRegex(ValueError,'Tampered'):publish.prepare(result,'https://beta.example',root/'site',[])
                verifier.assert_called_once_with(artifact,target['sparkle'])
            with patch.object(publish,'verify_signature'):
                metadata=publish.prepare(result,'https://beta.example',root/'valid',[])
            self.assertEqual((root/'valid/public/appcast.xml').read_bytes(),publish.appcast(metadata,'https://beta.example'))
            self.assertEqual((root/'valid/public'/metadata['macos']['zip']).read_bytes(),b'zip')


class CompatibilityTests(unittest.TestCase):
    def test_mac_first_can_add_ios_and_no_published_platform_disappears(self):
        previous={'build_number':'80','ios':False,'bundle_identifier':'com.example.mac','macos':{'bundle_identifier':'com.example.mac'}}
        dual={'build_number':'81','targets':[{'platform':'ios','bundle_identifier':'com.example.phone'},{'platform':'macos','bundle_identifier':'com.example.mac'}]}
        publish.verify_update_continuity(previous,dual)
        previous.update(ios=True,bundle_identifier='com.example.phone')
        publish.verify_update_continuity(previous,dual)
        for target in dual['targets']:
            with self.assertRaises(ValueError):publish.verify_update_continuity(previous,dict(build_number='82',targets=[target]))
    def test_metadata_limit_is_utf8_and_recovery_safe(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);(root/'public').mkdir();(root/'lib').mkdir()
            publish.write_metadata(root,{'notes':['Short']})
            with self.assertRaisesRegex(ValueError,'16 KiB'):
                publish.write_metadata(root,{'notes':['日本語'*6000]})
            self.assertEqual((root/'public/release.json').read_text(),'\x7b"notes":["Short"]\x7d\n')
    def test_intel_only_sparkle_is_not_mislabeled_as_supported_hardware(self):
        metadata=SparkleTests().metadata();metadata['macos']['architectures']=['x86_64']
        with self.assertRaisesRegex(ValueError,'Intel-only'):publish.appcast(metadata,'https://beta.example')

class SymbolProvenanceTests(unittest.TestCase):
    def test_symbols_and_maps_match_the_packaging_receipt_before_upload(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);symbols=root/'symbols.zip';symbols.write_bytes(b'zip')
            maps=root/'maps';maps.mkdir();name='12345678-1234-1234-1234-123456789ABC.json.gz';path=maps/name;path.write_bytes(b'map')
            target=dict(symbols=str(symbols),symbols_sha256=hashlib.sha256(b'zip').hexdigest(),symbol_maps=str(maps),
                symbol_maps_manifest=[dict(file=name,sha256=hashlib.sha256(b'map').hexdigest(),size_bytes=3)])
            result={'targets':[target]};publish.validate_symbol_inputs(result)
            path.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'provenance'):publish.validate_symbol_inputs(result)
            path.write_bytes(b'map');symbols.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'provenance'):publish.validate_symbol_inputs(result)


class UnlockedSiteTests(unittest.TestCase):
    def test_publisher_prepares_without_a_lock_and_excludes_local_locks(self):
        from unittest.mock import patch
        import shutil
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);kit=root/'kit';kit.mkdir()
            shutil.copytree(publish.KIT/'site',kit/'site',ignore=shutil.ignore_patterns('node_modules','package-lock.json','test','__pycache__'))
            artifact=root/'app.ipa';artifact.write_bytes(b'ipa')
            target=dict(id='ios',platform='ios',bundle_identifier='com.example.app',version='1.0',minimum_os_version='17.0',
                        build_number='1',artifact=str(artifact),sha256=hashlib.sha256(b'ipa').hexdigest(),size_bytes=3)
            result=dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='1',targets=[target])
            with patch.object(publish,'KIT',kit):
                publish.prepare(result,'https://beta.example',root/'first',[])
                (kit/'site/package-lock.json').write_text('local lock must not ship')
                publish.prepare(result,'https://beta.example',root/'second',[])
            self.assertFalse((root/'first/package-lock.json').exists())
            self.assertFalse((root/'second/package-lock.json').exists())


if __name__ == '__main__':
    unittest.main()
