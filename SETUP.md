# Set up beta distribution and crash collection

Give this file to your coding agent in a checkout of the app you want to distribute. A suitable first prompt is **“Follow SETUP.md in Hockey Agent for this app. Detect this app’s existing platforms first, show me the evidence and proposed scope, then build and verify our first beta.”**

## 1. Meet the developer in their app

Agent: work through the steps in order. Run the commands you can, show what you discovered, and ask one concrete question when a choice or a human account action is needed. After the developer answers, resume at that step. Keep a short record of the chosen targets, checks and public install URL in the adopting app. Keep credentials, report bodies and device identifiers out of that record.

Locate this file's companion repository first. If you received a link to this file, clone the repository at the same revision. For a pasted copy, ask for a local kit checkout or use `gh repo clone ashtom/hockey-agent` with the developer’s existing access. Record the kit commit so a later agent can reproduce the setup. Use a separate checkout alongside the app, or vendor the kit at a pinned revision according to the developer's usual workflow. Set these shell variables to the two absolute paths.

```sh
KIT=/path/to/hockey-agent
APP=/path/to/the/app
```

Start with the existing app checkout and read its build and release instructions. Detect its configured products in step 2 before asking for platform scope. Keep this discovery read-only. One Vercel project serves one selected app family. Registered iPhones and iPads install from Safari; Mac testers download a signed, notarized ZIP. The distribution origin is public HTTPS, and anyone with its URL can fetch the published binaries. Explain that audience when presenting the proposed scope and confirm it before publication.

## 2. Discover targets and signing settings

Use a Mac with full Xcode, Python 3.11+, Git, and the Node version required by `site/package.json`. Check `xcodebuild -version`, `xcrun --find notarytool`, `python3 --version` and `node --version`. If Command Line Tools is selected, set `DEVELOPER_DIR` to the developer's Xcode installation for this shell. Respect the project's dependency manager and pinned SDK.

```sh
python3 "$KIT/tools/discover.py" "$APP" --detect-platforms
```

Start with `classification` (iOS only, Mac only, both, no shipping app, or unknown) and `detected_platforms` (`ios`, native `macos`, or `catalyst`). Check the app targets, bundle IDs, schemes and archive configurations in `containers[].schemes[]` against the project's release instructions. An iPhone/iPad app available on Apple silicon through “Designed for iPad” still uses iOS delivery. The report lists that compatibility separately.

Present a short recommendation and ask once. For example, **“I found an iOS app and a Mac Catalyst build in the Journal scheme. Set up beta distribution for both, or change the scope?”** For a Mac-only project, offer to proceed with Mac or expand to iOS. Use the same pattern for iOS-only. Create or enable another platform only when the developer chooses to expand.

When detection is incomplete, inspect the cited project, generator and scheme files and rerun the relevant read-only checks. Describe the remaining uncertainty and ask the smallest concrete question needed to resolve it. For multiple app families, show the candidates with their bundle IDs and schemes and ask which app family to configure first. Finish that selection before creating a Vercel project or a release configuration. Distinguish shared frameworks, test hosts and extensions from distributable applications. A signing-team choice can be resolved later during signing setup.

Use the confirmed selection for every following step. Add update, diagnostics, installation, signing and publication integration only to products recorded in that selection and `beta.local.json`. Platform-specific sections apply only when the corresponding product was selected. Discovery itself creates no targets or platform scaffolding.

After confirmation, use the workspace or project and archive configuration identified for each selected product. Set `ARCHIVE_CONFIG` to its scheme's Archive configuration (often `Release`). Inspect signing for that product:

```sh
python3 "$KIT/tools/discover.py" "$CONTAINER" --scheme "$SCHEME" --platform ios --configuration "$ARCHIVE_CONFIG"
```

Use `macos` or `catalyst` for the other destinations. Review effective app and extension bundle IDs, version/build, team, signing style, entitlements and Info.plist settings. Inspect embedded targets and archive configuration in the shared scheme, even if an extension is absent from the scheme's build-settings listing. For generated projects, make any lasting change in the generator's source. Ask the developer to choose when there are multiple viable schemes or teams. If the team is missing, have them select it in Xcode's **Signing & Capabilities** for their targets and rerun discovery.

