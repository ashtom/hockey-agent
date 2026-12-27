import hashlib
import importlib.util
import pathlib
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('publish',pathlib.Path(__file__).parents[1]/'publish.py')
publish=importlib.util.module_from_spec(spec);spec.loader.exec_module(publish)

class PublishTests(unittest.TestCase):
    def test_platform_combinations_preserve_receipts_and_no_private_files(self):
        for platforms in [('ios',),('macos',),('ios','catalyst')]:
            with self.subTest(platforms=platforms),tempfile.TemporaryDirectory() as d:
                root=pathlib.Path(d);targets=[]
                for platform in platforms:
                    artifact=root/(platform+'.bin');artifact.write_bytes(platform.encode())
                    targets.append(dict(id=platform,platform=platform,bundle_identifier='com.example.'+platform,
                        display_name='Sample <Beta>',version='1.0',minimum_os_version='17.0',build_number='81',artifact=str(artifact),sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),size_bytes=artifact.stat().st_size))
                metadata=publish.prepare(dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='81',targets=targets),'https://beta.example',root/'site',['<safe>'])
                self.assertEqual(metadata['ios'],'ios' in platforms)
                self.assertEqual(metadata['bundle_identifier'],targets[0]['bundle_identifier'])
                self.assertTrue((root/'site/api/diagnostics.js').is_file())
                self.assertFalse((root/'site/upload-symbols.js').exists())
                self.assertFalse((root/'site/node_modules').exists())
                page=(root/'site/lib/installer.html').read_text()
                self.assertIn('&lt;safe&gt;',page)
                self.assertIn('Sample &lt;Beta&gt;',page)
                self.assertIn('id="release-data"',page)
                self.assertIn('data-current-download-count',page)
                self.assertIn('src="/installer.js"',page)
                self.assertIn('Version 1.0',page)
                self.assertIn('Build 81',page)
                if 'ios' in platforms:self.assertTrue((root/'site/public'/metadata['manifest']).is_file())
    def test_recovered_metadata_renders_original_notes_and_date(self):
        result={'targets':[dict(platform='ios',bundle_identifier='com.example.app',version='2.0',display_name='App',size_bytes=123)]}
        record=dict(build_number='81',version='2.0',published_at='2026-01-01T10:00:00+00:00',manifest='manifest.plist',notes=['Original <notes>'])
        page=publish.render_page(result,record,'https://beta.example')
        self.assertIn('Original &lt;notes&gt;',page)
        self.assertIn('2026-01-01T10:00:00+00:00',page)
        self.assertIn('class="install"',page)
        self.assertIn('123 bytes',page)

    def test_changed_artifact_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);a=root/'app.ipa';a.write_bytes(b'changed')
            result=dict(schema_version=1,status='packaged',source_commit='a'*40,build_number='1',targets=[dict(id='ios',platform='ios',artifact=str(a),sha256='0'*64,size_bytes=7,build_number='1')])
            with self.assertRaises(ValueError):publish.prepare(result,'https://beta.example',root/'site',[])

if __name__=='__main__':unittest.main()
