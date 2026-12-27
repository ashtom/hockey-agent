"""Opt-in real Sparkle/CryptoKit fixture. No Keychain or network access."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
import zipfile

import publish
import sparkle_package


def exercise(tool):
    with tempfile.TemporaryDirectory(prefix='sparkle-integration-') as temporary:
        root = Path(temporary)
        generator = root / 'key.swift'
        generator.write_text('import CryptoKit\nimport Foundation\nlet key = Curve25519.Signing.PrivateKey()\nlet output = ["private": key.rawRepresentation.base64EncodedString(), "public": key.publicKey.rawRepresentation.base64EncodedString()]\nprint(String(data: try JSONSerialization.data(withJSONObject: output), encoding: .utf8)!)\n')
        keys = json.loads(subprocess.check_output(['xcrun', 'swift', str(generator)], text=True))
        app = root / 'Fixture.app'
        (app / 'Contents/Frameworks/Sparkle.framework').mkdir(parents=True)
        archive = root / 'Fixture.zip'
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('Fixture.app/fixture.txt', 'ephemeral integration fixture')
        actual_output = subprocess.check_output
        def sign(command, **kwargs):
            if Path(command[0]).resolve() == tool.resolve():
                # Override only signing credential delivery; use the actual official tool and
                # independently verify using the kit's unchanged CryptoKit subprocess.
                return actual_output([str(tool), '--ed-key-file', '-', '-p', command[-1]], input=keys['private'] + '\n', text=True)
            return actual_output(command, **kwargs)
        info = {'SUPublicEDKey': keys['public'], 'SUFeedURL': 'https://downloads.example/appcast.xml'}
        with patch.object(sparkle_package.subprocess, 'check_output', side_effect=sign):
            signed = sparkle_package.sign_package(app, info, archive, {'install_origin': 'https://downloads.example'}, {'sparkle': {'sign_update': str(tool)}}, root)
        target = {'id': 'mac', 'platform': 'macos', 'bundle_identifier': 'example.fixture', 'version': '1.0', 'build_number': '12', 'minimum_os_version': '13.0', 'architectures': ['arm64'], 'artifact': str(archive), 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'size_bytes': archive.stat().st_size, **signed}
        result = {'schema_version': 1, 'status': 'packaged', 'source_commit': 'a' * 40, 'build_number': '12', 'targets': [target]}
        publish.prepare(result, 'https://downloads.example', root / 'site', [])
        archive.write_bytes(archive.read_bytes() + b'altered')
        target.update(sha256=hashlib.sha256(archive.read_bytes()).hexdigest(), size_bytes=archive.stat().st_size)
        try:
            publish.prepare(result, 'https://downloads.example', root / 'tampered-site', [])
        except (ValueError, subprocess.SubprocessError):
            return
        raise AssertionError('Modified signed bytes were accepted')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sign-update', type=Path, required=True)
    exercise(parser.parse_args().sign_update.resolve())
    print('Real Sparkle signer, CryptoKit verification, publication preparation and tamper rejection passed')
