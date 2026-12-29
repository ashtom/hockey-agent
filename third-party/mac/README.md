# Mac Component Notices

These notices came from the releases listed below. The [source record](provenance.json) lists the revisions, source URLs, and SHA-256 values. Sparkle’s source `LICENSE` matches the top-level license in its official 2.10.1 Swift Package Manager binary release byte for byte.

| Component | Integration | Text carried here |
| --- | --- | --- |
| Sparkle 2.10.1 | `mac-updates/AppKit/HockeyUpdaterHost.swift`, linked to the native updater bundle and embedded as `Contents/PlugIns/HockeyUpdater.bundle/Contents/Frameworks/Sparkle.framework` | `Sparkle/LICENSE.txt` |
| bsdiff/bspatch | Sparkle delta generation/application, including its updater runtime | Full external BSD-style notice inside `Sparkle/LICENSE.txt` |
| sais-lite | Sparkle's bundled delta implementation | Full Yuta Mori permission/disclaimer inside `Sparkle/LICENSE.txt` |
| Orson Peters Ed25519 | Sparkle's bundled signature implementation and release signing tools | Complete notice inside `Sparkle/LICENSE.txt` |
| SUSignatureVerifier | Sparkle's signature verifier | Full Mark Hamlin BSD-style notice inside `Sparkle/LICENSE.txt` |
| LetsMove 2.2.0 revision | `mac-install/Package.swift`, linked only for confirmed unsandboxed products | Original credit and public-domain dedication in `LetsMove/SOURCE-NOTICE.txt` |

Sparkle's complete license requires preservation of its copyright and permission notice. Its external bsdiff and verifier notices expressly cover binary redistribution through accompanying documentation/materials. Copy the complete `Sparkle/LICENSE.txt` into the adopting application's third-party notices resources before code signing and make it available from the app's acknowledgments or accompanying distribution documentation. This full file already includes the nested notices listed above. Preserve it when distributing the official release signing tools too. Its upstream source link and digest are recorded in the source record.

The inspected framework contains its updater executable and Installer/Downloader XPC services. Its archive's top-level license accompanies the framework outside `Sparkle.framework`; embedding only that framework does not automatically copy this top-level license into an adopting app's own resource bundle. Keep the framework and its signed services intact. Put accompanying credits in your app's resources rather than changing signed framework resources after signing.

The [inspected LetsMove README](https://github.com/pointum/LetsMove/blob/e00866b823fe503124d306332a2df8dcb3403ed6/README.md#license) declares public domain. The retained source header includes the Andy Kim / Maxim Ananov credits and the public-domain dedication. Carrying this header in app acknowledgments documents the dependency's origin. The integration does not introduce another license into upstream LetsMove. The kit's own wrapper code remains subject to the kit's license.

Apple AppKit, Foundation, Security, Darwin, DiskArbitration, and IOKit are system SDK/framework dependencies. They were not copied as third-party runtime libraries by this kit. This inventory covers the named Mac component snapshots; review additional dependencies when an adopting app adds them or changes upstream versions.

The revisions and release versions in the source record identify the exact notice texts inspected. Package declarations use compatible version requirements and the kit carries no package locks. Refresh these notice snapshots when upstream notices change.

Carry LetsMove credits when that component is distributed. Sandboxed and unresolved products use manual Finder installation and omit LetsMove; Sparkle notices still apply when the updater is embedded.
