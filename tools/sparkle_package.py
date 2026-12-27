"""Sign updater-bearing Mac packages with Sparkle's developer-installed tool."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from sparkle_release import encoded_bytes, validate_sparkle, verify_signature


def sign_package(app, info, package, configuration, target, root):
    framework = any(app.rglob('Sparkle.framework'))
    public = info.get('SUPublicEDKey')
    feed = info.get('SUFeedURL')
    if not (framework or public or feed or target.get('sparkle')):
        return {}
    if not framework or not encoded_bytes(public, 32):
        raise ValueError('Updater-bearing app needs its Sparkle framework and valid embedded public key')
    settings = target.get('sparkle') or {}
    origin = configuration.get('install_origin', '')
    parts = urlsplit(origin)
    if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
            or parts.path not in ('', '/') or parts.query or parts.fragment):
        raise ValueError('Sparkle requires a public HTTPS install_origin without credentials, path or query')
    expected = origin.rstrip('/') + '/appcast.xml'
    if feed != expected:
        raise ValueError('Embedded Sparkle feed differs from the publication origin')
    if settings.get('public_ed_key', public) != public:
        raise ValueError('Configured Sparkle public key differs from the signed app')
    tool = (root / settings.get('sign_update', '')).resolve()
    if not settings.get('sign_update') or not tool.is_file() or not os.access(tool, os.X_OK):
        raise ValueError('Configure the official Sparkle sign_update executable for this target')
    before = hashlib.sha256(package.read_bytes()).digest()
    with tempfile.TemporaryDirectory(prefix='sparkle-package-') as temporary:
        snapshot = Path(temporary) / 'update.zip'
        shutil.copyfile(package, snapshot)
        signature = subprocess.check_output([str(tool), '--account', settings.get('keychain_account', 'ed25519'), '-p', str(snapshot)], text=True).strip()
        metadata = validate_sparkle({'public_ed_key': public, 'ed_signature': signature})
        verify_signature(snapshot, metadata)
        if hashlib.sha256(snapshot.read_bytes()).digest() != before or hashlib.sha256(package.read_bytes()).digest() != before:
            raise ValueError('Update package changed during signing')
    return {'sparkle': metadata, 'feed_url': feed}
