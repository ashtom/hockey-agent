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

The publisher consumes result.json. It chooses immutable artifact destinations and generates the iOS OTA manifest from the exported IPA identity. The browser web manifest and Mac update feed are separate publication concerns. This packager does not inject app-specific updater settings or rewrite source files. Source provenance is checked against Git and retained in the artifact receipt. Configured signed source metadata is checked in archives and exported artifacts.

Output directories must be new. Preserve a failed output and its request/logs, especially notarization submission IDs, before deciding on recovery. Use --resume with identical config, source, build and output directory to reuse completed archive/export stages and reconcile the saved notarization submission ID. A changed input is refused. An interrupted submission without a receipt stays held for manual Apple-history reconciliation and cannot automatically submit again. The unsigned fixture test exercises planning, IPA identity, hashes and receipts without signing or publishing; real-device installation and signed native/Catalyst exports require developer validation.

Exports are re-extracted before publication metadata is issued. iOS verification checks the app and embedded extension/watch bundles with codesign, requires device-platform metadata and matching reserved build numbers, and decodes each embedded provisioning profile using security cms. Profiles must be unexpired, device-bearing ad hoc distribution profiles, authorize the signed application identifier/team and disable get-task-allow. Set per-target `expected_entitlements` to a map of bundle identifier to expected entitlement key/value pairs when your app has specific capability requirements. Unconfigured capability values are observed through signed-profile identity checks rather than assigned application-specific defaults.

Mac ZIP verification re-extracts the finished archive and rechecks identity, signature, notarization ticket, Gatekeeper acceptance and actual executable architectures. Supported architectures are arm64 and x86_64. Profile and architecture tests use mocked Apple-tool outputs. The functional unsigned IPA fixture mocks signature verification explicitly. Those tests establish orchestration and rejection behavior; they do not prove a real signing identity, device authorization or notarization submission.


## Optional Sparkle updates

An app without updater metadata follows ordinary Mac packaging. An app containing Sparkle.framework, SUPublicEDKey or SUFeedURL requires verified update signing. Configure top-level install_origin as an HTTPS origin and per-target sparkle with sign_update (path to the official Sparkle tool), optional keychain_account (default ed25519) and optional public_ed_key to assert the embedded key. The signed SUFeedURL must equal install_origin + /appcast.xml. Existing projects retain their own Sparkle framework linkage and native/Catalyst target membership; the packaging tool does not rewrite it.

The official tool signs a snapshot of the final notarized, stapled ZIP using the developer's Keychain. CryptoKit independently verifies the signature against the app's embedded SUPublicEDKey, and the snapshot and package checksums must remain unchanged. The result adds sparkle.public_ed_key, sparkle.ed_signature and feed_url. iOS targets never acquire Sparkle metadata. No private update key is written to config, artifacts or logs.

A target's optional required_devices list asserts specific registered device identifiers in every provisioning profile on the main app’s device platform. This validates existing developer-provided profiles and performs no device registration. Automatic signing may need allow_provisioning_updates enabled to obtain a profile already configured for those devices.

## Developer ID slice audit

The finished Mac ZIP is audited per architecture for its native macOS or Catalyst platform, Developer ID Application certificate requirement, Hardened Runtime and secure timestamp. Embedded app/extension teams and versions must match. When a distribution profile exists, its expiry, unrestricted device scope, team, application prefix, capability allowlists and actual signing certificate are checked. iOS and watchOS profile device sets are compared within their own platform because paired watches have different device identifiers. Capability-bearing apps require a profile. App-specific capabilities remain configurable through expected_entitlements; no App Group, iCloud container or push environment is assumed. The receipt includes observed signing_evidence. Nested frameworks are covered by strict deep signature verification; application/extension executables receive the platform/profile audit.

## Complete release command

Add a publication object to the packaging config with origin, project and scope. Optional notes and icon paths resolve relative to the config. The packaging install_origin must match publication.origin.

```json
{
  "publication": {
    "origin": "https://downloads.example",
    "project": "YOUR_VERCEL_PROJECT",
    "scope": "YOUR_VERCEL_SCOPE",
    "notes": "release-notes.txt"
  }
}
```

```sh
python3 tools/release.py --config beta.json --source-commit FULL_COMMIT_SHA --output artifacts/release-12 --dry-run
python3 tools/release.py --config beta.json --source-commit FULL_COMMIT_SHA --output artifacts/release-12 --prepare-only
python3 tools/release.py --config beta.json --source-commit FULL_COMMIT_SHA --output artifacts/release-12 --resume
```

Dry-run validates the plan without reservation, building, signing or network requests. Its planned build is a placeholder, replaced only by the service's durable reservation. Prepare-only reserves and packages and builds the site without deploying. Execution serializes one release directory, saves the complete request identity, reserves idempotently, packages and invokes the publisher, whose production checks verify metadata and public artifact checksums before completion. Resume reuses the saved reservation and package receipt, and stages publication in a fresh directory. Configuration, source and reserved-build changes are rejected. Published failures preserve logs and artifacts for inspection, including failures after deployment.

The optional --env-file accepts literal NAME=value lines, quoted literals and comments. It never evaluates shell expressions and preserves already-exported environment values. Use the developer's secret store or a private untracked file for OTA_BUILD_TOKEN and hosting credentials. Request receipts store configuration, so credentials belong in the environment rather than config. No enrollment, bootstrap deployment, UI prompting or credentials entry happens automatically.

