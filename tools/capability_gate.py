"""Validate production CloudKit signing; optional developer schema policy."""
from fnmatch import fnmatchcase
import json
from pathlib import Path


def verify_cloudkit(entitlements, confirmation, source, profile=None):
    services_key = 'com.apple.developer.icloud-services'
    containers_key = 'com.apple.developer.icloud-container-identifiers'
    environment_key = 'com.apple.developer.icloud-container-environment'
    services = entitlements.get(services_key, [])
    if 'CloudKit' not in services:
        return
    containers = entitlements.get(containers_key)
    if not isinstance(containers, list) or not containers or any(not isinstance(value, str) or not value.startswith('iCloud.') for value in containers):
        raise ValueError('Signed CloudKit containers are missing or invalid')
    if entitlements.get(environment_key) != 'Production' or not profile:
        raise ValueError('CloudKit distribution needs signed Production capabilities and profile authorization')
    for key, values in [(services_key, ['CloudKit']), (containers_key, containers), (environment_key, ['Production'])]:
        allowed = profile.get(key)
        allowed = allowed if isinstance(allowed, list) else [allowed]
        if any(not any(isinstance(candidate, str) and fnmatchcase(value, candidate) for candidate in allowed) for value in values):
            raise ValueError('Profile does not authorize signed production CloudKit capability')
    for key in ['aps-environment', 'com.apple.developer.aps-environment']:
        if key in entitlements:
            allowed = profile.get(key)
            if entitlements[key] != 'production' or 'production' not in (allowed if isinstance(allowed, list) else [allowed]):
                raise ValueError('CloudKit push capability must be production and profile-authorized')
    if confirmation:
        receipt = json.loads(Path(confirmation).read_text())
        if (receipt.get('schema_version') != 1 or receipt.get('confirmed_by_developer') is not True
                or receipt.get('source_commit') != source or receipt.get('environment') != 'Production'
                or not set(containers).issubset(receipt.get('containers', []))):
            raise ValueError('Optional application schema policy does not match signed capabilities and source')
