# Move to Applications

`BetaMacInstall` packages the original app's AppKit installation path with LetsMove. SwiftPM uses a compatible 2.x requirement starting at 2.2.0 and can select newer compatible releases. It requires macOS 13 because the supported upstream API requires macOS 13.

## Check the Distribution Product First

Read `app_sandbox` for the selected app in the Mac archive configuration. This applies to both native macOS and Mac Catalyst. Choose the first-install path before adding any Swift packages.

| Discovery result | First install |
| --- | --- |
| `enabled` | Testers extract the ZIP, drag the app to Applications in Finder, and launch it there. Skip the installer integration below. |
| `disabled` | Integrate the first-launch move offer for this product. |
| `unknown` or missing | Use the Finder instructions. You can enable the move offer if the signed distribution app confirms it is unsandboxed. |

For a signed build, use the exported app for the same target, configuration, and signing settings. The packaging receipt’s `signing_evidence` records entitlements by bundle ID and architecture. Use the entries for the **main app**. To inspect the app directly, run `codesign --verify --strict --all-architectures "$APP"`, then `codesign --display --architecture "$ARCH" --entitlements - --xml "$APP"` for each shipping architecture. A true `com.apple.security.app-sandbox` on any slice selects Finder installation even if the build setting says otherwise. Confirm unsandboxed status only when the verified entitlements for every slice omit the key or set it to false. Use Finder if the build is stale or the signature or entitlements cannot be verified.

When updating a project that already uses LetsMove, remove the first-launch call, installer source files, and `BetaMacInstall` or direct LetsMove linkage from targets using Finder installation. Remove the dedicated Catalyst installation host and bridge from those targets, too. If the installer shares an AppKit host with Sparkle, keep the host and its updater code. Delete a project-wide package reference only after checking that no other target uses it. If sandboxed and unsandboxed configurations share one target that always links the same packages, use Finder for both.

## Native AppKit or SwiftUI Mac

Retain a `MoveToApplications` instance in the app delegate or app-level model. After the first genuine active scene, call `installation.checkOnce(developerEnabled: true, beginRelocation: appModel.beginRelocation, endRelocation: appModel.endRelocation)`. The wrapper defers to the next main-queue turn so no modal alert begins inside a SwiftUI update. Production admission rejects Debug, debugger-attached launches, XCTest, previews, and the generic `--demo`, `--uitesting`, and `--test` launch prefixes; supply your own `harnessPrefixes` for additional demo/fixture modes. Call early at launch, before presenting editable work. The upstream library terminates the original process directly during a successful move or existing-running-copy handoff; it does not call your normal termination delegate.

LetsMove chooses an existing writable user Applications folder containing apps, otherwise writable `/Applications`. It offers its original Move & Reopen / Don't Move alert and persists its original “Don’t ask again” choice in app defaults. An already-running destination is activated. Otherwise an existing destination is trashed before copying, and the original copy is removed when possible. A translocated or read-only original may remain. Disk-image launches retain the upstream delayed ejection behavior. The library's relaunch helper waits for the old PID to exit, removes quarantine from the copied bundle, and opens it. These behaviors are inherited from the upstream library.

The wrapper mirrors the upstream preferred-folder selection and verifies valid signed source/nested code and the existing destination copy only in that chosen folder. An unavailable writable folder produces manual Finder installation guidance. An existing copy must have the same bundle identifier and signing team. An unrelated or unsigned copy is refused before upstream activation or replacement. These are preflight checks; upstream replacement and relaunch retain their own filesystem semantics and are not an atomic transactional upgrade. Its error alert is retained. It has no authorization/elevation helper and requires a writable destination. If the runtime check encounters a sandbox, it directs the tester to Finder.

## Catalyst

AppKit and LetsMove belong to a separate native **macOS bundle target**, as in the original app. Link `BetaMacInstall` only to that native target. Copy `Integration/InstallationHost.swift` there and set `NSPrincipalClass` to `InstallationHost`. Embed and code-sign `YourInstallationHost.bundle` into the Catalyst app's `Contents/PlugIns` using a Copy Files phase limited to Mac Catalyst. If your app already has an AppKit host bundle, add the selector to that existing host instead.

Copy `Integration/CatalystInstallationBridge.swift` into the Catalyst target. On the first active scene call `CatalystInstallationBridge.checkOnce(hostBundleName: "YourInstallationHost", developerEnabled: true, beginRelocation: appModel.beginRelocation, endRelocation: appModel.endRelocation)`. The bridge loads the signed embedded bundle once and invokes its Objective-C selector. iPhone/iPad builds exclude the bridge. Do not link AppKit or LetsMove into the Catalyst application target. The original bundle-load bridge pattern is preserved. Match the host bundle's signing team and runtime settings to the containing app. The bridge passes these same live callbacks into the native host through Objective-C selectors. `beginRelocation` must return false while any window has unsaved changes or any write is pending, and must prevent new edits/writes while the modal installer runs. `endRelocation` releases that barrier if the installer returns after decline or failure. Implement both against your actual application model.

## Verification

`swift test` runs only temporary-fixture preflight tests, including absent destination, compatible destination, unrelated destination preservation, unsigned source refusal, and Debug admission. No test invokes the GUI, authorization, copy to a real Applications folder, process exit, quarantine handling, or relaunch.

Before shipping, manually validate a dedicated signed Release app copied to Downloads and to a disk image. Check consent, decline, suppression, restart persistence, writable user Applications, existing-running compatible copy, mismatched destination refusal, denied filesystem access, and actual verified relaunch in the destination. Repeat native Mac and Catalyst. Leave the user's real installed application and settings untouched. This kit has compiled and tested the wrapper; those live install paths remain unverified.

## Dependency Resolution

The package uses SwiftPM’s normal compatible requirement, `.package(url: "https://github.com/pointum/LetsMove.git", from: "2.2.0")`. Official stable 2.x tags use names such as `2.2.0`, without a leading `v`; older 1.x tags include `v`. SwiftPM resolves the stable 2.x tags normally. The kit carries no `Package.resolved`. Resolve and test in a disposable copy when validating the kit, so generated resolution files remain outside its sources. Preserve an adopting app’s existing dependency-management choices. After an upstream update, rerun the wrapper tests, inspect any behavior changes, and verify the actual move/relaunch experience.
