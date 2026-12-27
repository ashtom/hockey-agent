import json
from pathlib import Path
import tempfile
import unittest
from notarization import notarize


class NotarizationTests(unittest.TestCase):
    def test_resume_accepted_submission_never_submits_twice(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / 'App.zip'
            archive.write_bytes(b'zip fixture')
            commands = []
            def execute(command, log):
                commands.append(command)
                log.write_text(json.dumps({'id': 'fixture-submission', 'status': 'Accepted'}))
            notarize(archive, root, 'fixture-profile', execute)
            notarize(archive, root, 'fixture-profile', execute)
            self.assertEqual(sum('submit' in command for command in commands), 1)
            archive.write_bytes(b'changed zip')
            with self.assertRaises(ValueError):
                notarize(archive, root, 'fixture-profile', execute)

    def test_interrupted_submission_is_held_without_new_submission(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / 'App.zip'
            archive.write_bytes(b'zip fixture')
            def fail(command, log):
                raise RuntimeError('interrupted submission')
            with self.assertRaises(RuntimeError):
                notarize(archive, root, 'fixture-profile', fail)
            with self.assertRaisesRegex(ValueError, 'history'):
                notarize(archive, root, 'fixture-profile', lambda command, log: self.fail('Duplicate submit'))


if __name__ == '__main__':
    unittest.main()
