# Set up beta distribution and crash collection

Copy this prompt into your coding agent in the app checkout.

> Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app. Detect its existing platforms, confirm scope one question at a time, set up beta distribution and crash collection, and ship the first beta on Vercel.

## Golden path

1. Inspect the Xcode project and the app’s existing release configuration.
2. On first setup, show the detected products. If scope is still open, ask one question such as **“I found iOS and Mac Catalyst. Use both for this beta?”** Wait for the answer.
3. Reuse the app’s signing setup and Vercel destination. Configure distribution, updates and crash collection for the selected products. When asked to ship and public distribution is authorized, publish, verify and return the install URL and build number.

For later releases, “ship a new beta” uses the saved setup. Interrupt only for a decision or action that actually blocks the requested work.

## 1. Meet the developer in their app

Agent: work through the steps in order and perform the available discovery and verification yourself. Keep one decision or manual action outstanding at a time. State the evidence, recommend the next choice and ask only for what remains unresolved. Wait for that answer before asking the next question. A scope choice, public-access authorization, account login and signing-profile selection are separate steps. Reuse earlier authorization and verified settings instead of asking the developer to supply them again. Keep a short record of the chosen targets, checks and public install URL in the adopting app. Keep credentials, report bodies and device identifiers out of that record.

Locate this file's companion repository first. If you received a link to this file, clone the repository at the same revision. For a pasted copy, ask for a local kit checkout or use `gh repo clone ashtom/hockey-agent` with the developer’s existing access. Record the kit commit so a later agent can reproduce the setup. Inspect any existing `beta.local.json`, project release instructions, Vercel linkage and prior packaging/publication receipts before proposing new configuration. Reuse trusted choices after checking that they match the selected app and current environment. Use a separate checkout alongside the app, or vendor the kit at a pinned revision according to the developer's usual workflow. Set these shell variables to the two absolute paths.

```sh
KIT=/path/to/hockey-agent
APP=/path/to/the/app
```

Start with the existing app checkout and read its build and release instructions. Detect its configured products in step 2 before asking for platform scope. Keep this discovery read-only. One Vercel project serves one selected app family. Registered iPhones and iPads install from Safari; Mac testers download a signed, notarized ZIP. The distribution origin is public HTTPS, and anyone with its URL can fetch the published binaries. After scope is settled, explain that audience. Ask for public-access authorization separately if the current request or established release instructions have not already granted it.

## 2. Discover targets and signing settings

Use a Mac with full Xcode, Python 3.11+, Git, and the Node version required by `site/package.json`. Check `xcodebuild -version`, `xcrun --find notarytool`, `python3 --version` and `node --version`. If Command Line Tools is selected, set `DEVELOPER_DIR` to the developer's Xcode installation for this shell. Respect the project's dependency manager and selected SDK.

```sh
python3 "$KIT/tools/discover.py" "$APP" --detect-platforms
```

Start with `classification` (iOS only, Mac only, both, no shipping app, or unknown) and `detected_platforms` (`ios`, native `macos`, or `catalyst`). Check the app targets, bundle IDs, schemes and archive configurations in `containers[].schemes[]` against the project's release instructions. An iPhone/iPad app available on Apple silicon through “Designed for iPad” still uses iOS delivery. The report lists that compatibility separately.

Present a short recommendation and ask once when scope has not already been established by the developer or a trusted release configuration. For example, **“I found an iOS app and a Mac Catalyst build in the Journal scheme. Set up beta distribution for both, or change the scope?”** For a Mac-only project, offer to proceed with Mac or expand to iOS. Use the same pattern for iOS-only. Create or enable another platform only when the developer chooses to expand.

When detection is incomplete, inspect the cited project, generator and scheme files and rerun the relevant read-only checks. Describe the remaining uncertainty and ask the smallest concrete question needed to resolve it. For multiple app families, show the candidates with their bundle IDs and schemes and ask which app family to configure first. Finish that selection before creating a Vercel project or a release configuration. Distinguish shared frameworks, test hosts and extensions from distributable applications. A signing-team choice can be resolved later during signing setup.

Use the confirmed selection for every following step. Add update, diagnostics, installation, signing and publication integration only to products recorded in that selection and `beta.local.json`. Platform-specific sections apply only when the corresponding product was selected. Discovery itself creates no targets or platform scaffolding.

