# HockeyAgent

Use HockeyAgent to send beta builds of your iPhone, iPad, or Mac app to testers and find out where the app crashes. Your coding agent sets up an install page in your Vercel account and adds update checks and opt-in crash reporting to your app. HockeyAgent uses three open-source libraries: [Sparkle](https://github.com/sparkle-project/Sparkle) delivers Mac updates, the [Vercel Blob SDK](https://github.com/vercel/storage) stores diagnostic reports, and [LetsMove](https://github.com/pointum/LetsMove) helps testers move unsandboxed Mac apps to Applications on first launch.

## Quick Start

On a Mac with Xcode, open your app’s repository in your coding agent and paste this prompt into the chat.

```text
Follow https://github.com/ashtom/hockey-agent/blob/main/SETUP.md for this app.
Detect its existing platforms, confirm scope one question at a time,
set up beta distribution and crash collection, and ship the first beta on Vercel.
```

The agent reads your Xcode project, shows you which platforms it found, and asks you to confirm or change that list. For example, if it finds an iOS app, you can confirm iOS alone or ask to add Mac support. It reuses your signing settings and Vercel project when available and asks one question at a time.

During setup, the agent creates `beta.local.json` in your app’s folder on the release Mac. This file records which targets to build, how to package them, and which Vercel project and install URL to use. Keep it out of Git. Once the agent publishes the build, share the install URL with your testers.

## Ship the Next Beta

Open the same app repository and ask your agent to “Ship the next beta with HockeyAgent.” It reads `beta.local.json`, reserves a new build number, packages the current commit for the platforms you chose, and publishes to the same install page. Your testers can keep using their original link. If you add a platform or move the install page, ask the agent to update those settings. [Release instructions](SETUP.md#6-reserve-package-and-publish)

## What HockeyAgent Sets Up

Testers see your app’s name and icon above the latest beta, with an install button for each platform you ship. The page adapts to phones and desktops, follows the device’s light or dark appearance, and lists earlier releases with their notes. You can also use the page with just your app’s name.

- **iPhone and iPad.** Testers open the install page in Safari on a registered device. The app offers updates when testers open it, and they can also check for updates themselves.
- **Mac and Mac Catalyst.** Testers open the notarized ZIP and drag the app to Applications in Finder. HockeyAgent adds the first-launch move offer only to apps it confirms are unsandboxed. Sparkle delivers signed updates. If any window has unsaved work, the app holds off on restarting.
- **Releases.** Each release uses one build number across its platforms. You can package a build before publishing it and resume an interrupted notarization. The install page shows release notes, past releases, and download request counts.
- **Diagnostics.** Testers can opt in to share Apple MetricKit reports about crashes, hangs, CPU usage, disk writes, and app launches. They can also export reports from the app. You can read private reports by build and use that build’s debug symbols to trace a crash back to a function or source line.

For setup instructions and a list of checks to run against your app, see the [setup guide](SETUP.md) and [feature checklist](FEATURES.md).

## License and Dependencies

HockeyAgent grew out of the [Entire app](https://github.com/entireio/app) and uses the [MIT License](LICENSE). Keep the copyright and license text with any HockeyAgent code you copy, and include it in your app’s resources before signing.

The versions below identify the notices included here. When you ship, include the notices for the versions you actually distribute.

| Project | License and notices |
| --- | --- |
| [Sparkle 2.10.1](https://github.com/sparkle-project/Sparkle/releases/tag/2.10.1) | MIT, with additional notices for bsdiff/bspatch, sais-lite, Ed25519, and the signature verifier. When you embed Sparkle, also copy its [complete license](third-party/mac/Sparkle/LICENSE.txt) into your app’s resources before signing. |
| [LetsMove 2.2.0](https://github.com/pointum/LetsMove/tree/e00866b823fe503124d306332a2df8dcb3403ed6) | The [upstream README](https://github.com/pointum/LetsMove/blob/e00866b823fe503124d306332a2df8dcb3403ed6/README.md#license) dedicates LetsMove to the public domain. Keep its [source credits and declaration](third-party/mac/LetsMove/SOURCE-NOTICE.txt). |
| [Vercel Blob SDK 3.0.1](https://github.com/vercel/storage) | Apache-2.0. The [site package inventory](third-party/site/PACKAGES.md) lists the SDK’s npm dependencies and their individual licenses. |

The iOS updater and MetricKit client use Apple system frameworks. The release machine uses Git, Python, Node.js, npm, Swift, Apple’s signing and notarization tools, and the Vercel CLI through `npx`. The [Vercel CLI version reviewed for this kit](https://www.npmjs.com/package/vercel/v/65.14.0) uses [Apache-2.0](https://github.com/vercel/vercel/blob/main/LICENSE).

When you update a dependency, refresh the [Mac source records](third-party/mac/provenance.json) and [Mac notices](third-party/mac/README.md) or [regenerate the site notices](third-party/site/README.md), as applicable. Run the [upgrade checks](tools/DEPENDENCIES.md) for the component you changed.
