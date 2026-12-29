# Set Up Beta Distribution and Crash Collection

Open your app checkout in your coding agent and paste this prompt.

```text
Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app.
Detect its existing platforms, confirm scope one question at a time,
set up beta distribution and crash collection, and ship the first beta on Vercel.
```

## Golden Path

Work from the developer’s app checkout. On first setup, detect the platforms, confirm the selection, then configure signing, distribution, and diagnostics for those products. On subsequent releases, reuse the saved configuration and start at step 6. If a Mac target already uses LetsMove and its sandbox status has never been checked or has changed, repeat the Mac discovery and integration steps before packaging.

Ask **one question at a time**. Check the project and previous release records first. When a decision or login is needed, explain what you found, recommend an action, and wait for the answer. Reuse approval the developer has already given.

## 1. Locate the App and Kit

Use a local HockeyAgent checkout or clone it with `gh repo clone ashtom/hockey-agent`. If the developer linked a specific revision of this guide, use that revision. Set the two paths in your shell.

```sh
KIT=/path/to/hockey-agent
APP=/path/to/the/app
```

Read the app’s release instructions, existing `beta.local.json`, Vercel linkage, and previous release receipts. Record the kit commit and chosen products in the app’s private release record. Keep credentials, report bodies, and device identifiers private.

## 2. Detect Platforms and Confirm Scope

Use a Mac with full Xcode, Git, Python 3.11+, and the Node runtime in `site/package.json`. Check `xcodebuild -version`, `python3 --version`, and `node --version`. For a Mac distribution, check `xcrun --find notarytool`. If Command Line Tools is selected, set `DEVELOPER_DIR` to the app’s Xcode installation.

```sh
python3 "$KIT/tools/discover.py" "$APP" --detect-platforms
```

Read `classification`, `detected_platforms`, and the candidates in `containers[].schemes[]`. “Designed for iPad” on Apple silicon uses iOS delivery. If discovery is inconclusive, inspect the reported project, generator, and archive scheme before asking. For multiple app families, ask which family to configure first. One Vercel site serves a family with at most one iOS product and one Mac product.

If scope is still open, ask **“I found iOS and Mac Catalyst in the Journal scheme. Use both for this beta, or change the selection?”** For a single-platform app, offer that platform and let the developer expand. Wait for confirmation before creating targets, signing configuration, or hosting.

For each selected product, set `CONTAINER`, `SCHEME`, and `ARCHIVE_CONFIG` from its workspace or project and archive action. Inspect its effective settings. Substitute `macos` or `catalyst` for a Mac build.

```sh
python3 "$KIT/tools/discover.py" "$CONTAINER" --scheme "$SCHEME" --platform ios --configuration "$ARCHIVE_CONFIG"
```

Check bundle IDs, version, team, signing style, Info.plist, and entitlements for the app and its signed extensions. Inspect the scheme for embedded targets missing from the command output. Make lasting changes in the generator source for generated projects. If the team remains unknown, ask the developer to select it in Xcode’s **Signing & Capabilities** and rerun discovery.

