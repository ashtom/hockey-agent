# iOS Beta Update Prompts

Add this local Swift package to the iOS app and link `BetaUpdates`. It uses the install site's public `release.json`. Mac and Catalyst apps use Sparkle instead. No administrator token belongs in the app.

Create one `BetaUpdateRepository` and one `BetaUpdatePresentationSession` for the process. Use the configured HTTPS install origin, actual bundle identifier, and installed `CFBundleVersion`. An absent origin should disable beta update checks in developer, demo, and test builds. Create a separate `BetaUpdateController` for each window and retain it with `@StateObject`. Share the repository and presentation session across those controllers.

```swift
import BetaUpdates
import SwiftUI

@MainActor struct UpdateRoot: View {
    @StateObject private var updates: BetaUpdateController
    @State private var updateCheck: Task<Void, Never>?

    init(repository: BetaUpdateRepository, session: BetaUpdatePresentationSession,
         installedBuild: String) {
        _updates = StateObject(wrappedValue: BetaUpdateController(
            repository: repository, session: session, installedBuild: installedBuild))
    }

    var body: some View {
        NavigationView {
            Button("Check for Updates") {
                guard updateCheck == nil else { return }
                updateCheck = Task {
                    defer { updateCheck = nil }
                    guard !Task.isCancelled else { return }
                    await updates.checkManually()
                }
            }
            .disabled(updateCheck != nil)
        }
        .modifier(BetaUpdatePrompt(controller: updates, appName: "Your App"))
        .onDisappear { updateCheck?.cancel() }
    }
}
```

Initialize the repository with `try BetaUpdateRepository(origin: installOrigin, bundleID: bundleIdentifier)`. Handle configuration errors at the app's integration boundary. Keep the shared session alive for the process lifetime. The modifier owns foreground observation and cancels that observation when the window becomes inactive. The manual button stays disabled while its task is active. Disappearance cancels the task and retains its handle until completion. If the view returns quickly, the button becomes available when that task finishes.

Automatic checks cache validated metadata for an hour and coalesce concurrent requests. While active, a window checks again hourly. The ephemeral HTTP client sends no account credential or cookie, requests only the canonical HTTPS `release.json`, refuses redirects, has a ten-second timeout, and stops after 16 KiB. It validates bundle identity, numeric build, minimum OS, and a same-origin `manifest-<16 hex>.plist` filename. A Mac-only release is never offered to iOS. Display version is optional.

Automatic checks offer each build once per process across all windows. Cancel, installer return, and a dismissed alert do not repeat that automatic offer. Manual checks can offer the same build again. A later build remains eligible. A waiting window rechecks the latest saved release after acquiring presentation, so a newer manual check supersedes an older buffered offer. Relaunching starts a new presentation session.

Manual checks always request fresh metadata and show current-version or failure feedback. A failed manual request retains any previously validated release but does not claim that the app is current. Update opens `itms-services` with the verified same-origin manifest and falls back to the HTTPS download page if iOS refuses the install URL. Registered-device Ad Hoc eligibility is enforced by Apple's signing profiles. Public metadata alone cannot verify successful device installation.

Run `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer swift test --package-path ios-updates`. The repository and presentation policy tests run on macOS without a simulator. The SwiftUI modifier is iOS-only and is also typechecked against the actual iPhoneOS SDK during validation. No UI test or real installer request is required by these tests.

## Toolchain and Notices

`Package.swift` requires Swift tools 6.0 and declares the package platform minima. There is no external package dependency. Preserve the adopting app's SDK and existing dependency workflow. Retain the kit MIT notice with copied code and in the final app resources, following [setup](../SETUP.md#carry-licenses-into-the-distributed-product). See [dependency maintenance](../tools/DEPENDENCIES.md) and [third-party notices](../README.md#license-and-dependencies).
