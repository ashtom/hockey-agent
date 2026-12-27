# Hockey Agent

Copy this prompt into your coding agent in the app checkout.

> Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app. Detect its existing platforms, confirm scope one question at a time, set up beta distribution and crash collection, and ship the first beta on Vercel.

- **iPhone and iPad** — Registered-device OTA installation, in-app update offers and manual update checks.
- **Mac and Mac Catalyst** — Notarized ZIPs, first-launch move to Applications, signed Sparkle updates and cross-window restart protection.
- **Release operations** — Shared build reservations, separate packaging and publication, retryable notarization, a Vercel installer with notes, history and download counts, private dSYMs and symbol maps.
- **Diagnostics** — MetricKit crash, hang, CPU, disk write and launch reports, local export and private symbolicated reports by build.

Inspect the existing app, project settings, signed releases and local hosting configuration to recover its accounts, trusted update and signing identities, capabilities and Vercel destination. Ask for information only when that evidence leaves a concrete gap, one decision at a time. Run `python3 "$KIT/tools/discover.py" "$APP" --detect-platforms` from a local kit checkout to identify the app’s existing platforms. Present the detected app family and products in one scope confirmation. Reuse an existing confirmation while its recorded scope still applies. iOS, native macOS and Mac Catalyst have separate build configurations. Integration follows only the products recorded in `beta.local.json`. Adding a missing platform requires an explicit scope expansion. [Feature coverage and acceptance checks](FEATURES.md)
