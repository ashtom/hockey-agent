# Apple Packaging

Run from a clean Git checkout containing the Xcode projects. All project, workspace, export-options, and derived-data paths resolve relative to the config file. A target can override the top-level project or workspace. Use one target entry per independently exported app; extensions and frameworks follow their scheme's normal archive dependencies.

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

Supported platforms are `ios`, `macos`, and `catalyst`. Configuration defaults to Release. Optional `derived_data` selects a stable target-owned cache. Xcode must already have the developer's signing assets and correct team configuration. Without `export_options`, the tool discovers the app's single DEVELOPMENT_TEAM using Xcode's build settings and generates automatic release-testing or developer-id options. Supply your own ExportOptions.plist for manual profiles and additional export requirements. Its secrets and signing assets stay outside this kit.

Reserve the build number through the service first. Reuse that reservation for recovery of the same source. The tool does not reserve, publish, request credentials, or enroll devices.

```sh
python3 tools/package.py --config beta.json --build-number 12 --source-commit FULL_COMMIT_SHA --output artifacts/build-12 --dry-run
python3 tools/package.py --config beta.json --build-number 12 --source-commit FULL_COMMIT_SHA --output artifacts/build-12
python3 tools/test_package.py
```

`package.py --dry-run` prints a plan without Xcode calls or creating an output directory. Execution writes `request.json`, per-target archives and logs, then `result.json`. The publisher consumes that receipt to generate immutable download names, the iOS OTA manifest, and the installer.

| Receipt fields | Contents |
| --- | --- |
| `schema_version`, `status` | `1`, `"packaged"` |
| `build_number`, `source_commit`, `targets` | Shared reservation, source SHA, and target receipts |
| Target `id`, `platform`, `bundle_identifier`, `version`, `build_number`, `source_commit` | Exported application identity |
| Target `artifact`, `sha256`, `size_bytes` | Local IPA or ZIP and its checksum and size |
| Optional `symbols`, `symbols_sha256` | dSYM ZIP and checksum |
| Optional `symbol_maps`, `symbol_maps_manifest` | Map directory and entries with `file`, `sha256`, `size_bytes` |
| Mac `notarized` | `true` after signing, notarization, stapling, and Gatekeeper checks |

