# Hockey Agent

Give [SETUP.md](SETUP.md) to a coding agent in the app you want to distribute. It detects the app’s existing Xcode products first, shows the evidence and resolves ambiguous app families, then asks for one scope confirmation before guiding signing, first installation, updates, crash collection, Vercel setup and release verification.

- **iPhone and iPad** — Registered-device OTA installation, in-app update offers and manual update checks.
- **Mac and Mac Catalyst** — Notarized ZIPs, first-launch move to Applications, signed Sparkle updates and cross-window restart protection.
- **Release operations** — Shared build reservations, separate packaging and publication, retryable notarization, a Vercel installer with notes, history and download counts, private dSYMs and symbol maps.
- **Diagnostics** — MetricKit crash, hang, CPU, disk write and launch reports, local export and private symbolicated reports by build.

The developer supplies the project, accounts, trusted update and signing identities, capabilities and Vercel destination. Run `python3 "$KIT/tools/discover.py" "$APP" --detect-platforms` from a local kit checkout to identify the app’s existing platforms. Confirm the selected app family and products from that evidence. iOS, native macOS and Mac Catalyst have separate build configurations. Integration follows only the products recorded in `beta.local.json`. Adding a missing platform requires an explicit scope expansion. [Feature coverage and acceptance checks](FEATURES.md)
