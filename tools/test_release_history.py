from pathlib import Path
import subprocess
import tempfile
import unittest
from release_history import merge_older, notes_from_git


class HistoryTests(unittest.TestCase):
    def test_older_entries_cannot_replace_or_overtake_a_release(self):
        head = {'build_number': '4', 'sha256': 'head'}
        old = {'build_number': '3', 'sha256': 'old'}
        self.assertEqual(merge_older(head, [head, old], [old]), [old])
        for bad in [{**old, 'sha256': 'other'}, {**old, 'build_number': '5'}]:
            with self.assertRaises(ValueError):
                merge_older(head, [old], [bad])

    def test_notes_follow_the_chosen_git_range(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            def git(*args):
                return subprocess.check_output(['git', '-c', 'user.name=Tester', '-c', 'user.email=test@example.invalid',
                                                '-c', 'commit.gpgsign=false', *args], cwd=folder, text=True).strip()
            git('init', '-q')
            git('commit', '--allow-empty', '-qm', 'First beta')
            start = git('rev-parse', 'HEAD')
            git('commit', '--allow-empty', '-qm', 'Fix the icon')
            end = git('rev-parse', 'HEAD')
            self.assertEqual(notes_from_git(folder, end, {'source_commit': start}), ['Fix the icon'])
