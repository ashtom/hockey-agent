#!/usr/bin/env python3
"""Reserve, package, prepare or publish an immutable Apple beta release."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

import package
from reserve import reserve


def load_environment(path):
    if not path:
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, separator, value = line.partition('=')
        if not separator or not key.replace('_', '').isalnum() or key[0].isdigit():
            raise ValueError('Environment file must contain literal NAME=value entries')
        if value[:1] in ('"', "'") and value[-1:] == value[:1]:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def release(config, root, source, directory, *, dry_run=False, resume=False, prepare_only=False):
    publication = config['publication']
    origin = publication['origin'].rstrip('/')
    parts = urlsplit(origin)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        raise ValueError('Publication requires an HTTPS origin')
    if config.get('install_origin', origin).rstrip('/') != origin:
        raise ValueError('Packaging install origin differs from publication origin')
    config = {**config, 'install_origin': origin}
    package.plan(config, root, directory / 'packages', '1', source)
    if not prepare_only and not all(publication.get(key) for key in ['project', 'scope']):
        raise ValueError('Deployment requires publication project and scope')
    if dry_run:
        return {'status': 'planned', 'reservation': {'origin': origin, 'source_commit': source}, 'packaging': package.plan(config, root, directory / 'packages', '1', source), 'publication': 'prepare-only' if prepare_only else 'deploy', 'build_number': 'reserved at execution'}
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.release.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = directory / 'release-request.json'
        identity = {'source_commit': source, 'configuration': config, 'config_root': str(root)}
        if state.exists():
            if not resume or json.loads(state.read_text()) != identity:
                raise ValueError('Existing release requires --resume and identical source/configuration')
        else:
            if resume:
                raise ValueError('No saved release to resume')
            state.write_text(json.dumps(identity, indent=2) + '\n')
        build = str(reserve(origin, source, directory / 'reservation.json', os.environ.get('OTA_BUILD_TOKEN')))
        packages = directory / 'packages'
        receipt = packages / 'result.json'
        if not receipt.exists():
            package.package(config, root, packages, build, source, resume=resume and packages.exists())
        result = json.loads(receipt.read_text())
        if result['source_commit'] != source or str(result['build_number']) != build:
            raise ValueError('Package receipt differs from reserved release')
        # Publication recovery uses a fresh staging directory, preserving old deployment evidence.
        stage = directory / 'site'
        count = 0
        while stage.exists():
            count += 1
            stage = directory / f'site-{count}'
        command = [sys.executable, str(Path(__file__).with_name('publish.py')), '--result', str(receipt), '--origin', origin, '--output', str(stage)]
        for key in ['notes', 'icon', 'history', 'maskable_icon', 'pinned_tab_icon', 'source_tree']:
            if publication.get(key):
                command.extend(['--' + key.replace('_', '-'), str((root / publication[key]).resolve())])
        if not prepare_only:
            command.extend(['--deploy', '--project', publication['project'], '--scope', publication['scope']])
        with (directory / f'publish-{count}.log').open('wb') as log:
            completed = subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=log)
        published = json.loads(completed.stdout)
        if published['status'] != ('prepared' if prepare_only else 'published'):
            raise ValueError('Publication did not reach requested state')
        (directory / 'result.json').write_text(json.dumps(published, indent=2) + '\n')
        return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--env-file', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    load_environment(args.env_file)
    result = release(json.loads(args.config.read_text()), args.config.resolve().parent, args.source_commit, args.output.resolve(), dry_run=args.dry_run, resume=args.resume, prepare_only=args.prepare_only)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
