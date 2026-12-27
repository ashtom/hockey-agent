# Third-party projects and licenses

Hockey Agent’s own implementation and setup guide use the [MIT License](LICENSE). Its distribution, diagnostics and release tooling grew out of the [Entire app](https://github.com/entireio/app). The versions below identify the releases whose licenses were inspected. Use the notices from the versions included in your distribution.

| Where it runs | Project | License and notices |
| --- | --- | --- |
| Mac app, automatic updates | [Sparkle 2.10.1](https://github.com/sparkle-project/Sparkle/releases/tag/2.10.1) | MIT with additional notices for bsdiff/bspatch, sais-lite, Ed25519 and the signature verifier. Include the [complete upstream license](third-party/mac/Sparkle-LICENSE.txt) in your app’s acknowledgments or accompanying materials. |
| Mac app, move to Applications | [LetsMove 2.2.0](https://github.com/pointum/LetsMove/tree/e00866b823fe503124d306332a2df8dcb3403ed6) | Public-domain dedication. See the [upstream declaration](third-party/mac/LetsMove-README.md) and [source header](third-party/mac/LetsMove-SOURCE-NOTICE.txt). |
| Installer and diagnostics service on Vercel | [Vercel Blob SDK](https://github.com/vercel/storage), `@vercel/blob` 3.0.1 | Apache-2.0. The [site inventory](third-party/site/README.md) covers the SDK and its dependencies in the inspected installation, including Zod. Each entry gives the version, declared license and available notices. |

The [iOS update client](ios-updates/Package.swift) and [MetricKit diagnostics client](native/Package.swift) use Apple system frameworks and declare no external Swift packages. For an iOS-only integration, carry the kit’s MIT notice with the client. A Mac or Catalyst integration using Sparkle also needs its complete license in the distribution. The license ships at the top level of Sparkle’s binary release, outside the embedded framework. [Mac notice sources and integration details](third-party/mac/README.md)

If you redistribute the site code and its dependencies, keep the kit license and applicable [site notices](third-party/site/README.md) with the distribution.

## Release tools

The release operator invokes Vercel CLI via `npx`. The [CLI package inspected](https://www.npmjs.com/package/vercel/v/65.14.0) carries the [Apache-2.0 license](https://github.com/vercel/vercel/blob/main/LICENSE). The two CLI helper libraries installed by the site SDK have separate entries in the site inventory.

Git, Python, Node.js, npm, the Swift toolchain and Apple’s Xcode, signing and notarization tools run on the developer’s machine. The kit distributes scripts that call them. [Dependency setup](tools/DEPENDENCIES.md)

## Updating the inventory

When upgrading a component, read the notices in the version you actually resolve. Refresh the [Mac source records](third-party/mac/provenance.json) or [npm package and notice records](third-party/site/inventory.json) alongside the affected notice files. Repeat the check for additional dependencies supplied by the adopting app.
