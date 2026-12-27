# Set up beta distribution and crash collection

Give this file to your coding agent in a checkout of the app you want to distribute. A suitable first prompt is **“Follow SETUP.md in Hockey Agent for this app. Walk me through the decisions, then build and verify our first beta.”**

## 1. Meet the developer in their app

Agent: work through the steps in order. Run the commands you can, show what you discovered, and ask one concrete question when a choice or a human account action is needed. After the developer answers, resume at that step. Keep a short record of the chosen targets, checks and public install URL in the adopting app. Keep credentials, report bodies and device identifiers out of that record.

Locate this file's companion repository first. If you received a link to this file, clone the repository at the same revision. For a pasted copy, ask for a local kit checkout or use `gh repo clone ashtom/hockey-agent` with the developer’s existing access. Record the kit commit so a later agent can reproduce the setup. Use a separate checkout alongside the app, or vendor the kit at a pinned revision according to the developer's usual workflow. Set these shell variables to the two absolute paths.

```sh
KIT=/path/to/hockey-agent
APP=/path/to/the/app
```

Ask which products to distribute: iPhone/iPad, Mac, or both. For Mac, establish whether this is a native macOS scheme or the iOS app built with Mac Catalyst. One Vercel project serves one app family. Explain the two installation experiences: registered iPhones and iPads install from Safari, and Mac testers download a signed, notarized app in a ZIP. The distribution origin is a public HTTPS site. Anyone with the URL can fetch the published binaries. Confirm that this audience is appropriate before publishing.

## 2. Discover targets and signing settings

Use a Mac with full Xcode, Python 3.11+, Git, and the Node version required by `site/package.json`. Check `xcodebuild -version`, `xcrun --find notarytool`, `python3 --version` and `node --version`. If Command Line Tools is selected, set `DEVELOPER_DIR` to the developer's Xcode installation for this shell. Respect the project's dependency manager and pinned SDK.

```sh
python3 "$KIT/tools/discover.py" "$APP"
```

Select the workspace if that is how the app normally builds. Pass its path, or the chosen project path, to the helper again to list shared schemes. For each intended product, inspect its **actual Release settings**. Adapt this example to the chosen container and scheme:

```sh
python3 "$KIT/tools/discover.py" "$CONTAINER"
python3 "$KIT/tools/discover.py" "$CONTAINER" --scheme "$SCHEME" --platform ios
```

Use `macos` or `catalyst` for the other destinations. Review effective app and extension bundle IDs, version/build, team, signing style, entitlements and Info.plist settings. Inspect embedded targets and archive configuration in the shared scheme, even if an extension is absent from the scheme's build-settings listing. For generated projects, make any lasting change in the generator's source. Ask the developer to choose when there are multiple viable schemes or teams. If the team is missing, have them select it in Xcode's **Signing & Capabilities** for their targets and rerun discovery.

