import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import release


class ReleaseTests(unittest.TestCase):
    def config(self):
        return {'project': 'App.xcodeproj', 'targets': [{'id': 'ios', 'scheme': 'App', 'platform': 'ios'}], 'publication': {'origin': 'https://downloads.example', 'project': 'fixture-site', 'scope': 'fixture-scope'}}

    def test_dry_plan_never_reserves_or_builds(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(release, 'reserve') as reserve:
            output = Path(temporary) / 'release'
            result = release.release(self.config(), Path(temporary), 'a' * 40, output, dry_run=True)
            self.assertEqual(result['status'], 'planned')
            reserve.assert_not_called()
            self.assertFalse(output.exists())

    def test_prepare_then_resume_reuses_reserved_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / 'release'
            def package(config, root, directory, build, source, **kwargs):
                directory.mkdir()
                (directory / 'result.json').write_text(json.dumps({'build_number': build, 'source_commit': source}))
            def publish(command, **kwargs):
                return subprocess.CompletedProcess(command, 0, stdout=json.dumps({'status': 'prepared'}).encode())
            with patch.object(release, 'reserve', return_value=12), patch.object(release.package, 'package', side_effect=package) as packaging, patch.object(release.subprocess, 'run', side_effect=publish):
                release.release(self.config(), root, 'a' * 40, output, prepare_only=True)
                release.release(self.config(), root, 'a' * 40, output, prepare_only=True, resume=True)
                self.assertEqual(packaging.call_count, 1)
                with self.assertRaises(ValueError):
                    release.release(self.config(), root, 'b' * 40, output, prepare_only=True, resume=True)

    def test_publication_assets_and_history_are_forwarded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = self.config()
            config['publication'].update(history='history.json', maskable_icon='maskable.png', pinned_tab_icon='pinned.svg', source_tree='source')
            def package(config, root, directory, build, source, **kwargs):
                directory.mkdir()
                (directory / 'result.json').write_text(json.dumps({'build_number': build, 'source_commit': source}))
            with patch.object(release, 'reserve', return_value=12), patch.object(release.package, 'package', side_effect=package), patch.object(release.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stdout=b'{"status":"prepared"}')) as publisher:
                release.release(config, root, 'a' * 40, root / 'release', prepare_only=True)
                arguments = publisher.call_args.args[0]
                for key in ['--history', '--maskable-icon', '--pinned-tab-icon', '--source-tree']:
                    self.assertIn(key, arguments)

    def test_prepare_only_resume_is_offline_with_existing_reserved_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / 'release'
            directory.mkdir()
            config = self.config()
            stored = {**config, 'install_origin': config['publication']['origin']}
            (directory / 'release-request.json').write_text(json.dumps({'source_commit': 'a' * 40, 'configuration': stored, 'config_root': str(root)}))
            (directory / 'reservation.json').write_text(json.dumps({'origin': config['publication']['origin'], 'source_commit': 'a' * 40, 'build_number': 12, 'idempotency_key': 'fixture-reservation'}))
            packages = directory / 'packages'
            packages.mkdir()
            (packages / 'result.json').write_text(json.dumps({'build_number': '12', 'source_commit': 'a' * 40}))
            with patch.dict(release.os.environ, {}, clear=True), patch.object(release.package, 'package') as packaging, patch.object(release.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stdout=b'{"status":"prepared"}')) as publisher:
                result = release.release(config, root, 'a' * 40, directory, resume=True, prepare_only=True)
                packaging.assert_not_called()
                self.assertNotIn('--deploy', publisher.call_args.args[0])
                self.assertEqual(result['status'], 'prepared')


if __name__ == '__main__':
    unittest.main()
