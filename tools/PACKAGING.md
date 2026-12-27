# Apple packaging

Run from a clean Git checkout containing the Xcode projects. All project, workspace, export-options and derived-data paths resolve relative to the config file. A target can override the top-level project or workspace. Use one target entry per independently exported app; extensions and frameworks follow their scheme's normal archive dependencies.

```json
{
  "project": "Phone.xcodeproj",
  "jobs": 4,
  "allow_provisioning_updates": false,
  "targets": [
    {"id": "ios", "platform": "ios", "scheme": "Phone"},
    {"id": "mac", "platform": "macos", "scheme": "Desktop", "project": "Desktop.xcodeproj", "notary_profile": "YOUR_KEYCHAIN_PROFILE"},
    {"id": "catalyst", "platform": "catalyst", "scheme": "Phone", "export_options": "MacExportOptions.plist", "notary_profile": "YOUR_KEYCHAIN_PROFILE"}
  ]
}
```

Supported platforms are `ios`, `macos` and `catalyst`. Configuration defaults to Release. Optional `derived_data` selects a stable target-owned cache. Xcode must already have the developer's signing assets and correct team configuration. Without `export_options`, the tool discovers the app's single DEVELOPMENT_TEAM using Xcode's build settings and generates automatic release-testing or developer-id options. Supply your own ExportOptions.plist for manual profiles and additional export requirements. Its secrets and signing assets stay outside this kit.

Reserve the build number through the service first. Reuse that reservation for recovery of the same source. The tool does not reserve, publish, request credentials or enroll devices.

```sh
python3 tools/package.py --config beta.json --build-number 12 --source-commit FULL_COMMIT_SHA --output artifacts/build-12 --dry-run
python3 tools/package.py --config beta.json --build-number 12 --source-commit FULL_COMMIT_SHA --output artifacts/build-12
python3 tools/test_package.py
```

Dry planning makes no Xcode calls and creates no output directory. Execution requires every configured project to belong to a clean checkout at the supplied source commit. It writes request.json first, then per-target archives, logs, exports and result.json. The final top-level result.json has schema_version 1, status packaged, build_number, source_commit and targets. Every target contains id, platform, bundle_identifier, version, build_number, source_commit, artifact, sha256 and size_bytes. Optional symbols and symbol_maps point to the dSYM ZIP and UUID-named gzip JSON maps. Native Mac and Catalyst targets also report notarized true after codesign verification, accepted notarization, stapling, ticket validation and Gatekeeper assessment.

The publisher consumes result.json. It chooses immutable artifact destinations and generates the iOS OTA manifest from the exported IPA identity. The browser web manifest and Mac update feed are separate publication concerns. This packager does not inject app-specific updater settings or modify Info.plist source stamps. Source provenance is checked against Git and retained in the artifact receipt.

Output directories must be new. Preserve a failed output and its request/logs, especially notarization submission IDs, before deciding on recovery. This first version has no automatic resume command. Inspect Apple's submission history before submitting a previous archive again. The unsigned fixture test exercises planning, IPA identity, hashes and receipts without signing or publishing; real-device installation and signed native/Catalyst exports require developer validation.

Exports are re-extracted before publication metadata is issued. iOS verification checks the app and embedded extension/watch bundles with codesign, requires device-platform metadata and matching reserved build numbers, and decodes each embedded provisioning profile using security cms. Profiles must be unexpired, device-bearing ad hoc distribution profiles, authorize the signed application identifier/team and disable get-task-allow. Set per-target `expected_entitlements` to a map of bundle identifier to expected entitlement key/value pairs when your app has specific capability requirements. Unconfigured capability values are observed through signed-profile identity checks rather than assigned application-specific defaults.

Mac ZIP verification re-extracts the finished archive and rechecks identity, signature, notarization ticket, Gatekeeper acceptance and actual executable architectures. Supported architectures are arm64 and x86_64. Profile and architecture tests use mocked Apple-tool outputs. The functional unsigned IPA fixture mocks signature verification explicitly. Those tests establish orchestration and rejection behavior; they do not prove a real signing identity, device authorization or notarization submission.
