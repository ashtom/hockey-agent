"""Validate the release container and preserve internal framework links during extraction."""
from pathlib import PurePosixPath
import stat
import unicodedata
import zipfile


def check_archive(artifact, platform):
    members = set()
    links = set()
    apps = set()
    with zipfile.ZipFile(artifact) as archive:
        for record in archive.infolist():
            parts = record.filename.rstrip('/').split('/')
            if any(part in ('', '.', '..') or ':' in part or '\\' in part for part in parts):
                raise ValueError('Invalid member name in release archive')
            canonical = unicodedata.normalize('NFD', '/'.join(parts)).casefold()
            if canonical in members:
                raise ValueError('Duplicate release archive member')
            members.add(canonical)
            if platform != 'ios' and parts[0] != '__MACOSX' and not parts[0].endswith('.app'):
                raise ValueError('Unexpected file outside Mac app')
            if platform == 'ios' and len(parts) == 3 and parts[0] == 'Payload' and parts[1].endswith('.app') and parts[2] == 'Info.plist':
                apps.add(parts[1])
            if platform != 'ios' and parts[1:] == ['Contents', 'Info.plist'] and parts[0].endswith('.app'):
                apps.add(parts[0])
            if stat.S_ISLNK(record.external_attr >> 16):
                if not 0 < record.file_size <= 4096:
                    raise ValueError('Invalid framework link length')
                target = archive.read(record).decode()
                if target.startswith('/') or ':' in target or '\\' in target or '..' in target.split('/'):
                    raise ValueError('Framework links must stay inside the app')
                links.add(canonical)
    if len(apps) != 1:
        raise ValueError('Expected exactly one primary app in the release archive')
    if any(str(parent) in links for name in members for parent in PurePosixPath(name).parents):
        raise ValueError('Archive writes through a framework link')
    if platform != 'ios' and any(name.split('/')[0] not in {'__macosx', unicodedata.normalize('NFD', next(iter(apps))).casefold()} for name in members):
        raise ValueError('Unexpected additional Mac bundle')
