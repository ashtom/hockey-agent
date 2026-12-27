# BetaDiagnostics

Add this directory as a local Swift package and import `BetaDiagnostics`. Requires Swift 6, iOS 15, macOS 12 or Mac Catalyst 15. It uses Apple's MetricKit diagnostic delivery on supported devices. Keep a strong reference to `MetricKitCollector` for the process lifetime.

## Configure and connect

Create a private app-specific Application Support subdirectory, using your bundle identifier. Pass the HTTPS diagnostics endpoint of your own deployed site. The client sends raw minimized MetricKit JSON to `/api/diagnostics` and accepts a successful HTTP response only with a matching `id` receipt (the SHA-256 of the exact request bytes). The server must allow the bundle identifier and published build number in the diagnostic metadata. A web-only deployment without a registered app build rejects reports.

```swift
import BetaDiagnostics
import Foundation

let directory = try FileManager.default.url(
    for: .applicationSupportDirectory, in: .userDomainMask,
    appropriateFor: nil, create: true
).appendingPathComponent("YourApp/BetaDiagnostics", isDirectory: true)
let configuration = try DiagnosticsClient.Configuration(
    endpoint: URL(string: "https://YOUR-DISTRIBUTION-SITE/api/diagnostics")!,
    bundleIdentifier: Bundle.main.bundleIdentifier!,
    directory: directory,
    developerEnabled: true
)
let diagnostics = DiagnosticsClient(configuration: configuration)
let collector = MetricKitCollector(client: diagnostics)
// Only restore true after the user explicitly accepted your diagnostic-sharing explanation.
try await diagnostics.setConsent(savedUserOptIn)
await collector.start()
await diagnostics.flush()
```

After an opt-in change, call `setConsent` and then `collector.start()` again when enabling, so a client launched without consent begins subscribing after the user opts in. Both developer enablement and user consent are required. Consent starts false in each client instance. The host owns the preference UI and persistence. Explain that reports include binary identifiers and stack addresses, timestamps and build identity, and that MetricKit can deliver stored reports covering time before this launch or consent change. Disabling consent deletes this queue. Call `collector.stop()` and `try await diagnostics.setConsent(false)` when the person withdraws consent. An HTTP request already sent cannot be recalled. Never put administrative upload/symbol/report credentials in an application.

SwiftUI apps retain the client and collector in their app-level model, initialize once, and call `flush()` when `scenePhase` becomes active. UIKit apps do the same from `application(_:didFinishLaunchingWithOptions:)` using a Task, and wake uploads from `sceneDidBecomeActive`. AppKit apps initialize from `applicationDidFinishLaunching` and wake from `applicationDidBecomeActive`. Catalyst follows UIKit. A networking monitor can call `flush()` when connectivity returns. These hooks do not require background entitlements. Awaiting `flush()` can take a network timeout, so never block launch or termination on it.

## Storage and delivery

Use one client per directory and never share it with extensions or another process. Reports are atomically saved in an excluded-from-backup private directory, permissions 0700 with 0600 files. iOS files additionally receive complete-until-first-unlock data protection. Host-app sandboxing, disk encryption and user access controls provide the remaining platform protection. Limits are 2 MiB per original report, 50 retained reports and 8 MiB total queue bytes. Oldest queued reports are evicted at the limit. The default minimized report contains no app account, project, session, user identifier, logs or attachments. `reportSummaries()` supplies build, report kinds, timestamp and terminal-delivery state for a local list. Exports from `exportReports(to:)` contain the same minimized JSON that uploads send. Successful/rejected reports remain locally within this retention window for an explicit `exportReports(to:)` share. Upload receipts prevent redelivery across launches and are excluded from exports.

All five original MetricKit kinds are supported: crash, hang, CPU exception, disk-write exception and app-launch diagnostics. The client minimizes metadata, retaining build/bundle identity, bounded OS/app versions and exception facts, duration/counter facts, and stack fields needed for symbolication. It does not intercept POSIX signals or Objective-C exceptions. MetricKit reports arrive after the crash, often on a later launch, under OS-controlled scheduling. Native macOS sandbox distribution requirements and MetricKit availability still apply. If the application's distribution cannot receive MetricKit, use an independently reviewed crash SDK rather than installing signal handlers in this package.

Uploads are serial and credential-free through an ephemeral URLSession. Redirects are refused. Receipt mismatches, network failures, 429 and server errors retain the report with persisted exponential backoff from one minute to one day. Retry occurs on the next host wake after the deadline, without an attempt limit for transient failures. Three unexpected contract responses stop retries. Explicit permanent rejections are marked terminal. A duplicate accepted report may be delivered again after a crash between server acceptance and receipt recording, so server content-digest deduplication remains necessary. Local collection/delivery is suppressed for original demo/UI-test/XCTest and compile-time isolated-test modes. Keep these default gates enabled in production. The queue is best effort and reports can be lost when disk storage fails, consent is withdrawn, or retention limits are reached.

## Verify

`swift test` runs synthetic, injected-transport tests for gating, minimized content, private file permissions, duplicate queueing, matching receipts, rejection, backoff, relaunch and queue limits. The shared `Tests/BetaDiagnosticsTests/Fixtures/diagnostics-receipt.json` is checked against both actual site handler acceptance branches by `node --test test/native-receipt.test.js` from the sibling site directory, and consumed by the Swift queue test. A wrong digest remains queued. These are smoke and functional checks. They do not prove a real OS crash was captured, uploaded or symbolicated.

For actual acceptance, use a consenting dedicated physical iPhone/iPad and separately distributed native Mac and Catalyst app. Launch without an attached debugger, cause a deliberate test crash only in a dedicated diagnostic build, relaunch and allow MetricKit delivery. Confirm the minimized report appears locally, the private server receipt succeeds, and a matching dSYM upload resolves the binary UUID/build. Remove the deliberate-crash trigger before distribution. Simulators and immediate relaunch are insufficient evidence of MetricKit delivery. This package has performed no live crash, report upload, signing or publishing.

## Optional original local capture

To retain the original app's full-payload debugging/export capability, obtain a second explicit user consent explaining that complete system diagnostics can contain additional identifying information. After normal diagnostic consent is enabled, call `setFullLocalCaptureConsent(true)`. The default is false and the host restores the user's choice on each launch. Full bytes from `MXDiagnosticPayload.jsonRepresentation()` are stored exactly in the private `originals/` subdirectory, with their own 50-report / 8-MiB retention bound. They are never uploaded by this client. Each original input remains bounded at 2 MiB. `exportOriginalReports(to:)` requires this separate consent. Ask the user before sharing that export. `purgeOriginalReports()` deletes retained originals, and disabling either consent purges them automatically. Keep original capture disabled when only minimized remote diagnosis is desired.

The local report CLI supplied with the kit can read and search exported diagnostic JSON. Exporting an original report is the explicit step that releases it from this private retention boundary. Exported copies are under the recipient's control and are not deleted by later consent withdrawal.

## Toolchain and notices

This package declares Swift tools 6.0 and its supported Apple platform minima in `Package.swift`. It adds no external Swift dependency. Keep the host application's SDK and resolved packages intact, validate with its selected toolchain, and carry the kit MIT notice into the distributed app's resources as described in [setup](../SETUP.md#carry-licenses-into-the-distributed-product). See [dependency maintenance](../tools/DEPENDENCIES.md) and [third-party notices](../THIRD_PARTY_NOTICES.md).
