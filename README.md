# Hockey Agent

Hockey Agent adds beta distribution and crash reporting to iPhone, iPad and Mac apps. Testers get a Vercel install page. Developers get private, symbolicated diagnostic reports.

Run this prompt in your app checkout.

> Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app. Detect its existing platforms, confirm scope one question at a time, set up beta distribution and crash collection, and ship the first beta on Vercel.

- **iPhone and iPad** — Registered-device OTA installation, in-app update offers and manual update checks.
- **Mac and Mac Catalyst** — Notarized ZIPs, first-launch move to Applications, signed Sparkle updates and cross-window restart protection.
- **Release operations** — Shared build reservations, separate packaging and publication, retryable notarization, a Vercel installer with notes, history and download counts, private dSYMs and symbol maps.
- **Diagnostics** — MetricKit crash, hang, CPU, disk write and launch reports, local export and private symbolicated reports by build.

The agent reads your Xcode project, shows the platforms it found and asks you to confirm or change the selection. It reuses your signing settings and Vercel project where available. Later releases use the saved configuration. [Setup guide](SETUP.md) · [Feature checklist](FEATURES.md)

## License and dependencies

Hockey Agent uses the [MIT License](LICENSE). See [third-party projects and licenses](THIRD_PARTY_NOTICES.md) for the software it uses and the notices to include in a distribution. The versions in the inventory identify the copies inspected. [Dependency setup](tools/DEPENDENCIES.md)
