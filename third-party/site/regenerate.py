#!/usr/bin/env python3
"""Capture notices from the site dependencies actually installed on this machine."""
import argparse
import datetime
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import tempfile


def installed(modules, seen=None):
    seen = set() if seen is None else seen
    if not modules.is_dir():
        return
    for directory in sorted(modules.iterdir()):
        if directory.name.startswith('.') or not directory.is_dir():
            continue
        packages = sorted(directory.iterdir()) if directory.name.startswith('@') else [directory]
        for package in packages:
            if not (package / 'package.json').is_file() or package.resolve() in seen:
                continue
            seen.add(package.resolve())
            yield package
            yield from installed(package / 'node_modules', seen)


class SnapshotRecoveryError(RuntimeError):
    pass


def verify_owned_snapshot(output):
    licenses = output / 'licenses'
    inventory = output / 'inventory.json'
    if not inventory.exists():
        if licenses.exists() or licenses.is_symlink() or (output / 'PACKAGES.md').exists():
            raise ValueError('Existing notice output is not recorded as generated; choose a fresh directory')
        return
    if inventory.is_symlink() or (output / 'PACKAGES.md').is_symlink() or licenses.is_symlink():
        raise ValueError('Generated notice outputs must not be symlinks')
    snapshot = json.loads(inventory.read_text())
    if snapshot.get('schema_version') != 2 or not isinstance(snapshot.get('packages'), list):
        raise ValueError('Existing notice inventory is not a recognized generated snapshot')
    declared = set()
    directories = {Path('licenses')}
    for package in snapshot['packages']:
        for notice in package['notices']:
            relative = Path(notice['path'])
            if relative.is_absolute() or '..' in relative.parts or relative.parts[:1] != ('licenses',):
                raise ValueError('Existing inventory contains an escaping notice path')
            path = output / relative
            if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != notice['sha256']:
                raise ValueError('Existing notice was modified or is missing; preserve it before regeneration')
            declared.add(relative)
            directories.update(parent for parent in relative.parents if parent != Path('.'))
    actual = set()
    if licenses.exists():
        for path in licenses.rglob('*'):
            if path.is_symlink():
                raise ValueError('Existing notice tree contains a symlink')
            relative = path.relative_to(output)
            if path.is_dir():
                if relative not in directories:
                    raise ValueError('Existing notice directory contains unrelated content')
            else:
                actual.add(relative)
    if actual != declared:
        raise ValueError('Existing notice tree contains unrelated files')


def commit_snapshot(staging, output):
    verify_owned_snapshot(output)
    backup = staging / 'previous'
    backup.mkdir()
    saved, placed = [], []
    try:
        for name in ['licenses', 'inventory.json', 'PACKAGES.md']:
            if (output / name).exists():
                os.replace(output / name, backup / name)
                saved.append(name)
            os.replace(staging / name, output / name)
            placed.append(name)
    except BaseException:
        try:
            for name in reversed(placed):
                os.replace(output / name, staging / name)
            for name in reversed(saved):
                os.replace(backup / name, output / name)
        except BaseException as error:
            raise SnapshotRecoveryError('Restore interrupted; previous snapshot retained in ' + str(backup)) from error
        raise


def regenerate(site, output):
    packages = list(installed(site / 'node_modules'))
    if not packages:
        raise ValueError('Install the downstream site dependencies first')
    output.mkdir(parents=True, exist_ok=True)
    verify_owned_snapshot(output)
    records = []
    rows = []
    slugs = set()
    staging = Path(tempfile.mkdtemp(prefix='site-notices-', dir=output.parent))
    preserve = False
    try:
        (staging / 'licenses').mkdir()
        for package in packages:
            metadata = json.loads((package / 'package.json').read_text())
            name, version = metadata['name'], metadata['version']
            location = package.relative_to(site).as_posix()
            if not isinstance(name, str) or not isinstance(version, str):
                raise ValueError('Package name and version must be text')
            identity = hashlib.sha256(json.dumps([location, name, version]).encode()).hexdigest()
            ordinary_name = re.fullmatch(r'(?:@[A-Za-z0-9][A-Za-z0-9._-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*', name)
            ordinary_version = re.fullmatch(r'[0-9][A-Za-z0-9.+_-]*', version)
            if ordinary_name and ordinary_version and len(name) <= 214 and len(version) <= 128:
                slug = name.replace('@', '').replace('/', '--') + '-' + version
                if slug in slugs:
                    slug += '-' + identity[:16]
            else:
                slug = 'package-' + identity[:16]
            if slug in slugs:
                raise ValueError('Package notice destination collision')
            slugs.add(slug)
            notices = []
            for current, directories, files in os.walk(package, followlinks=False):
                directories[:] = [value for value in directories if value != 'node_modules' and not (Path(current) / value).is_symlink()]
                for filename in sorted(files):
                    if not any(word in filename.lower() for word in ('license', 'licence', 'notice', 'copying', 'copyright')):
                        continue
                    source = Path(current) / filename
                    if source.is_symlink():
                        continue
                    relative = Path('licenses') / slug / source.relative_to(package)
                    destination = staging / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    data = source.read_bytes()
                    destination.write_bytes(data)
                    notices.append({'path': relative.as_posix(), 'source_path': source.relative_to(package).as_posix(), 'sha256': hashlib.sha256(data).hexdigest()})
            record = {'name': name, 'version': version, 'license': metadata.get('license'), 'installed_path': location, 'notices': notices}
            if not notices:
                record['limitation'] = 'Installed package supplies no license or copyright notice file; consult upstream before distribution.'
            records.append(record)
            links = ', '.join('[' + notice['source_path'] + '](' + notice['path'] + ')' for notice in notices) or 'No upstream notice file in installed package'
            rows.append('| ' + name + ' | ' + version + ' | ' + str(metadata.get('license', 'unspecified')) + ' | ' + links + ' |')
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        snapshot = {'schema_version': 2, 'snapshot_at': now, 'scope': 'notice snapshot of actual installed downstream site packages; versions are informational', 'packages': records}
        (staging / 'inventory.json').write_text(json.dumps(snapshot, indent=2) + '\n')
        (staging / 'PACKAGES.md').write_text('# Installed package notice snapshot\n\nCaptured ' + now + '. Regenerate after installing or updating dependencies.\n\n| Package | Observed version | Declared license | Copied notices |\n| --- | --- | --- | --- |\n' + '\n'.join(rows) + '\n')
        commit_snapshot(staging, output)
        return snapshot
    except SnapshotRecoveryError:
        preserve = True
        raise
    finally:
        if not preserve:
            shutil.rmtree(staging)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=Path(__file__).resolve().parents[2] / 'site')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent)
    arguments = parser.parse_args()
    snapshot = regenerate(arguments.site.resolve(), arguments.output.resolve())
    print('Captured', len(snapshot['packages']), 'installed packages; missing notices:', sum(not record['notices'] for record in snapshot['packages']))