For the first run, choose a new output directory. To recover, preserve it and use `package.py --resume` with the same config, source, build, and paths. Completed archive/export stages are reused. Notarization resumes from the saved submission ID. If submission was interrupted before its receipt was saved, reconcile Apple's submission history before retrying. Source files and updater settings remain under the adopting project's control. See [Signed source provenance](#signed-source-provenance) for source checks.

Exports are re-extracted before publication metadata is issued. iOS verification checks the app and embedded extension/watch bundles with codesign, requires device-platform metadata and matching reserved build numbers, and decodes each embedded provisioning profile using security cms. Profiles must be unexpired, device-bearing ad hoc distribution profiles, authorize the signed application identifier/team, and disable get-task-allow. Set per-target `expected_entitlements` to a map of bundle identifier to expected entitlement key/value pairs when your app has specific capability requirements. Unconfigured capability values are observed through signed-profile identity checks rather than assigned application-specific defaults.

Mac ZIP verification re-extracts the finished archive and rechecks identity, signature, notarization ticket, Gatekeeper acceptance, and actual executable architectures. Supported architectures are arm64 and x86_64. Profile and architecture tests use mocked Apple-tool outputs. The functional unsigned IPA fixture mocks signature verification explicitly. Those tests establish orchestration and rejection behavior; they do not prove a real signing identity, device authorization, or notarization submission.


## Optional Sparkle Updates

An app without updater metadata follows ordinary Mac packaging. An app containing Sparkle.framework, SUPublicEDKey, or SUFeedURL requires verified update signing. Configure top-level install_origin as an HTTPS origin and per-target sparkle with sign_update (path to the official Sparkle tool), optional keychain_account (default ed25519), and optional public_ed_key to assert the embedded key. The signed SUFeedURL must equal install_origin + /appcast.xml. Existing projects retain their own Sparkle framework linkage and native/Catalyst target membership; the packaging tool does not rewrite it.

The official tool signs a snapshot of the final notarized, stapled ZIP using the developer's Keychain. CryptoKit independently verifies the signature against the app's embedded SUPublicEDKey, and the snapshot and package checksums must remain unchanged. The result adds sparkle.public_ed_key, sparkle.ed_signature, and feed_url. iOS targets never acquire Sparkle metadata. No private update key is written to config, artifacts, or logs.

A target's optional required_devices list asserts specific registered device identifiers in every provisioning profile on the main app’s device platform. This validates existing developer-provided profiles and performs no device registration. Automatic signing may need allow_provisioning_updates enabled to obtain a profile already configured for those devices.

## Developer ID Slice Audit

The finished Mac ZIP is audited per architecture for its native macOS or Catalyst platform, Developer ID Application certificate requirement, Hardened Runtime, and secure timestamp. Embedded app/extension teams and versions must match. When a distribution profile exists, its expiry, unrestricted device scope, team, application prefix, capability allowlists, and actual signing certificate are checked. iOS and watchOS profile device sets are compared within their own platform because paired watches have different device identifiers. Capability-bearing apps require a profile. App-specific capabilities remain configurable through expected_entitlements; no App Group, iCloud container, or push environment is assumed. The receipt includes observed signing_evidence. Nested frameworks are covered by strict deep signature verification; application/extension executables receive the platform/profile audit.

## Complete Release Command

Add a publication object to the packaging config with origin, project, and scope. Optional notes and icon paths resolve relative to the config. The packaging install_origin must match publication.origin.

| Optional `publication` field | Input and behavior |
| --- | --- |
| `notes` | UTF-8 file with one nonempty plain-text release note per line. Takes precedence over `source_tree`. |
| `source_tree` | Git checkout directory for first-parent commit summaries when `notes` is omitted. With `--deploy`, the live release supplies the source baseline when available. Local preview and `--prepare-only` derive notes from the selected release commit only. Divergent history requires a reviewed notes file. |
| `history` | JSON file containing an array of complete public release records, or an object with a `releases` array, such as a trusted `/api/releases` export. Local preparation uses imported records. With `--deploy`, they are merged with the live catalog. Conflicting identities or newer builds are rejected. |

These paths, along with artwork paths, resolve relative to the config file. Only `--deploy` fetches the live release and catalog. It preserves the live notes and date when the same build’s source and artifact identity match. Local preparation uses its supplied or generated notes and a new preparation date.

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

Select the release mode for planning, publication, or recovery.

| `release.py` mode | Behavior |
| --- | --- |
| `--dry-run` | Validate and print the plan with a placeholder build number. No reservation, network request, or output directory. |
| Default | Save the request, reserve a build, package, deploy, and verify the published artifacts. |
| `--prepare-only` | Reserve, package, and prepare the site locally. Requires the service reservation and signing environment for a new release. |
| `--resume` | Reuse the saved request and reservation. Reuse an existing package receipt, or resume packaging. Stage publication in a fresh directory. |
| `--resume --prepare-only` | Prepare offline when the reservation and package receipt already exist, including when `OTA_BUILD_TOKEN` is unavailable. |

One release directory is serialized. Resume requires unchanged configuration, source, and reserved build. Keep its receipts, archives, and logs after failures, including failures reported after deployment.

Use `--env-file` for literal `NAME=value` entries, quoted literals, and comments. Already-exported environment values take precedence. Shell expressions are not evaluated. Credentials belong in the environment or an untracked secret file because the saved request includes configuration. Account login, device enrollment, and initial site setup are separate setup steps.

From the kit root, run unittest discovery for both tool test directories.

```sh
python3 -m unittest discover -s tools -p 'test_*.py'
python3 -m unittest discover -s tools/tests -p 'test_*.py'
```

These suites use injected Apple-tool/HTTP responses and synthetic unsigned artifacts to check orchestration and rejection paths. Validate the adopting app's real signed exports and installation separately. The optional official Sparkle signer fixture is documented below.

## CloudKit Distribution Capabilities and Optional Schema Policy

CloudKit apps always need signed Production services, containers, and environment authorized by their actual distribution profiles. Applicable signed push entitlements must also be production and profile-authorized. The kit checks these capabilities without assuming a specific container identifier.

An application can additionally choose target.cloudkit_confirmation as its own schema policy. That optional JSON receipt has schema_version 1, confirmed_by_developer true, the release source_commit, environment Production, and containers covering the signed CloudKit identifiers. The kit checks a configured receipt. Schema review, deployment, and device tests follow the adopting application's protocol and are not universally required for each release by this kit.

Publisher continuity checks preserve bundle identities and reject build downgrades. Existing Sparkle clients retain their embedded signing key: a changed or removed public key is rejected until a separately verified migration is provided. Automatic key rollover is not implemented. Marketing versions and build numbers still need to follow the application's compatibility and data-migration policy; the kit cannot infer whether an old app can read a new database.

Real Sparkle integration can be reproduced without Keychain access or deployment:

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer python3 tools/test_sparkle_integration.py --sign-update /absolute/path/to/official/Sparkle/bin/sign_update
```

This test generates an ephemeral CryptoKit signing key in memory, supplies it to the official tool via `--ed-key-file -` on stdin, runs the kit signer and independent CryptoKit verifier, prepares publication locally, then changes the ZIP and proves refusal even with its receipt checksum updated. The test does not write private keys or use a production Keychain identity.

An existing package receipt can prepare the site offline with this command.

```sh
python3 tools/publish.py --result /path/to/packages/result.json --origin https://downloads.example --output /new/local/site
```

## Import Existing Signed Artifacts

Use `import_artifacts.py` when you have signed IPA or Mac/Catalyst ZIP exports but no kit package receipt. Supply the normal target configuration and a trusted metadata JSON file. Artifact and symbol paths resolve relative to the config file.

| Metadata scope | Required fields |
| --- | --- |
| Top level | `source_commit`, `build_number`, `trusted_by_developer: true`, `targets` |
| Each target | `id`, `artifact`, `sha256`, `bundle_identifier`, `version`, `symbols_status` |
| Supplied dSYMs | `symbols_status: "provided"`, `symbols`, `symbols_sha256` |
| Unavailable dSYMs | `symbols_status: "unavailable"` |
| Optional maps | `symbol_maps` and `symbol_maps_manifest` entries containing `file`, `sha256`, `size_bytes` |

Target IDs must match the configured target set. Supply source provenance from the original release records. The importer verifies artifact bytes and signed identity, profiles/devices/platform, and Mac notarization/Gatekeeper evidence. A configured source metadata key is also checked. Updater-enabled Mac exports require the configured Sparkle signer. Missing declared symbols or mismatched hashes fail verification.

```sh
python3 tools/import_artifacts.py --config beta.json --metadata trusted-existing-release.json --reservation prior-reservation.json --output artifacts/imported-12
python3 tools/publish.py --result artifacts/imported-12/result.json --origin https://downloads.example --output artifacts/refreshed-site --notes prior-release-notes.txt --history prior-release-history.json
```

`--reservation` optionally cross-checks the source and build against an existing reservation. Import creates a verification receipt without archiving, reserving, signing app code, submitting notarization, or deploying.

iOS-only, Mac-only, and paired imports are supported. Retain the original notes, history, publication date, and reservation. Inspect the prepared site before adding `--deploy`. With `--deploy`, a matching live build keeps its notes and date. Changed bytes for that build and replacement of a newer live build are refused.

## Signed Source Provenance

Archive commands supply `BETA_SOURCE_COMMIT` with the requested Git SHA. For a new integration, add the string `BetaSourceCommit = $(BETA_SOURCE_COMMIT)` to the application's Info.plist and set `source_commit_key` to `BetaSourceCommit` at top level or per target. The configured value is verified in both archived and exported signed bytes.

| Configuration or input | Receipt `source_provenance` |
| --- | --- |
| Configured source key matches the signed artifact | `signed_metadata` |
| Normal build without a configured key, from the checked clean checkout | `verified_checkout` |
| Imported artifact without a configured key, mapped to source by trusted release records | `developer_asserted` |

Existing apps can use their own `source_commit_key` and `legacy_source_commit_keys`. At least one configured key must be present, and every present configured key must match. If the Info.plist expands a different build setting, set `source_commit_build_setting` to that identifier. Archive commands supply both it and `BETA_SOURCE_COMMIT` with the same SHA.

## Tool Versions and Provenance

Packaging uses the selected Xcode/macOS toolchain and standard-library Python. Resolve the Vercel CLI and component dependencies normally, and record the versions actually used with the release. Follow [Dependencies and toolchains](DEPENDENCIES.md) for the corresponding validation checks. Retain the kit's [third-party notices](../README.md#license-and-dependencies) and the app's existing dependency workflow.
