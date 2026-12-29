# Install and Update a Mac Beta

A tester downloads the first signed ZIP from the install site. Confirmed unsandboxed products can offer to move themselves to Applications. Other products use a manual Finder move. Sparkle handles subsequent downloads and asks before restarting. For an older build without Sparkle, the tester installs the first updater-enabled release from the site once.

## 1. Set Up First Launch

For a sandboxed Mac app, the tester moves the extracted app into Applications in Finder. Start the updater when the first scene becomes active. Only integrate the [Applications installer](../mac-install/README.md) when discovery or the signed build confirms the app is unsandboxed. In that case, run the move check before creating editable documents and keep the installer alive for the process.

## 2. Add the Updater to the Mac Product

Use the adopting app's project generator if it has one. The kit supports the same native plug-in for AppKit, SwiftUI macOS, and Mac Catalyst. The kit's standard Mac install path requires macOS 13 or later. Read the app's existing deployment targets first. If the selected integration would require raising one, show the affected devices and ask that compatibility decision on its own before changing it.

1. Inspect the existing Sparkle package declaration and effective version. Keep a compatible version already used by the app after the bridge, signature, and restart tests pass. For a first integration, add the official Sparkle package with a compatible 2.x requirement starting at the tested 2.10.1 API baseline. Preserve an existing compatible newer version when adapting this example. Record and review any required compatibility change before applying it. Add a **macOS Bundle** target named `HockeyUpdater` to the project. Give it a unique identifier derived from the app's Mac bundle identifier and the same developer team. Include only [HockeyUpdaterHost.swift](AppKit/HockeyUpdaterHost.swift) in this target, link the Sparkle product, and ensure the framework is embedded in the bundle exactly once.
2. Set `NSPrincipalClass` to `HockeyUpdaterHost`, `SKIP_INSTALL = YES`, and `LD_RUNPATH_SEARCH_PATHS = $(inherited) @loader_path/../Frameworks` on the bundle. Configure its hardened runtime, signing, and deployment target to match the distributed Mac app.
3. Add a target dependency and a **Copy Files → PlugIns** phase with **Code Sign On Copy** to the host app. For a shared iOS/Catalyst target, apply the Mac platform filter to the dependency and embedding. Add the two Swift files in [Host](Host) to the host app target. Confirm the finished Mac app contains `Contents/PlugIns/HockeyUpdater.bundle/Contents/Frameworks/Sparkle.framework`. Confirm a device IPA contains neither the plug-in nor Sparkle. [Sparkle's Catalyst integration](https://sparkle-project.org/documentation/programmatic-setup/#create-an-updater-in-mac-catalyst)
4. The following XcodeGen fragment shows a shared iOS/Catalyst host. For a native macOS host, **omit the `platformFilter` line**. In the shared-target form XcodeGen maps it to Mac Catalyst, which would skip the copy phase in a native Mac target. Replace the build setting names with the adopting project's actual settings. Set the example Sparkle version to the compatible version confirmed in step 1.

```yaml
packages:
  Sparkle:
    url: https://github.com/sparkle-project/Sparkle
    from: 2.10.1
targets:
  HockeyUpdater:
    type: bundle
    platform: macOS
    deploymentTarget: "13.0"
    sources: [AppKitUpdater]
    dependencies:
      - package: Sparkle
    settings:
      PRODUCT_BUNDLE_IDENTIFIER: $(APP_MAC_BUNDLE_ID).updater
      GENERATE_INFOPLIST_FILE: YES
      INFOPLIST_KEY_NSPrincipalClass: HockeyUpdaterHost
      LD_RUNPATH_SEARCH_PATHS: "$(inherited) @loader_path/../Frameworks"
      SKIP_INSTALL: YES
  # Merge this dependency into the app's existing entry.
  YourApp:
    dependencies:
      - target: HockeyUpdater
        link: false
        platformFilter: macOS
        embed: true
        codeSign: true
        copy:
          destination: plugins
```

## 3. Configure the Feed and Keys

Inspect the app's dependencies, Info.plist, previous signed releases, and existing release configuration to determine whether it already ships Sparkle. Preserve its trusted public key, Keychain account, feed URL, and signing lineage for its installed base. Ask about an existing installation only when those sources leave its identity or update path unresolved. Moving an existing feed or rotating a signing key requires a migration release that existing installations can authenticate. Verify the migration from a previously shipped build. For a new integration, reuse an established signing alias when configured, otherwise use Sparkle's default account alias. If multiple existing identities leave the correct alias ambiguous, present that single choice with the supporting evidence. Locate `bin/generate_keys` and `bin/sign_update` in the matching official Sparkle distribution. Run the following on the authorized signing Mac. The private key belongs in its Keychain and the developer's backup process. [Sparkle setup and key management](https://sparkle-project.org/documentation/)

```sh
"$SPARKLE_BIN/generate_keys" --account "$SPARKLE_ACCOUNT"
"$SPARKLE_BIN/generate_keys" --account "$SPARKLE_ACCOUNT" -p
```

In the **main Mac application's** Info.plist, set the following values for the direct distribution build. Expand and inspect these fields in the exported app. Reuse the production origin already recorded for the selected app family. If it is missing, resolve that hosting destination before setting the feed.

| Key | Value |
|---|---|
| SUFeedURL | `$(BETA_ORIGIN)/appcast.xml` |
| SUPublicEDKey | Public key printed by the tool |
| SUEnableAutomaticChecks | Boolean YES |
| SUAllowsAutomaticUpdates | Boolean NO, so the tester chooses when to install |
| SUVerifyUpdateBeforeExtraction | Boolean YES |

For a sandboxed Mac app, enable `SUEnableInstallerLauncherService` and add the two bundle-ID-scoped Mach lookup exceptions specified by Sparkle. Enable the downloader service when the app lacks outgoing network access. Apply the entitlements to the signed Mac product. The package and crash upload paths need their own appropriate permissions. [Sparkle sandbox configuration](https://sparkle-project.org/documentation/sandboxing/)

Set top-level `install_origin` in the local packaging config. Under the Mac target add `"sparkle": {"sign_update": "<path to official executable>", "keychain_account": "<confirmed or default alias>", "public_ed_key": "<public key>"}`. Keep this target configuration in place on subsequent builds. The packager signs the final stapled ZIP, checks it with the key embedded in the app, and records the signature and feed URL. The publisher verifies it again and serves the matching appcast. [Packaging details](../tools/PACKAGING.md)

## 4. Wire Foreground Checks, the Menu, and Safe Restarts

Create one `HockeyMacUpdates` at app scope. Implement the lifecycle callbacks against the adopting app's actual lifecycle, stores, and windows.

- `isBetaSession` returns true for a production direct-distribution launch. Exclude the app's demo, UI test, and fixture launch modes.
- `prepare` walks all active windows, commits recoverable edits, finishes pending writes, and waits for completion. Return an actionable reason when saving fails or a flow cannot be safely resumed. Make this callback idempotent.
- `blocker` synchronously rechecks for unsaved documents, visible editors, destructive sheets, active operations, or writes across all windows, including work begun after the first callback. Return nil when it is safe to quit.

SwiftUI apps can use the provided [cross-window coordinator](Host/HockeyRestartProtection.swift). Apply `hockeyUpdateRestartProtection(unsaved:busy:)` to each editor, `hockeyUpdateRestartBarrier` to an editor with an asynchronous save check, and `hockeyUpdateRestartSheet()` to dismissible sheets. These modifiers are available only on macOS and Mac Catalyst. In a shared iOS/Catalyst target, guard each call with `#if os(macOS) || targetEnvironment(macCatalyst)`. For example, an editor’s shared body can apply protection as follows.

```swift
var body: some View {
    #if os(macOS) || targetEnvironment(macCatalyst)
    editor.hockeyUpdateRestartProtection(unsaved: hasUnsavedChanges, busy: hasPendingWrites)
    #else
    editor
    #endif
}
```

The coordinator keeps covered editors registered and refuses new work or presentations that arrive during a flush. For AppKit, register a retained `HockeyRestartProtection.Editor` per open document and update its state from your document controller. The app supplies its own pending-work and durable-write implementations in place of the model methods below.

```swift
#if os(macOS) || targetEnvironment(macCatalyst)
let safety = HockeyRestartProtection.shared
let updates = HockeyMacUpdates(
    isBetaSession: { appModel.isDirectBetaLaunch },
    prepare: { (await safety.prepare { await appModel.flushAllPendingWrites() }).message },
    initialBlocker: { safety.initialBlocker() },
    blocker: { safety.finalBlocker(pendingWork: appModel.hasPendingWrites) }
)
#endif
```

Guard updater declarations and calls in shared targets with the same platform condition. Call `updates.start()` after the first active scene’s installation check when that integration is eligible, or directly on first activation when using manual installation. Connect a **Check for Updates…** menu item or Settings action to `updates.checkForUpdates()` for both AppKit and Catalyst. A false result should show a check-failed message and a link to the install site. Sparkle controls scheduled checks, release notes, download progress, installation consent, and relaunch. The native host waits for modal teardown, rechecks the host's blocker, and explains any refused restart. Keep the updater out of App Store builds.

## 5. Verify an Upgrade

Build and publish successive test builds N and N+1 with the same app identity, updater key, and stable feed. On a dedicated test Mac, install N from its downloaded ZIP, then verify the app launches from Applications. If the product includes LetsMove, also exercise Move & Reopen, decline, and suppression on fresh installs. Open an unsaved editor in N, check for updates, and try to install N+1. Verify work is saved or the app explains the refusal. With that work resolved, retry and confirm the relaunched process reports build N+1 at the installed path with the document intact. Exercise a scheduled check and a manual check. Repeat on each distributed architecture and app variant; record the exact builds and outcome.

For an automated local smoke check, compile both Swift files in `Host/` and `Tests/Probe.swift` together with `xcrun --sdk macosx swiftc`. Run the resulting executable with the absolute path of the embedded `HockeyUpdater.bundle` in a disposable build. It loads the real plug-in, checks its Objective-C selectors, and exercises the app's restart callback contract without installing an update.

## Dependency Maintenance

The example uses a compatible Sparkle 2.x requirement starting at 2.10.1. The resolver can select newer compatible releases. Preserve an adopting app’s established package requirements and update signing lineage. This kit carries no package lock or resolved-file requirement. Pair an upstream update with the matching official signer, bridge/restart tests, and signed update acceptance while retaining key continuity. The [third-party notices](../README.md#license-and-dependencies) record the sources of the included license texts; their historical versions do not fix the version selected by a consumer’s package manager.