- **iOS and iPadOS.** Verify that profiles cover the app, its extensions, and the intended registered devices. Reuse the project’s automatic signing or its manual Release Testing / Ad Hoc export options with per-bundle mappings. Ask about registration only for missing devices. [Apple’s provisioning guide](https://developer.apple.com/help/account/provisioning-profiles/create-an-ad-hoc-provisioning-profile/)
- **Mac and Catalyst.** Check the configured Developer ID Application identity, capability profiles, hardened runtime, and notarization settings. If the Keychain profile is unknown, ask which alias to use. For missing credentials, have the developer run `xcrun notarytool store-credentials` interactively. Store only its alias in local configuration. [Apple’s notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## 3. Configure the Selected Targets

Create or update `beta.local.json` in the app checkout. Use paths relative to that file. Ignore the local configuration, private export plists, secrets, and build artifacts in the app’s Git repository. This example shows separate iOS and native Mac products. Use your app’s own paths and schemes.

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

Use `workspace` for a workspace. Individual targets can also specify a container. Set `platform` to `catalyst` for Mac Catalyst. Set `configuration` if the scheme archives with something other than `Release`. For manual signing, set `export_options` to the app’s export plist. Enable `allow_provisioning_updates` when Xcode is authorized to manage provisioning for this release.

Configure bundle versions to use the reserved build number. For a new integration, add `BetaSourceCommit = $(BETA_SOURCE_COMMIT)` as an Info.plist string and set `source_commit_key` to `BetaSourceCommit`. For an existing signed provenance field, configure its actual name. The packager reads the commit back from the signed app. Preserve bundle identifiers and production entitlements.

Run a plan against the app’s current commit. Build 1 is a placeholder for this dry run. Verify the schemes, destinations, and archive paths before reserving a build.

```sh
cd "$APP"
SOURCE=$(git rev-parse HEAD)
python3 "$KIT/tools/package.py" --config beta.local.json --source-commit "$SOURCE" \
  --build-number 1 --output artifacts/beta-plan --dry-run
```

## 4. Set Up the Install Site on Vercel

Verify the team, project, and stable HTTPS origin against `.vercel/project.json`, trusted receipts, and the live site. Set `PROJECT`, `SCOPE`, and `ORIGIN` to those values. For an existing site, read its live release and counter before changing configuration.

1. Check the account with `npx --yes vercel whoami`. If login is required, ask the developer to sign in. For new setup, link the selected project with `npx --yes vercel link --cwd "$KIT/site"`. Select **Other** as the framework preset and confirm the production domain. Use CLI deployments for this site. An automatic Git deployment of the empty template can replace a published installer.
2. Connect a **private Vercel Blob** store to Production. The server uses `BLOB_READ_WRITE_TOKEN` to store reports, symbol maps, counters, and history. If the developer must link the store, ask for that action. [Vercel Blob](https://vercel.com/docs/vercel-blob/security)
3. Set `APP_BUNDLE_IDS` and `APP_BINARY_NAMES` from the selected apps and signed extensions. Keep entries that earlier releases still need.
4. Load `OTA_BUILD_TOKEN` from the developer’s secret manager and configure it as a sensitive Production variable. If missing, have the developer create and store a high-entropy token. It authorizes build reservations, release registration, private uploads, and report access. Keep it out of chat and app bundles. Deploy after environment changes. [Vercel environment configuration](https://vercel.com/docs/environment-variables/managing-environment-variables)
5. For a new counter, set `LAST_BUILD` to the highest integer already reserved or distributed across platforms and channels. Use 0 for a confirmed new app. Ask for the missing history if release records are incomplete. The counter supports builds 1–9999.
6. Anyone with the install URL can download the binaries. Confirm that the tester routes allow anonymous access. If the request or release instructions have not already authorized public distribution, explain the audience and ask before deploying.

For the first deployment, install the site dependencies, run its tests, and initialize the counter.

```sh
(cd "$KIT/site" && npm install --ignore-scripts --package-lock=false && npm test)
python3 "$KIT/tools/bootstrap-site.py" --origin "$ORIGIN" --project "$PROJECT" \
  --scope "$SCOPE" --seed "$LAST_BUILD" --deploy
curl -fsS "$ORIGIN/api/build-number"
```

Verify that the installer is empty and the counter matches the seed. If the template deployed but initialization failed, correct the storage configuration, redeploy if needed for environment changes, and retry initialization without `--deploy`. Preserve the existing counter and receipts. [Service endpoints](site/README.md)

## 5. Integrate the App

Integrate only the confirmed targets in `beta.local.json`, obtaining developer confirmation and updating the configuration before expanding that selection.

- **First Mac install.** Read `app_sandbox` for the selected app target. Only `disabled` qualifies for LetsMove. For `enabled`, use the notarized ZIP and Finder. For `unknown` or a missing result, use the same manual install unless you can confirm the signed app is unsandboxed. Check existing integrations for installer code to remove. [Mac installer guide](mac-install/README.md#check-the-distribution-product-first)
- **Mac updates.** Integrate Sparkle for sandboxed and unsandboxed releases. Reuse compatible updater code and the existing update signing key. Wire the native updater plug-in, scheduled and manual checks, signed feed, and restart protection for unsaved work. Use the stable install origin and identify the installed build existing testers will upgrade from. [Mac updater guide](mac-updates/README.md)
- **iOS and iPadOS.** Wire foreground update offers and a manual **Check for Updates** action to the same origin. Check current build, newer build, unsupported OS, and failed network paths. [iOS update integration](ios-updates/README.md)
- **Diagnostics on each selected platform.** Link the local `BetaDiagnostics` package from `native/` and retain its collector in the app lifecycle. Use a package path that resolves in CI. Configure `$ORIGIN/api/diagnostics`, the running bundle ID, and a private Application Support directory. Explain collection and retention to testers, restore their sharing preference at launch, flush when active, and purge the queue on opt-out. Wire local report browsing and export. Keeping original MetricKit reports requires separate local consent and purge controls. Upload only minimized reports. Check the network-client entitlement on sandboxed Macs. [Native integration and consent handling](native/README.md)

Add applicable license texts to shipping targets before signing. Run the app’s release checks, commit the integration, and record the clean checkout’s SHA. [Carry licenses into the distributed product](#carry-licenses-into-the-distributed-product)

## 6. Reserve, Package, and Publish

In the `publication` object of `beta.local.json`, set `origin`, `project`, and `scope`. Set `notes` to a release notes file or use `source_tree` for Git-derived notes. Review the notes against the changes since the last published build. To import older releases, set `history`. [Publication configuration and recovery](tools/PACKAGING.md#complete-release-command) For Mac, set the same `install_origin` and configure the target’s `sparkle` signer. Check requirements for the app’s extensions, signing profiles, and CloudKit containers.

Use the bundled install page. It takes the app name from the signed build. If the project has suitable artwork, set `publication.icon` to the app’s PNG for the header and browser icons. Use `maskable_icon` and `pinned_tab_icon` when the app provides those variants. Preview the prepared page at phone and desktop widths in light and dark mode. Check the header, install buttons for the selected platforms, and release notes.

```sh
cd "$APP"
SOURCE=$(git rev-parse HEAD)
RUN="$APP/artifacts/beta-$(date -u +%Y%m%dT%H%M%SZ)"
python3 "$KIT/tools/release.py" --config beta.local.json --source-commit "$SOURCE" --output "$RUN" --dry-run
python3 "$KIT/tools/release.py" --config beta.local.json --source-commit "$SOURCE" --output "$RUN"
```

The second command reserves the shared build number, packages the selected products, publishes the site, verifies its public entry points, and uploads private symbols. Save the release directory. After an interruption, add `--resume` with the same config, source, and output. For a page-only refresh, pass the existing packaging receipt to `publish.py`. If the receipt is missing, use the [artifact importer](tools/import_artifacts.py) with the signed files and trusted release metadata.

### Split Packaging and Publication

If separate jobs package and publish, serialize releases per install origin. Use one fresh release directory per candidate and reuse its reservation receipt on retries.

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

Inspect `$RUN/package/result.json` for bundle IDs, versions, build, artifact hashes, and Mac notarization. Verify dSYMs and UUID maps for each app executable. Enable **DWARF with dSYM File** in the archive configuration if needed. Keep archives, symbols, logs, and the reservation private. For interrupted notarization, check the saved Apple submission ID before starting another request.

Put one release note per line in `$RUN/notes.txt`. Prepare a preview, inspect its installer, release metadata, and iOS manifest if present, then deploy to a new output directory. Pass the same artwork options to both commands when the app provides icons.

```sh
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/preview"
python3 "$KIT/tools/publish.py" --result "$RUN/package/result.json" \
  --origin "$ORIGIN" --notes "$RUN/notes.txt" --output "$RUN/production" \
  --project "$PROJECT" --scope "$SCOPE" --deploy
```

After a failed publication, read the live `/release.json`. Keep a newer live build in place. Otherwise retry with the same signed files, build, source, notes, and reservation in a fresh publication directory.

## 7. Check the Release

1. Compare the build, commit, version, and artifact hashes in `$ORIGIN/release.json` with the packaging receipt. Open the public installer and check the selected platform links and release notes.
2. **iOS:** On a registered device, install through Safari and read the running build number. Check foreground and manual update offers, the OS install prompt, and website fallback.
3. **Mac:** On a separate test Mac with Gatekeeper enabled, open the public installer in a browser, download its current Mac ZIP, and extract the app. For manual installation, drag the app to Applications and open it there. Exercise the first-launch move offer only for products that include LetsMove. Upgrade from N to N+1 with Sparkle. Check scheduled and manual updates, restart refusal while work is unsaved, and saved edits after relaunch.
4. With a disposable opted-in beta, verify delivery of an OS-generated diagnostic and resolve a known app frame using the build’s symbols. Check opt-out too. Record fixture results separately from actual OS delivery, which can be delayed.
5. Read private reports from the release machine with `OTA_BUILD_TOKEN` in its environment. Set `BUILD` to the published build number and use a unique report prefix from the listing.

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

For missing frames, compare the report’s binary UUID with the dSYM and uploaded symbol map. For an empty inbox, check consent, collector lifetime, OS delivery, endpoint, published build, bundle ID, and HTTP receipt. Give the developer the install URL, build, commit, platform checks completed, and anything still awaiting a tester. [Feature checklist](FEATURES.md)

## Carry Licenses into the Distributed Product

Add the kit’s [MIT license](LICENSE) to the app’s resource phase as `HockeyAgent-LICENSE.txt`. For Sparkle, include the complete license from the resolved release as `Sparkle-LICENSE.txt`, including its bundled third-party notices. For LetsMove, see the [Mac notices](third-party/mac/README.md). Declare resources in the project generator if the app uses one.

Check the exported IPA or Mac ZIP. Compare the notices in the shipping app with the source files. Look in `Contents/Resources` on Mac and at the app bundle root on iOS. If a notice is missing, fix the resource inputs, rebuild, and sign again.

Keep the kit license with copied site and tool sources. Refresh the [site notices](third-party/site/README.md) from the dependencies actually distributed. [Third-party projects and licenses](README.md#license-and-dependencies) · [Dependency setup](tools/DEPENDENCIES.md)