After confirmation, use the workspace or project and archive configuration identified for each selected product. Set `ARCHIVE_CONFIG` to its scheme's Archive configuration (often `Release`). Inspect signing for that product:

```sh
python3 "$KIT/tools/discover.py" "$CONTAINER" --scheme "$SCHEME" --platform ios --configuration "$ARCHIVE_CONFIG"
```

Use `macos` or `catalyst` for the other destinations. Review effective app and extension bundle IDs, version/build, team, signing style, entitlements and Info.plist settings. Inspect embedded targets and archive configuration in the shared scheme, even if an extension is absent from the scheme's build-settings listing. For generated projects, make any lasting change in the generator's source. Ask the developer to choose only when multiple viable schemes or teams remain unresolved after checking the project’s release configuration and previous selection. If the team is missing, have them select it in Xcode's **Signing & Capabilities** for their targets and rerun discovery.

**iOS:** Inspect the configured profiles and prior device requirements for the app and every signed extension. Reuse the established tester set and verify its profile coverage. Ask about registration only for missing or newly requested devices. Use Xcode's automatic signing if the project uses it. For manual signing, reuse the trusted Release Testing / Ad Hoc export options plist with per-bundle mappings; ask for its location only if it cannot be found. The team, profile and identity come from their project or their choices. [Apple's Ad Hoc provisioning guide](https://developer.apple.com/help/account/provisioning-profiles/create-an-ad-hoc-provisioning-profile/)

**Mac:** Verify access to the configured Developer ID Application identity and capability profiles. Reuse the trusted signing and notarization configuration. The app must support the hardened runtime for notarization. If no profile has been selected, ask the developer to choose an existing `notarytool` Keychain alias. If credentials are missing, have them run `xcrun notarytool store-credentials` interactively and enter their Apple credentials there. Record only the profile alias locally. [Apple's notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## 3. Create an app-specific local configuration

Reuse the adopting app’s verified `beta.local.json`, updating only values that discovery shows need to change. For a first setup, write it with project paths relative to that file. Ignore it, generated artifacts, private export plists, and any local secret files in **the adopting app's** Git configuration. Replace every example value below with a value discovered or chosen above. Populate `targets` with the confirmed products and set each target’s `configuration` if its archive configuration differs from `Release`. The two-target example below illustrates a family that already contains separate iOS and native Mac products; use the detected paths, schemes and platform values for this app.

```json
{
  "project": "FieldJournal.xcodeproj",
  "targets": [
    {"id": "phone", "platform": "ios", "scheme": "NotebookPhone"},
    {"id": "desktop", "platform": "macos", "scheme": "NotebookDesktop",
     "notary_profile": "<developer-chosen Keychain alias>"}
  ]
}
```

Use `workspace` in place of `project` for a workspace. A target can specify its own project or workspace. For Catalyst, use `"platform": "catalyst"` and the scheme that supports that destination. If manual signing is already configured, set the target's `export_options` to its developer-supplied plist path. Enable `allow_provisioning_updates` only if the developer wants Xcode to manage provisioning during this release. Ensure each bundle uses the reserved build setting for its bundle version. For each configured adopting app target add the string Info.plist key `BetaSourceCommit` with value `$(BETA_SOURCE_COMMIT)`, and set the target’s `source_commit_key` to `BetaSourceCommit`. The packager verifies that the final signed bytes carry the requested Git SHA. Discover existing signed provenance keys on previously shipped apps and configure their actual names. Preserve existing bundle identifiers and production entitlements.

Run a plan against the app's Git commit before reserving a build. The number here is for planning only:

```sh
cd "$APP"
SOURCE=$(git rev-parse HEAD)
python3 "$KIT/tools/package.py" --config beta.local.json --source-commit "$SOURCE" \
  --build-number 1 --output artifacts/beta-plan --dry-run
```

Show the developer the resolved schemes, destinations, and archive paths. If a target is missing or Xcode reports ambiguous signing, correct that one choice and repeat.

## 4. Set up the install site on Vercel

First inspect the trusted publication configuration, `.vercel/project.json`, previous receipts and the live origin. Verify the linked team, project and stable HTTPS origin belong to this app family. Reuse them when they agree. Set `PROJECT`, `SCOPE` and `ORIGIN` from that evidence. For an existing site, read its live release and counter before making changes.

For missing setup, resolve these in order, one outstanding question or manual action at a time.

1. Establish the Vercel team from existing access. Ask the developer to choose only if ownership remains ambiguous. Then resolve the project name, reusing a matching dedicated project when available. Run `npx --yes vercel whoami`; if login is needed, request that manual action and wait for it to finish. Link the selected project with `npx --yes vercel link --cwd "$KIT/site"`. Use the **Other** framework preset. Confirm the production domain from its actual project settings. Configure CLI deployments of the prepared site and signed binaries; an automatic Git deployment of the empty template can replace them.
2. Verify the existing private Vercel Blob integration. If absent, ask the developer to link a **private Vercel Blob** store to Production, then resume after that action. Its server-side `BLOB_READ_WRITE_TOKEN` stores reports, symbol maps, counters and history. Download assets are public. [Vercel Blob security](https://vercel.com/docs/vercel-blob/security)
3. Reconcile `APP_BUNDLE_IDS` and `APP_BINARY_NAMES` with the selected apps and signed extensions. Read executable names from build settings or archives. Preserve historical IDs and binary names required by earlier builds.
4. Reuse `OTA_BUILD_TOKEN` through the developer’s configured secret manager and sensitive Production environment. If it is missing, request that the developer create and store a high-entropy token, then wait. Keep it out of chat and application bundles. It authorizes build reservation, release registration, private symbol uploads and report access. Environment changes take effect on deployment. [Vercel environment configuration](https://vercel.com/docs/environment-variables/managing-environment-variables)
5. Reuse the existing counter and receipts. For a first initialization, inspect trusted release records for the highest reserved or distributed integer across platforms and channels. Ask for the missing history only if those records cannot establish it. Use zero for a confirmed new app. The counter supports 1–9999; an exhausted range requires a separate versioning decision. Confirm anonymous tester access for the selected public install paths. If public distribution has not been authorized, explain the binary visibility and request that authorization on its own before deployment.

For a first site, after the destination and public access are authorized, run:

```sh
(cd "$KIT/site" && npm install --ignore-scripts --package-lock=false && npm test)
python3 "$KIT/tools/bootstrap-site.py" --origin "$ORIGIN" --project "$PROJECT" \
  --scope "$SCOPE" --seed "$LAST_BUILD" --deploy
curl -fsS "$ORIGIN/api/build-number"
```

The first deployment should show an empty installer and the counter should equal the seed. On an existing kit installation, read the current counter and release before deciding whether initialization is needed. If an empty site was deployed but initialization failed, correct the storage configuration, redeploy it if needed to pick up environment changes, and retry initialization without `--deploy`. Preserve the existing counter and receipts. See [the service guide](site/README.md) for individual endpoints.

## 5. Integrate installation, updates and crash collection

**Mac.** Inspect the app’s actual Sparkle declaration and resolved version first. Keep a compatible version already in use after running the bridge, signing and restart checks. Sparkle 2.10.1 is the tested first-integration example. Preserve an existing compatible newer version when applying that example. Reuse an existing trusted installation/updater integration after verifying it against the configured product. For a first integration, set up the first-launch offer to move into Applications, the Sparkle native plug-in, scheduled and manual checks, the signing key and safe restart callbacks. Use the complete [Mac setup and upgrade walkthrough](mac-updates/README.md), including the Catalyst target membership and sandbox instructions where applicable. Discover existing update keys and use the adopting developer's stable Vercel origin. If this app already has testers, identify the installed version they will upgrade from.

**iOS and iPadOS.** Reuse verified update hooks. For a first integration, wire foreground update offers and a manual Check for Updates action to the same origin. Use the [iOS update integration](ios-updates/README.md). Check the same-build, unsupported-OS, newer-build and failed-network paths on the chosen targets.

**Diagnostics.**

Add `native/` as a **local Swift package**, link the `BetaDiagnostics` product to each selected app target, and import it in the app lifecycle. Vendor the package or configure a stable local kit path so other developers and CI can resolve the dependency. If the app is generated by XcodeGen, Tuist or another tool, add the dependency there. Use the complete [native integration example](native/README.md) for SwiftUI, UIKit or AppKit.

Configure the public HTTPS endpoint `$ORIGIN/api/diagnostics` and the running app's bundle identifier. Use a private Application Support directory per app. Enable the collector for the intended beta configuration. Explain diagnostic sharing to testers and restore their explicit preference at launch. Retain the collector, flush queued reports when the app becomes active, and clear the queue on opt-out. Wire a user-initiated local report list and export action using the native guide. If the developer needs the original full MetricKit report locally, implement its separate consent and purge controls. Upload the minimized report. Confirm both enabled and disabled behavior locally. If the app is sandboxed on Mac, inspect its network-client entitlement before testing delivery. Preserve the app's privacy disclosures and explain the actual collection and retention policy to its owner. [Apple MetricKit](https://developer.apple.com/documentation/MetricKit)

Before packaging, add the kit MIT text to each target that includes kit code. For a Mac target that uses Sparkle or LetsMove, also include the notices for the components it ships. Check the resources in the exported app. [Carrying licenses into the distributed product](#carry-licenses-into-the-distributed-product)

Commit the adopting app's reviewed integration and dependency changes, verify the release checkout is clean, and record its SHA. Run its normal release checks. Keep release-specific local files under ignored paths.

## 6. Reserve, package, then publish

**Standard release.** Configure the top-level `publication` object in `beta.local.json` with `origin`, `project`, and `scope` from step 4, plus a `notes` path to reviewed release notes. Reuse the configured artwork and notes path when they are valid for this release. The optional `icon` is the adopting app's high-resolution PNG. Discover existing branding assets before requesting artwork; ask only when the intended asset remains unresolved. Draft release notes from the actual source delta when no reviewed notes exist. For Mac targets, set the same `install_origin` and the target's `sparkle` configuration from step 5. Review the [packaging and recovery guide](tools/PACKAGING.md), including capability-specific checks for the app's signed extensions and CloudKit containers. Verify the commit and any linked profile choices before reserving.

```sh
cd "$APP"
SOURCE=$(git rev-parse HEAD)
RUN="$APP/artifacts/beta-$(date -u +%Y%m%dT%H%M%SZ)"
python3 "$KIT/tools/release.py" --config beta.local.json --source-commit "$SOURCE" --output "$RUN" --dry-run
python3 "$KIT/tools/release.py" --config beta.local.json --source-commit "$SOURCE" --output "$RUN"
```

The second command reserves the build, packages the configured products, publishes the install site, verifies its public entry points, and uploads private symbols. Save the release directory and use `--resume` with the same source, config and output to finish an interrupted run. For a page-only refresh using previously verified signed artifacts, use the existing packaging receipt with `publish.py`. If only the signed artifacts and trusted historical metadata remain, restore the receipt with [the verified import tool](tools/import_artifacts.py) using the packaging guide. Supply `--icon` for generated browser icons, `--maskable-icon` for maskable artwork, and `--pinned-tab-icon` for Safari's monochrome pinned tab. Include the same artwork on later site deployments. Keep only the update platform(s) the developer selected for this app.

**Split packaging and publication.** Use one release operator or CI concurrency group per install origin. Use one fresh release directory for a candidate and the **same reservation receipt** when retrying it. From the clean app checkout:

```sh
cd "$APP"
SOURCE=$(git rev-parse HEAD)
RUN="$APP/artifacts/beta-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$RUN"
BUILD=$(python3 "$KIT/tools/reserve.py" --origin "$ORIGIN" \
  --source-commit "$SOURCE" --receipt "$RUN/reservation.json")
python3 "$KIT/tools/package.py" --config "$APP/beta.local.json" \
  --build-number "$BUILD" --source-commit "$SOURCE" --output "$RUN/package"
```

Reuse reviewed notes that describe this candidate, or write the reviewed source-derived notes to `$RUN/notes.txt`, one nonempty item per line. Inspect `$RUN/package/result.json`: check the bundle IDs, exported versions, shared build number, SHA-256 values, and Mac notarization. Confirm matching dSYMs and UUID maps exist for each app's own executable; set **Debug Information Format** to **DWARF with dSYM File** for Release if needed. Keep logs, archives, dSYMs and the reservation private. Reconcile a saved notarization submission ID and resume the same request after recoverable interruptions. Ask the developer for a missing signing choice, permission or credential. Use [the packaging guide](tools/PACKAGING.md) to diagnose the failing stage.

Prepare the installer locally first. Inspect its generated HTML, release metadata and (for iOS) the manifest in `$RUN/preview`. Use a new output directory for production:

```sh
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/preview"
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/production" \
  --project "$PROJECT" --scope "$SCOPE" --deploy
```

If publication is interrupted, read the live `/release.json` before retrying. Reuse the same signed files, build, source, notes and reservation; choose a fresh publishing output directory. If a newer build is live, leave it in place. If packaging failed, preserve the failed directory and Apple's submission ID. Inspect the notarization result before starting a replacement package. Installed iOS apps can offer the new manifest. Installed Mac builds with Sparkle receive the signed ZIP through the appcast.

## 7. Verify the tester and developer experience

1. Read `$ORIGIN/release.json` and compare the build, source commit, version and artifact hashes with the packaging receipt. Open the public installer as a tester. Confirm the applicable platform links and release notes.
2. Test an upgrade from N to N+1 as well as a fresh install. Check the Applications offer on Mac, Sparkle’s scheduled and manual checks, and refusal to restart over unsaved work. Confirm saved edits survive the approved relaunch. On iOS check foreground and manual offers, the OS install prompt, and the website fallback.
3. On a registered iPhone or iPad, have a tester open the site in Safari, install, launch, and report the displayed build. On a separate Mac, download the ZIP through the page, extract it, and verify Finder launches the signed, notarized app with Gatekeeper enabled. Record which platform checks a person actually completed.
4. In a disposable, opted-in beta test environment, follow the native guide's diagnostic acceptance check. Verify the sharing-off path too. Local test payloads demonstrate the transport. Verify OS-delivered crash reports separately on a supported real device or Mac; delivery can be delayed. Confirm a known app frame resolves with the matching build's symbol map.
5. Read private reports from the release machine. `OTA_BUILD_TOKEN` stays in the environment. Report IDs and report contents belong in private tooling.

```sh
# Search a user-exported folder locally.
python3 "$KIT/tools/reports.py" --local "$EXPORTED_REPORTS" --grep hang

# Read the private server inbox.
export OTA_INSTALL_ORIGIN="$ORIGIN"
python3 "$KIT/tools/reports.py"
python3 "$KIT/tools/reports.py" "$BUILD"
# Use a unique prefix returned by the previous command.
python3 "$KIT/tools/reports.py" "$BUILD" "$REPORT_PREFIX"
```

A missing frame name calls for comparing the binary UUID in the report with the dSYM and the uploaded map. An empty inbox calls for checking consent, collector lifetime, the endpoint, the published build list, bundle IDs, HTTP receipt and OS delivery. Hand back the install URL, build, commit, evidence for each platform and outstanding human checks. Ongoing releases begin at step 6 using the verified product selection, project, signing configuration, update keys, storage, counter, artwork and current release notes. Ask again only when evidence exposes a new choice, missing authority or required manual action. Use the [feature and acceptance checklist](FEATURES.md) for handoff.

## Dependencies and toolchains

The kit's dependency resolution, toolchain requirements and upgrade checks are in [Dependencies and toolchains](tools/DEPENDENCIES.md). Preserve the app's existing resolved project dependencies and SDK choice. Run site Node tooling separately from the app's dependency manager. Record the selected tool versions with release receipts. Include [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) when copying or vendoring the kit.

## Carry licenses into the distributed product

When copying kit code into an application, retain the complete [MIT license](LICENSE) and copyright text with that code. Add a copy named `HockeyAgent-LICENSE.txt` to the app target's resource phase, so the final app contains it. For generated projects, declare that resource in the generator source. A source-repository license alone does not establish that the archived app contains the notice.

For Sparkle integration, copy the complete license/notice supplied with the exact selected Sparkle release into app resources as `Sparkle-LICENSE.txt`, including its copyright and third-party notice text. Preserve the framework's existing notices as well. Use [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) to identify the relevant upstream source and shipped licenses. Apply the corresponding notice instructions for LetsMove when including the first-install component.

Before signing the distribution archive, ensure those resources belong to the shipping target. After archiving and export, inspect the actual app resource directory and compare each bundled notice byte-for-byte with its reviewed source. Native Mac resources are normally under `App.app/Contents/Resources`; iOS resources are normally at the app bundle root. Confirm the equivalent files in the exported IPA or extracted Mac ZIP, and rerun signature validation after any rebuild. Add notice changes to the build inputs, then rebuild and sign the app.

Developers copying or adapting site code should retain the kit MIT text alongside that source and follow [the site's third-party notices](third-party/site/README.md) for the dependency versions actually installed. Recheck those notices when changing the site manifest or Vercel SDK. Keep source attribution and notices when redistributing the standalone tools or native adapters.