**iOS:** Have the developer confirm the intended tester devices are registered and included in the distribution profiles for the app and each signed extension. Use Xcode's automatic signing if the project uses it. For manual signing, ask for the path to their Release Testing / Ad Hoc export options plist with the per-bundle mappings. The team, profile and identity come from their project or their choices. [Apple's Ad Hoc provisioning guide](https://developer.apple.com/help/account/provisioning-profiles/create-an-ad-hoc-provisioning-profile/)

**Mac:** Confirm access to the project's Developer ID Application signing identity, its private key or authorized cloud signing, and the entitlement profiles required by its capabilities. The app must support the hardened runtime for notarization. Ask the developer to choose an existing `notarytool` Keychain profile, or have them run `xcrun notarytool store-credentials` interactively and enter their Apple credentials there. Record only the profile alias locally. [Apple's notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## 3. Create an app-specific local configuration

Write `beta.local.json` in the adopting app, with project paths relative to that file. Ignore it, generated artifacts, private export plists, and any local secret files in **the adopting app's** Git configuration. Replace every example value below with a value discovered or chosen above. Populate `targets` with the confirmed products and set each target’s `configuration` if its archive configuration differs from `Release`. The two-target example below illustrates a family that already contains separate iOS and native Mac products; use the detected paths, schemes and platform values for this app.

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

1. Ask which Vercel team should own the site and what project name the developer wants. Create or select a dedicated project with the **Other** framework preset. For a new project, run `npx --yes vercel@65.14.0 link --cwd "$KIT/site"` and follow the prompts to select the chosen scope and create or link the named project. For an existing link, verify its scope and project before changing anything. Confirm the production domain in the Vercel project. Set `PROJECT`, `SCOPE`, and `ORIGIN` in the release shell to that project name, team slug, and stable HTTPS origin with no trailing slash. The CLI deploys a prepared directory containing both functions and signed binaries; configure the project for CLI deployments. A separate automatic deployment from Git can replace that directory with the empty template.
2. Run `npx --yes vercel@65.14.0 whoami`. If login is needed, let the developer complete it. In the Vercel dashboard link a **private Vercel Blob** store to this project's Production environment. Confirm its server-side `BLOB_READ_WRITE_TOKEN` integration. Reports, symbol maps, build counters and release history use that store. The download files are public deployment assets. [Vercel Blob security](https://vercel.com/docs/vercel-blob/security)
3. In the project's Production environment settings, create `APP_BUNDLE_IDS` from the exact distributed app bundle identifiers, comma-separated without spaces. Set `APP_BINARY_NAMES` to the exact executable names of the apps and any extensions whose frames should be named. Obtain these from Xcode's `EXECUTABLE_NAME` or the archived bundle's `CFBundleExecutable`. Keep historical IDs and names when supporting old builds.
4. Have the developer generate a high-entropy `OTA_BUILD_TOKEN` in their secret manager. Store it as a sensitive Production environment variable and load the same value into the release shell through their normal secret manager. The release machine uses it to reserve builds, register releases, upload symbols, and read private reports. Only the public diagnostics URL belongs in an app. Environment changes take effect on deployment. [Vercel environment configuration](https://vercel.com/docs/environment-variables/managing-environment-variables)
5. Confirm the selected platform’s install page, manifest or appcast, published binaries and diagnostics endpoint can be reached by a tester without Vercel team login. Administrator APIs have their own bearer authentication. Ask for the highest reserved or distributed integer build across both platforms and release channels. Use zero only for a new app. The kit's counter supports 1–9999; if the next suitable number exceeds that range, stop and agree on a compatible versioning policy before configuring the service.

After the developer confirms the destination and public access, run:

```sh
(cd "$KIT/site" && npm ci --ignore-scripts && npm test)
python3 "$KIT/tools/bootstrap-site.py" --origin "$ORIGIN" --project "$PROJECT" \
  --scope "$SCOPE" --seed "$LAST_BUILD" --deploy
curl -fsS "$ORIGIN/api/build-number"
```

The first deployment should show an empty installer and the counter should equal the seed. On an existing kit installation, read the current counter and release before deciding whether initialization is needed. If an empty site was deployed but initialization failed, correct the storage configuration, redeploy it if needed to pick up environment changes, and retry initialization without `--deploy`. Preserve the existing counter and receipts. See [the service guide](site/README.md) for individual endpoints.

## 5. Integrate installation, updates and crash collection

**Mac.** Set up the first-launch offer to move into Applications, the Sparkle native plug-in, scheduled and manual checks, the signing key and safe restart callbacks. Use the complete [Mac setup and upgrade walkthrough](mac-updates/README.md), including the Catalyst target membership and sandbox instructions where applicable. Discover existing update keys and use the adopting developer's stable Vercel origin. If this app already has testers, identify the installed version they will upgrade from.

**iOS and iPadOS.** Wire foreground update offers and a manual Check for Updates action to the same origin. Use the [iOS update integration](ios-updates/README.md). Check the same-build, unsupported-OS, newer-build and failed-network paths on the chosen targets.

**Diagnostics.**

Add `native/` as a **local Swift package**, link the `BetaDiagnostics` product to each selected app target, and import it in the app lifecycle. Vendor the package or pin the kit's location so other developers and CI can resolve the dependency. If the app is generated by XcodeGen, Tuist or another tool, add the dependency there. Use the complete [native integration example](native/README.md) for SwiftUI, UIKit or AppKit.

Configure the public HTTPS endpoint `$ORIGIN/api/diagnostics` and the running app's bundle identifier. Use a private Application Support directory per app. Enable the collector for the intended beta configuration. Explain diagnostic sharing to testers and restore their explicit preference at launch. Retain the collector, flush queued reports when the app becomes active, and clear the queue on opt-out. Wire a user-initiated local report list and export action using the native guide. If the developer needs the original full MetricKit report locally, implement its separate consent and purge controls. Upload the minimized report. Confirm both enabled and disabled behavior locally. If the app is sandboxed on Mac, inspect its network-client entitlement before testing delivery. Preserve the app's privacy disclosures and explain the actual collection and retention policy to its owner. [Apple MetricKit](https://developer.apple.com/documentation/MetricKit)

Commit the adopting app's reviewed integration and dependency changes, verify the release checkout is clean, and record its SHA. Run its normal release checks. Keep release-specific local files under ignored paths.

## 6. Reserve, package, then publish

**Standard release.** Configure the top-level `publication` object in `beta.local.json` with `origin`, `project`, and `scope` from step 4, plus a `notes` path to reviewed release notes. The optional `icon` is the adopting app's high-resolution PNG. For Mac targets, set the same `install_origin` and the target's `sparkle` configuration from step 5. Review the [packaging and recovery guide](tools/PACKAGING.md), including capability-specific checks for the app's signed extensions and CloudKit containers. Verify the commit and any linked profile choices before reserving.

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

Write the developer-approved release notes to `$RUN/notes.txt`, one nonempty item per line. Inspect `$RUN/package/result.json`: check the bundle IDs, exported versions, shared build number, SHA-256 values, and Mac notarization. Confirm matching dSYMs and UUID maps exist for each app's own executable; set **Debug Information Format** to **DWARF with dSYM File** for Release if needed. Keep logs, archives, dSYMs and the reservation private. Reconcile a saved notarization submission ID and resume the same request after recoverable interruptions. Ask the developer for a missing signing choice, permission or credential. Use [the packaging guide](tools/PACKAGING.md) to diagnose the failing stage.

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

A missing frame name calls for comparing the binary UUID in the report with the dSYM and the uploaded map. An empty inbox calls for checking consent, collector lifetime, the endpoint, the published build list, bundle IDs, HTTP receipt and OS delivery. Hand back the install URL, build, commit, evidence for each platform and outstanding human checks. Ongoing releases begin at step 6 with the same project, storage, and counter. Use the [feature and acceptance checklist](FEATURES.md) for handoff.
