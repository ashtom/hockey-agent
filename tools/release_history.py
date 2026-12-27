"""Portable release notes and history for site refreshes and migrations."""
import json
from pathlib import Path
import re
import subprocess


def notes_from_git(root, source, previous=None):
    if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', source):
        raise ValueError('Expected a full source commit for release notes')
    baseline = (previous or {}).get('source_commit')
    if baseline == source:
        return list(previous['notes'])
    revision = ['-1', source]
    if baseline:
        if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', baseline):
            raise ValueError('Expected a full previous source commit')
        if subprocess.run(['git', 'merge-base', '--is-ancestor', baseline, source], cwd=root).returncode:
            raise ValueError('The release histories diverge. Provide a reviewed notes file.')
        revision = [baseline + '..' + source]
    messages = subprocess.check_output(['git', 'log', '--first-parent', '--format=%B%x00', *revision],
                                       cwd=root, text=True)
    titles = []
    for message in messages.split('\x00'):
        lines = [line.strip() for line in message.splitlines() if line.strip()]
        if lines:
            title = lines[1] if lines[0].startswith('Merge pull request ') and len(lines) > 1 else lines[0]
            if title not in titles:
                titles.append(title)
    return titles[:100]


def read_history(path, site, environment):
    """Use the service's own validator and strip unrelated or private input fields before rendering."""
    script = """import {releaseMetadata} from './lib/release-history.js';
import {readFileSync} from 'node:fs';
const input = JSON.parse(readFileSync(process.argv[1]));
const entries = Array.isArray(input) ? input : input.releases;
if (!Array.isArray(entries) || entries.length > 999) throw Error('Expected up to 999 releases');
console.log(JSON.stringify(entries.map(releaseMetadata)));"""
    output = subprocess.check_output(['node', '--input-type=module', '-e', script, str(Path(path).resolve())],
                                     cwd=site, env=environment, text=True)
    return json.loads(output)


def merge_older(current, live, imported):
    newest = int(current['build_number'])
    merged = {}
    for entry in [*live, *imported]:
        build = int(entry['build_number'])
        if build == newest:
            if entry['sha256'] != current['sha256'] or entry.get('macos') != current.get('macos'):
                raise ValueError('Current history entry conflicts with packaged artifacts')
            continue
        if build > newest:
            raise ValueError('Release history includes a newer build')
        if build in merged:
            old = merged[build]
            if any(old.get(k) != entry.get(k) for k in ('sha256', 'macos', 'bundle_identifier', 'source_commit', 'published_at')):
                raise ValueError('Conflicting history entries for the same build')
            continue
        merged[build] = entry
    return [merged[build] for build in sorted(merged, reverse=True)]
