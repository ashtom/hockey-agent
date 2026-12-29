# Distribution and Diagnostics Coverage

Use these checks for the platforms your app ships.

| Workflow | Implementation | Acceptance evidence |
|---|---|---|
| Discover signing and project configuration | [Setup](SETUP.md), [discovery](tools/discover.py) | Effective Release schemes, destinations, capability entitlements, and team selected by the developer. Keep credentials and device IDs private. |
| Reserve a common build and recover failures | [Reservation](tools/reserve.py), [release command](tools/release.py), [packaging](tools/PACKAGING.md) | Concurrent reservations receive unique integers. A retried request after a lost response returns the same integer. A source change requires a new release. |
| Package iOS and its embedded products | [Packager](tools/package.py) | Verify the signed device IPA, bundle IDs, versions, device coverage, extensions, capability profiles, and dSYMs for the chosen app. |
| Package native Mac and Catalyst | [Mac audit](tools/mac_audit.py), [notarization](tools/notarization.py) | Verify Developer ID, hardened runtime, signed entitlements, profiles, and architecture slices. Validate the ticket and Gatekeeper against the app re-extracted from the ZIP. Resume using the saved submission ID. |
| First Mac installation | [Applications installer](mac-install/README.md) | Check per-product sandbox discovery. For confirmed unsandboxed products, exercise move consent, decline, suppression, destination safety, installed relaunch, and unsaved-work protection. For sandboxed or unresolved products, verify manual ZIP/Finder installation and absence of installer-only dependencies, calls, and hosts. Preserve independent Sparkle integration. |
| Mac update discovery and delivery | [Updater integration](mac-updates/README.md), [signature verification](tools/sparkle_package.py), [publication](tools/publish.py) | Check signed feed and ZIP with the installed build's key, minimum OS, build, architecture, and release notes. Verify automatic and manual checks across two successive builds. |
| Restart safely across windows | [Cross-window coordinator](mac-updates/Host/HockeyRestartProtection.swift), [native Sparkle delegate](mac-updates/AppKit/HockeyUpdaterHost.swift) | Exercise dirty and clean sheets in different windows, a failed save, a new operation during flush, and a successful update with preserved state. |
| First iPhone or iPad installation and updates | [OTA publisher](tools/publish.py), [iOS update integration](ios-updates/README.md) | On a registered device, install through Safari. Exercise first foreground offer, manual fresh check, duplicate offer suppression, old OS, wrong bundle, and website fallback. |
| Vercel install page | [Site](site/README.md), [live verifier](tools/verify_installer.py) | Check the app name and supplied artwork in light and dark appearance at phone and desktop widths. Verify the current-release card, platform install links, direct IPA download, history rows and notes, localized dates, request counts, collapsible installation help, manifest, and appcast. Confirm a page refresh retains build identity and counts. |
| Record and share diagnostics | [Swift integration](native/README.md) | Verify opt-in, opt-out, OS delivery, reports from prior launches, bounded local retention, offline export, and later delivery. Confirm expected crash, hang, CPU, disk write, and launch shapes survive intake. |
| Store reports privately and limit writes | [Diagnostics endpoint](site/api/diagnostics.js), [admin reader](site/api/reports.js) | Test published build and bundle matching, duplicate receipts, payload limits, per-client and shared quotas, retention, private access, and authorized reads. |
| Read app frames and source lines | [Map generator](tools/build-symbol-map.py), [symbolication](site/lib/symbolicate.js), [reports CLI](tools/reports.py) | Match UUIDs to the exact archive. Check an inlined app frame against atos, verify missing-map behavior, and re-read after a late upload. Read a user-exported report locally without a service token. |

## Record the Release Checks

Keep the signed build numbers, device or Mac used, notarization and deployment results, installed path after update, and OS-delivered report with matching symbols in the private release receipt. Identify checks exercised only with local fixtures.