**iOS:** Have the developer confirm the intended tester devices are registered and included in the distribution profiles for the app and each signed extension. Use Xcode's automatic signing if the project uses it. For manual signing, ask for the path to their Release Testing / Ad Hoc export options plist with the per-bundle mappings. The team, profile and identity come from their project or their choices. [Apple's Ad Hoc provisioning guide](https://developer.apple.com/help/account/provisioning-profiles/create-an-ad-hoc-provisioning-profile/)

**Mac:** Confirm access to the project's Developer ID Application signing identity, its private key or authorized cloud signing, and the entitlement profiles required by its capabilities. The app must support the hardened runtime for notarization. Ask the developer to choose an existing `notarytool` Keychain profile, or have them run `xcrun notarytool store-credentials` interactively and enter their Apple credentials there. Record only the profile alias locally. [Apple's notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## 3. Create an app-specific local configuration

Write `beta.local.json` in the adopting app, with project paths relative to that file. Ignore it, generated artifacts, private export plists, and any local secret files in **the adopting app's** Git configuration. Replace every example value below with a value discovered or chosen above. Keep only the platforms requested.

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

Use `workspace` in place of `project` for a workspace. A target can specify its own project or workspace. For Catalyst, use `"platform": "catalyst"` and the scheme that supports that destination. If manual signing is already configured, set the target's `export_options` to its developer-supplied plist path. Enable `allow_provisioning_updates` only if the developer wants Xcode to manage provisioning during this release. Ensure each bundle uses the reserved build setting for its bundle version. Preserve existing bundle identifiers and production entitlements.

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
5. Confirm the install page, manifest, IPA, ZIP and diagnostics endpoint can be reached by a tester without Vercel team login. Administrator APIs have their own bearer authentication. Ask for the highest reserved or distributed integer build across both platforms and release channels. Use zero only for a new app. The kit's counter supports 1–9999; if the next suitable number exceeds that range, stop and agree on a compatible versioning policy before configuring the service.

After the developer confirms the destination and public access, run:

```sh
(cd "$KIT/site" && npm ci --ignore-scripts && npm test)
python3 "$KIT/tools/bootstrap-site.py" --origin "$ORIGIN" --project "$PROJECT" \
  --scope "$SCOPE" --seed "$LAST_BUILD" --deploy
curl -fsS "$ORIGIN/api/build-number"
```

The first deployment should show an empty installer and the counter should equal the seed. On an existing kit installation, read the current counter and release before deciding whether initialization is needed. If an empty site was deployed but initialization failed, correct the storage configuration, redeploy it if needed to pick up environment changes, and retry initialization without `--deploy`. Preserve the existing counter and receipts. See [the service guide](site/README.md) for individual endpoints.

## 5. Integrate crash collection in the app

Add `native/` as a **local Swift package**, link the `BetaDiagnostics` product to each selected app target, and import it in the app lifecycle. Vendor the package or pin the kit's location so other developers and CI can resolve the dependency. If the app is generated by XcodeGen, Tuist or another tool, add the dependency there. Use the complete [native integration example](native/README.md) for SwiftUI, UIKit or AppKit.

Configure the public HTTPS endpoint `$ORIGIN/api/diagnostics` and the running app's bundle identifier. Use a private Application Support directory per app. Enable the collector for the intended beta configuration. Explain diagnostic sharing to testers and restore their explicit preference at launch. Retain the collector, flush queued reports when the app becomes active, and clear the queue on opt-out. Confirm both enabled and disabled behavior locally. If the app is sandboxed on Mac, inspect its network-client entitlement before testing delivery. Preserve the app's privacy disclosures and explain the actual collection and retention policy to its owner. [Apple MetricKit](https://developer.apple.com/documentation/MetricKit)

Commit the adopting app's reviewed integration and dependency changes, verify the release checkout is clean, and record its SHA. Run its normal release checks. Keep release-specific local files under ignored paths.

## 6. Reserve, package, then publish

Use one release operator or CI concurrency group per install origin. Use one fresh release directory for a candidate and the **same reservation receipt** when retrying it. From the clean app checkout:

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

Write the developer-approved release notes to `$RUN/notes.txt`, one nonempty item per line. Inspect `$RUN/package/result.json`: check the bundle IDs, exported versions, shared build number, SHA-256 values, and Mac notarization. Confirm matching dSYMs and UUID maps exist for each app's own executable; set **Debug Information Format** to **DWARF with dSYM File** for Release if needed. Keep logs, archives, dSYMs and the reservation private. Ask the developer for input if signing, Keychain access, profile coverage or notarization fails. Use [the packaging guide](tools/PACKAGING.md) to diagnose the failing stage.

Prepare the installer locally first. Inspect its generated HTML, release metadata and (for iOS) the manifest in `$RUN/preview`. Use a new output directory for production:

```sh
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/preview"
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/production" \
  --project "$PROJECT" --scope "$SCOPE" --deploy
```

If publication is interrupted, read the live `/release.json` before retrying. Reuse the same signed files, build, source, notes and reservation; choose a fresh publishing output directory. If a newer build is live, leave it in place. If packaging failed, preserve the failed directory and Apple's submission ID. Inspect the notarization result before starting a replacement package. The release page is the update path for both platforms.

## 7. Verify the tester and developer experience

1. Read `$ORIGIN/release.json` and compare the build, source commit, version and artifact hashes with the packaging receipt. Open the public installer as a tester. Confirm the applicable platform links and release notes.
2. On a registered iPhone or iPad, have a tester open the site in Safari, install, launch, and report the displayed build. On a separate Mac, download the ZIP through the page, extract it, and verify Finder launches the signed, notarized app with Gatekeeper enabled. Record which platform checks a person actually completed.
3. In a disposable, opted-in beta test environment, follow the native guide's diagnostic acceptance check. Verify the sharing-off path too. Local test payloads demonstrate the transport. Verify OS-delivered crash reports separately on a supported real device or Mac; delivery can be delayed. Confirm a known app frame resolves with the matching build's symbol map.
4. Read private reports from the release machine. `OTA_BUILD_TOKEN` stays in the environment. Report IDs and report contents belong in private tooling.

```sh
export OTA_INSTALL_ORIGIN="$ORIGIN"
python3 "$KIT/tools/reports.py"
python3 "$KIT/tools/reports.py" "$BUILD"
# Use a unique prefix returned by the previous command.
python3 "$KIT/tools/reports.py" "$BUILD" "$REPORT_PREFIX"
```

A missing frame name calls for comparing the binary UUID in the report with the dSYM and the uploaded map. An empty inbox calls for checking consent, collector lifetime, the endpoint, the published build list, bundle IDs, HTTP receipt and OS delivery. Hand back the install URL, build, commit, evidence for each platform and outstanding human checks. Ongoing releases begin at step 6 with the same project, storage, and counter.
