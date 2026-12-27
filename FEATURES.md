# Distribution and diagnostics coverage

Use this checklist when adopting the kit. Each row describes a user-visible capability of the original distribution system and where the adopting agent wires it. The final column is the evidence to collect on the adopting app.

| Workflow | Implementation | Acceptance evidence |
|---|---|---|
| Discover signing and project configuration | [Setup](SETUP.md), [discovery](tools/discover.py) | Effective Release schemes, destinations, capability entitlements and team selected by the developer. Keep credentials and device IDs private. |
| Reserve a common build and recover failures | [Reservation](tools/reserve.py), [release command](tools/release.py), [packaging](tools/PACKAGING.md) | Concurrent reservations receive unique integers. A retried request after a lost response returns the same integer. A source change requires a new release. |
| Package iOS and its embedded products | [Packager](tools/package.py) | Verify the signed device IPA, bundle IDs, versions, device coverage, extensions, capability profiles and dSYMs for the chosen app. |
| Package native Mac and Catalyst | [Mac audit](tools/mac_audit.py), [notarization](tools/notarization.py) | Verify Developer ID, hardened runtime, signed entitlements, profiles and architecture slices. Validate the ticket and Gatekeeper against the app re-extracted from the ZIP. Resume using the saved submission ID. |
| First Mac installation | [Applications installer](mac-install/README.md) | Launch from Downloads or disk image. Exercise consent, decline, suppression, an already-running copy, blocked destination, sandbox Finder guidance and the installed relaunch. Check that unsaved work prevents relocation. |
| Mac update discovery and delivery | [Updater integration](mac-updates/README.md), [signature verification](tools/sparkle_package.py), [publication](tools/publish.py) | Check signed feed and ZIP with the installed build's key, minimum OS, build, architecture and release notes. Verify automatic and manual checks across two successive builds. |
| Restart safely across windows | [Cross-window coordinator](mac-updates/Host/HockeyRestartProtection.swift), [native Sparkle delegate](mac-updates/AppKit/HockeyUpdaterHost.swift) | Exercise dirty and clean sheets in different windows, a failed save, a new operation during flush and a successful update with preserved state. |
| First iPhone or iPad installation and updates | [OTA publisher](tools/publish.py), [iOS update integration](ios-updates/README.md) | On a registered device, install through Safari. Exercise first foreground offer, manual fresh check, duplicate offer suppression, old OS, wrong bundle, and website fallback. |
| Vercel install page | [Site](site/README.md), [live verifier](tools/verify_installer.py) | Confirm platform links, direct IPA download, release notes, history, UTC dates, download requests, icons, manifest and appcast. Confirm a page refresh retains build identity and counts. |
| Record and share diagnostics | [Swift integration](native/README.md) | Verify opt-in, opt-out, OS delivery, reports from prior launches, bounded local retention, offline export and later delivery. Confirm expected crash, hang, CPU, disk write and launch shapes survive intake. |
| Store reports privately and limit writes | [Diagnostics endpoint](site/api/diagnostics.js), [admin reader](site/api/reports.js) | Test published build and bundle matching, duplicate receipts, payload limits, per-client and shared quotas, retention, private access and authorized reads. |
| Read app frames and source lines | [Map generator](tools/build-symbol-map.py), [symbolication](site/lib/symbolicate.js), [reports CLI](tools/reports.py) | Match UUIDs to the exact archive. Check an inlined app frame against atos, verify missing-map behavior and re-read after a late upload. Read a user-exported report locally without a service token. |

## Boundaries for verification

A local fixture can exercise the packaging checks, real Sparkle signatures, updater bundle loading, restart guards, report handling and symbolication. The adopting app's acceptance record should identify the separately tested signed builds and device, the notarization and deployment result, the actual installed path and version after update, and the OS-delivered report and matching symbols. Keep that evidence with the private release receipt.
