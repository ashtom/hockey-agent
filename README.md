# HockeyAgent

HockeyAgent adds beta distribution and crash reporting to iPhone, iPad, and Mac apps. Testers get a Vercel install page. Developers get private, symbolicated diagnostic reports.

## Quick Start

Open your app checkout in your coding agent and paste this prompt.

```text
Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app.
Detect its existing platforms, confirm scope one question at a time,
set up beta distribution and crash collection, and ship the first beta on Vercel.
```

The agent reads your Xcode project, shows the platforms it found, and asks you to confirm or change the selection, one question at a time. It reuses your signing settings and Vercel project where available. Later releases use the saved configuration. [Setup guide](SETUP.md) · [Feature checklist](FEATURES.md)

## What HockeyAgent Sets Up

- **iPhone and iPad** — Testers install builds over the air on registered devices. Apps offer new builds and let testers check for updates.
- **Mac and Mac Catalyst** — Testers download notarized ZIPs and can move the app to Applications on first launch. Signed Sparkle updates check for unsaved work across windows before restarting.
- **Releases** — Reserve build numbers across platforms, package before publishing, and retry notarization. The Vercel install page includes release notes, history, and download counts. Debug symbols stay private.
- **Diagnostics** — Collect MetricKit crash, hang, CPU, disk write, and launch reports. Export reports locally and view private reports by build, with symbols resolved to source locations.

## License and Dependencies

HockeyAgent uses the [MIT License](LICENSE). Keep its copyright and license text with copied code and in the app’s distributed resources. Its distribution, diagnostics, and release tooling grew out of the [Entire app](https://github.com/entireio/app).

| Project and inspected release | License and distribution notices |
| --- | --- |
| [Sparkle 2.10.1](https://github.com/sparkle-project/Sparkle/releases/tag/2.10.1) | MIT with additional bsdiff/bspatch, sais-lite, Ed25519, and signature-verifier notices. Copy the [complete license](third-party/mac/Sparkle/LICENSE.txt) into app resources before signing. Embedding the framework alone does not include that archive-level notice. |
| [LetsMove 2.2.0](https://github.com/pointum/LetsMove/tree/e00866b823fe503124d306332a2df8dcb3403ed6) | Public-domain dedication. Retain the [source credits and declaration](third-party/mac/LetsMove/SOURCE-NOTICE.txt). The [inspected upstream README](https://github.com/pointum/LetsMove/blob/e00866b823fe503124d306332a2df8dcb3403ed6/README.md#license) records its license. |
| [Vercel Blob SDK 3.0.1](https://github.com/vercel/storage) and npm dependencies | Apache-2.0 for the SDK. See the [package and license inventory](third-party/site/PACKAGES.md) for all inspected site dependencies, versions, and notices. |

The iOS update and MetricKit clients use Apple system frameworks and have no external Swift package dependencies. The Mac [source records](third-party/mac/provenance.json) and [notice guide](third-party/mac/README.md) identify the inspected upstream copies. Inventory versions describe those notice snapshots. Carry the notices for the versions actually distributed.

The release machine runs Vercel CLI through `npx`, plus Git, Python, Node.js, npm, Swift, and Apple’s signing/notarization tools. The [inspected Vercel CLI release](https://www.npmjs.com/package/vercel/v/65.14.0) uses [Apache-2.0](https://github.com/vercel/vercel/blob/main/LICENSE). [Dependency setup and upgrade checks](tools/DEPENDENCIES.md)

When dependencies change, refresh the [Mac source records](third-party/mac/provenance.json) and their complete upstream notices, or [regenerate the site inventory](third-party/site/README.md) from installed packages. Keep those notices with redistributed code and binaries.
