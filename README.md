# Hockey Agent

Give [SETUP.md](SETUP.md) to a coding agent in the app you want to distribute. It guides the developer through Xcode discovery, signing, first installation, updates, crash collection, Vercel setup and release verification.

- **iPhone and iPad** — Registered-device OTA installation, in-app update offers and manual update checks.
- **Mac and Mac Catalyst** — Notarized ZIPs, first-launch move to Applications, signed Sparkle updates and cross-window restart protection.
- **Release operations** — Shared build reservations, separate packaging and publication, retryable notarization, a Vercel installer with notes, history and download counts, private dSYMs and symbol maps.
- **Diagnostics** — MetricKit crash, hang, CPU, disk write and launch reports, local export and private symbolicated reports by build.

The developer supplies the project, accounts, trusted update and signing identities, capabilities and Vercel destination. Start by identifying the platforms that app actually ships. [Feature coverage and acceptance checks](FEATURES.md)
