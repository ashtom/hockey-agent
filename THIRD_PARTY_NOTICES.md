# Third-party projects and licenses

Hockey Agent’s own implementation and setup guide use the [MIT License](LICENSE). Its distribution, diagnostics and release tooling grew out of the [Entire app](https://github.com/entireio/app). The versions below identify the releases whose licenses were inspected. Use the notices from the versions included in your distribution.

| Where it runs | Project | License and notices |
| --- | --- | --- |
| Mac app, automatic updates | [Sparkle 2.10.1](https://github.com/sparkle-project/Sparkle/releases/tag/2.10.1) | MIT with additional notices for bsdiff/bspatch, sais-lite, Ed25519 and the signature verifier. Include the [complete upstream license](third-party/mac/Sparkle-LICENSE.txt) in your app’s acknowledgments or accompanying materials. |
| Mac app, move to Applications | [LetsMove 2.2.0](https://github.com/pointum/LetsMove/tree/e00866b823fe503124d306332a2df8dcb3403ed6) | Public-domain dedication. See the [upstream declaration](third-party/mac/LetsMove-README.md) and [source header](third-party/mac/LetsMove-SOURCE-NOTICE.txt). |
| Installer and diagnostics service on Vercel | [Vercel Blob SDK](https://github.com/vercel/storage), `@vercel/blob` 3.0.1 | Apache-2.0. The [site inventory](third-party/site/README.md) covers the SDK and its dependencies in the inspected installation, including Zod. Each entry gives the version, declared license and available notices. |

The [iOS update client](ios-updates/Package.swift) and [MetricKit diagnostics client](native/Package.swift) use Apple system frameworks and have no external Swift package dependencies. Include the kit’s MIT notice with either client. For a Mac app, Sparkle’s full license is in its release archive, outside the embedded framework. Copy it into the app’s resources before signing. [Mac notices](third-party/mac/README.md)

## Release tools

Vercel CLI runs on the release machine via `npx`. The [inspected CLI release](https://www.npmjs.com/package/vercel/v/65.14.0) uses [Apache-2.0](https://github.com/vercel/vercel/blob/main/LICENSE). Git, Python, Node.js, npm, Swift and Apple’s signing and notarization tools also come from the release machine. [Dependency setup](tools/DEPENDENCIES.md)

## Updating the notices

For a Mac dependency change, copy the new upstream notices and update the [source records](third-party/mac/provenance.json). For the site, [regenerate the inventory](third-party/site/README.md) from the installed packages and include their notices when redistributing the code.
