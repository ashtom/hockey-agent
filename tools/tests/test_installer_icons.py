import importlib.util
import pathlib
import struct
import tempfile
import unittest
import zlib
import json
spec=importlib.util.spec_from_file_location('installer_icons',pathlib.Path(__file__).parents[1]/'installer_icons.py')
icons=importlib.util.module_from_spec(spec);spec.loader.exec_module(icons)

def png():
    def chunk(name,data):return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',16,16,8,6,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\x33\x66\x99\xff'*16)*16))+chunk(b'IEND',b'')

class IconTests(unittest.TestCase):
    def test_browser_assets_have_real_sizes_and_optional_maskable_pinned_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory);(root/'public').mkdir();source=root/'source.png';source.write_bytes(png())
            pinned=root/'pinned.svg';pinned.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M0 0h16v16H0z"/></svg>')
            links=icons.prepare_icons(source,root,maskable=source,pinned=pinned)
            ico=(root/'public/favicon.ico').read_bytes();self.assertEqual(ico[:6],b'\0\0\1\0\3\0')
            self.assertEqual({ico[6+i*16] for i in range(3)},{16,32,48})
            for name,size in [('apple-touch-icon.png',180),('app-192.png',192),('app-512.png',512),('mstile-150.png',150)]:
                data=(root/'public/icons'/name).read_bytes();self.assertEqual(struct.unpack('>II',data[16:24]),(size,size))
            manifest=json.loads((root/'public/site.webmanifest').read_text());self.assertEqual([x['purpose'] for x in manifest['icons']],['any','any','maskable'])
            self.assertIn('mask-icon',links);self.assertIn('apple-touch-icon',links)
    def test_absent_optional_artwork_is_not_advertised(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory);(root/'public').mkdir();source=root/'source.png';source.write_bytes(png())
            links=icons.prepare_icons(source,root)
            self.assertNotIn('mask-icon',links)
            self.assertNotIn('maskable',(root/'public/site.webmanifest').read_text())
