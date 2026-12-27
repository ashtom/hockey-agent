"""Restartable notarization bound to one exact exported ZIP."""
import hashlib
import json
from pathlib import Path


def notarize(submission, directory, profile, execute):
    identity = {'sha256': hashlib.sha256(submission.read_bytes()).hexdigest(), 'profile': profile}
    state = directory / 'notary-request.json'
    receipt = directory / 'notary-submit.json'
    if state.exists():
        if json.loads(state.read_text()) != identity:
            raise ValueError('Notarization input or profile changed; retain the existing submission')
    else:
        state.write_text(json.dumps(identity))
        # Mark intent first. An interrupted submission without a receipt is ambiguous and must
        # be reconciled in Apple's history instead of automatically submitting again.
        execute(['xcrun', 'notarytool', 'submit', submission, '--keychain-profile', profile, '--output-format', 'json'], receipt)
    try:
        identifier = json.loads(receipt.read_text())['id']
    except (OSError, ValueError, KeyError) as error:
        raise ValueError('Submission receipt missing; reconcile Apple submission history before retrying') from error
    info = directory / 'notary-info.json'
    execute(['xcrun', 'notarytool', 'info', identifier, '--keychain-profile', profile, '--output-format', 'json'], info)
    status = json.loads(info.read_text()).get('status')
    if status == 'In Progress':
        execute(['xcrun', 'notarytool', 'wait', identifier, '--keychain-profile', profile, '--output-format', 'json'], directory / 'notary-wait.json')
        execute(['xcrun', 'notarytool', 'info', identifier, '--keychain-profile', profile, '--output-format', 'json'], info)
        status = json.loads(info.read_text()).get('status')
    if status != 'Accepted':
        raise ValueError('Notarization not accepted; inspect the saved submission before recovery')
