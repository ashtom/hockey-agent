"""Offline integrity checks for notice snapshots, independent of dependency versions."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

KIT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def notice_generator():
    spec = importlib.util.spec_from_file_location('notice_generator', KIT / 'third-party/site/regenerate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_package(root, name='fixture', version='1.0'):
    package = root / 'site/node_modules/fixture'
    package.mkdir(parents=True)
    (package / 'package.json').write_text(json.dumps({'name': name, 'version': version, 'license': 'MIT'}))
    (package / 'LICENSE').write_text('Synthetic notice fixture\n')
    return package


def snapshot_bytes(output):
    return {path.relative_to(output).as_posix(): path.read_bytes() for path in output.rglob('*') if path.is_file()}


class ThirdPartyNoticeTests(unittest.TestCase):
    def test_snapshot_and_mac_notice_files_match_recorded_digests(self):
        site = KIT / 'third-party/site'
        inventory = json.loads((site / 'inventory.json').read_text())
        self.assertTrue(inventory['snapshot_at'])
        packages = inventory['packages']
        self.assertEqual(len({entry['installed_path'] for entry in packages}), len(packages))
        declared = set()
        for entry in packages:
            with self.subTest(package=entry['name']):
                self.assertTrue(entry['version'])
                for notice in entry['notices']:
                    relative = Path(notice['path'])
                    self.assertFalse(relative.is_absolute())
                    self.assertNotIn('..', relative.parts)
                    self.assertEqual(digest(site / relative), notice['sha256'])
                    declared.add(relative.as_posix())
                if not entry['notices']:
                    self.assertTrue(entry.get('limitation'))
        self.assertEqual(declared, {path.relative_to(site).as_posix() for path in (site / 'licenses').rglob('*') if path.is_file()})
        mac = KIT / 'third-party/mac'
        provenance = json.loads((mac / 'provenance.json').read_text())
        for notice in provenance['files']:
            with self.subTest(mac_notice=notice['file']):
                relative = Path(notice['file'])
                self.assertFalse(relative.is_absolute())
                self.assertNotIn('..', relative.parts)
                self.assertEqual(digest(mac / relative), notice['sha256'])
                self.assertEqual(len(relative.parts), 2)
        mac_files = {entry['file'] for entry in provenance['files']}
        self.assertEqual(mac_files, {path.relative_to(mac).as_posix() for path in mac.rglob('*.txt')})

        for notice in provenance['sparkle']['included_notices']:
            with self.subTest(included_notice=notice['component']):
                self.assertIn(notice['file'], mac_files)
                lines = (mac / notice['file']).read_bytes().splitlines(keepends=True)
                start, end = notice['lines']['start'], notice['lines']['end']
                self.assertGreaterEqual(start, 1)
                self.assertLessEqual(start, end)
                self.assertLessEqual(end, len(lines))
                self.assertEqual(hashlib.sha256(b''.join(lines[start - 1:end])).hexdigest(),
                                 notice['sha256'])

    def test_regeneration_observes_changed_versions_and_missing_notices(self):
        generator = notice_generator()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'site/node_modules/@fixture/sample'
            package.mkdir(parents=True)
            metadata = package / 'package.json'
            metadata.write_text(json.dumps({'name': '@fixture/sample', 'version': '1.0', 'license': 'MIT'}))
            snapshot = generator.regenerate(root / 'site', root / 'notices')
            self.assertTrue(snapshot['packages'][0]['limitation'])
            metadata.write_text(json.dumps({'name': '@fixture/sample', 'version': '2.0', 'license': 'MIT'}))
            (package / 'LICENSE').write_text('Synthetic notice fixture\n')
            snapshot = generator.regenerate(root / 'site', root / 'notices')
            self.assertEqual(snapshot['packages'][0]['version'], '2.0')
            notice = snapshot['packages'][0]['notices'][0]
            self.assertEqual((root / 'notices' / notice['path']).read_text(), 'Synthetic notice fixture\n')
            self.assertEqual(Path(notice['path']).parts[1], 'fixture--sample-2.0')

    def test_untrusted_package_metadata_cannot_escape_destination(self):
        generator = notice_generator()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture_package(root, '../../outside', '/../../escape')
            snapshot = generator.regenerate(root / 'site', root / 'notices')
            path = Path(snapshot['packages'][0]['notices'][0]['path'])
            self.assertEqual(path.parts[0], 'licenses')
            self.assertTrue(path.parts[1].startswith('package-'))
            self.assertNotIn('..', path.parts)
            self.assertFalse((root / 'outside').exists())
            self.assertFalse((root / 'escape').exists())

    def test_nested_duplicate_packages_use_distinct_readable_directories(self):
        generator = notice_generator()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = fixture_package(root)
            nested = package / 'node_modules/fixture'
            nested.mkdir(parents=True)
            (nested / 'package.json').write_text((package / 'package.json').read_text())
            (nested / 'LICENSE').write_text('Nested synthetic notice')
            snapshot = generator.regenerate(root / 'site', root / 'notices')
            folders = [Path(entry['notices'][0]['path']).parts[1] for entry in snapshot['packages']]
            self.assertEqual(len(set(folders)), 2)
            self.assertEqual(folders[0], 'fixture-1.0')
            self.assertTrue(folders[1].startswith('fixture-1.0-'))

    def test_unrecorded_user_files_are_preserved(self):
        generator = notice_generator()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture_package(root)
            output = root / 'notices'
            (output / 'licenses').mkdir(parents=True)
            (output / 'licenses/user.txt').write_text('Keep me')
            before = snapshot_bytes(output)
            with self.assertRaises(ValueError):
                generator.regenerate(root / 'site', output)
            self.assertEqual(snapshot_bytes(output), before)
            (output / 'licenses/user.txt').unlink()
            (output / 'licenses').rmdir()
            generator.regenerate(root / 'site', output)
            (output / 'licenses/user.txt').write_text('Keep me too')
            before = snapshot_bytes(output)
            with self.assertRaises(ValueError):
                generator.regenerate(root / 'site', output)
            self.assertEqual(snapshot_bytes(output), before)

    def test_copy_and_commit_failure_preserve_previous_snapshot(self):
        generator = notice_generator()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = fixture_package(root)
            output = root / 'notices'
            generator.regenerate(root / 'site', output)
            before = snapshot_bytes(output)
            (package / 'LICENSE').write_text('Updated synthetic notice')
            original_write = Path.write_bytes
            def fail_copy(path, data):
                if 'site-notices-' in str(path) and path.name == 'LICENSE':
                    raise OSError('Injected copy failure')
                return original_write(path, data)
            with patch.object(Path, 'write_bytes', fail_copy):
                with self.assertRaises(OSError):
                    generator.regenerate(root / 'site', output)
            self.assertEqual(snapshot_bytes(output), before)
            original_replace = generator.os.replace
            calls = 0
            def fail_commit(source, destination):
                nonlocal calls
                calls += 1
                if calls == 4:
                    raise OSError('Injected commit failure')
                return original_replace(source, destination)
            with patch.object(generator.os, 'replace', fail_commit):
                with self.assertRaises(OSError):
                    generator.regenerate(root / 'site', output)
            self.assertEqual(snapshot_bytes(output), before)


if __name__ == '__main__':
    unittest.main()