Run the focused tool tests with python3 tools/test_package.py, test_sparkle_package.py, test_notarization.py, test_mac_audit.py and test_release.py. Current tests validate orchestration through injected subprocess/HTTP responses and synthetic unsigned artifacts. A successful real signed native/Catalyst/iOS release remains a separate acceptance step.

## CloudKit distribution capabilities and optional schema policy

CloudKit apps always need signed Production services, containers and environment authorized by their actual distribution profiles. Applicable signed push entitlements must also be production and profile-authorized. The kit checks these capabilities without assuming a specific container identifier.

An application can additionally choose target.cloudkit_confirmation as its own schema policy. That optional JSON receipt has schema_version 1, confirmed_by_developer true, the release source_commit, environment Production and containers covering the signed CloudKit identifiers. The kit checks a configured receipt. Schema review, deployment and device tests follow the adopting application's protocol and are not universally required for each release by this kit.

Publisher continuity checks preserve bundle identities and reject build downgrades. Existing Sparkle clients retain their embedded signing key: a changed or removed public key is rejected until a separately verified migration is provided. Automatic key rollover is not implemented. Marketing versions and build numbers still need to follow the application's compatibility and data-migration policy; the kit cannot infer whether an old app can read a new database.

Real Sparkle integration can be reproduced without Keychain access or deployment:

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer python3 tools/test_sparkle_integration.py --sign-update /absolute/path/to/official/Sparkle/bin/sign_update
```

This test generates an ephemeral CryptoKit signing key in memory, supplies it to the official tool via `--ed-key-file -` on stdin, runs the kit signer and independent CryptoKit verifier, prepares publication locally, then changes the ZIP and proves refusal even with its receipt checksum updated. The test does not write private keys or use a production Keychain identity.

For offline website recovery with an existing verified package, `python3 tools/publish.py --result /path/to/packages/result.json --origin https://downloads.example --output /new/local/site` prepares locally without reserving or deploying. `release.py --resume --prepare-only` also stays offline when its saved reservation and package result are present, including when OTA_BUILD_TOKEN is unavailable. Starting a new release with prepare-only still needs the service reservation and developer build/signing environment.

## Import existing signed artifacts

`import_artifacts.py` verifies existing iOS IPA and native macOS/Catalyst ZIP exports without requiring a previous kit receipt. Supply ordinary target config and explicit trusted import metadata. Artifact and symbol paths resolve relative to the config. Metadata contains source_commit, build_number, trusted_by_developer true and targets. Every target requires id, artifact, sha256, bundle_identifier, version and symbols_status. Use symbols_status provided with symbols pointing to the existing dSYM ZIP and symbols_sha256, or explicitly unavailable. Optional symbol_maps needs symbol_maps_manifest entries containing file basename, sha256 and size_bytes. Missing declared symbols or mismatched hashes fail rather than disappearing from the receipt.

```sh
python3 tools/import_artifacts.py --config beta.json --metadata trusted-existing-release.json --reservation prior-reservation.json --output artifacts/imported-12
python3 tools/publish.py --result artifacts/imported-12/result.json --origin https://downloads.example --output artifacts/refreshed-site --notes prior-release-notes.txt --history prior-release-history.json
```

The optional reservation cross-checks its source and build. Import performs no reservation, archive, signing of app code, notarization submission or deployment. It reuses signature/profile/device/platform and Mac ticket/Gatekeeper checks. Updater-enabled Mac ZIPs still require the configured Sparkle signer and independent verification of the exact ZIP. Receipts mark source_provenance developer_asserted because a signature alone does not establish which Git checkout produced an arbitrary existing artifact. The developer must establish that mapping through their original release evidence. Primary app identifier, marketing version, reserved build and artifact checksum must match the explicit metadata.

iOS-only, Mac-only and paired imports are supported. Each existing exported app keeps its normal target identifier. Retain the original release's notes, history, publication date and reservation alongside the artifacts. The publisher preserves recorded notes/date for an identical already-published artifact and refuses changed bytes for an existing build or replacing a newer production build. Use --deploy only after inspecting the locally prepared refresh.

Packager receipts now bind dSYM bytes with symbols_sha256 and each generated UUID map with symbol_maps_manifest [{file,sha256,size_bytes}]. The one-command release forwards publication.history, maskable_icon, pinned_tab_icon and source_tree as the matching publisher flags, in addition to notes/icon.


## Signed source provenance

Every archive command supplies BETA_SOURCE_COMMIT with the requested full Git SHA. New adopters add BetaSourceCommit = $(BETA_SOURCE_COMMIT) to the application Info.plist and configure source_commit_key as BetaSourceCommit at top level or per target. The key must survive signing in both the archive and restored exported app, and its value must match the requested source. Existing projects can configure their own key and legacy_source_commit_keys during migration. All present configured keys must agree, and at least one must exist. Without configured keys, normal builds retain verified_checkout provenance; imports retain developer_asserted provenance. A matching configured value verified inside a signed artifact yields signed_metadata provenance. Configure source_commit_key for new applications to bind Git identity into their signed bytes.

Legacy projects whose Info.plist expands another build setting can configure source_commit_build_setting with that setting's identifier. Archive commands then supply both that setting and BETA_SOURCE_COMMIT with the same SHA, while source_commit_key/legacy_source_commit_keys select the actual signed Info.plist fields to verify.

## Tool versions and provenance

Packaging uses the selected Xcode/macOS toolchain and standard-library Python. Resolve the Vercel CLI and component dependencies normally, and record the versions actually used with the release. Follow [Dependencies and toolchains](DEPENDENCIES.md) for the corresponding validation checks. Retain the kit's [third-party notices](../THIRD_PARTY_NOTICES.md) and the app's existing dependency workflow.
