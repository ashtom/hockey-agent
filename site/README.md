# Private Beta Distribution Service

Deploy one Vercel project and one private Vercel Blob store per app. The empty deployment serves an installer without downloads. No sample app artifacts or credentials ship in this directory.

## Production Configuration

Link a **private** Blob store to the Vercel project so `BLOB_READ_WRITE_TOKEN` is available only to server functions. Configure these production environment variables through Vercel's secret management before deployment.

- `OTA_BUILD_TOKEN` is a randomly generated administrator bearer secret used only by the release machine. Never embed it in an app, public file, or command argument.
- `APP_BUNDLE_IDS` is the comma-separated exact bundle IDs of the iOS and Mac apps. `APP_BUNDLE_ID` supports a single app. There is no production identity fallback. Configure the IDs derived from the signed packaging targets before publishing.
- `APP_BINARY_NAMES` is the comma-separated exact native binary names that symbolication may inspect, including extensions. Configure this explicitly for real apps.

Python 3.11+, Vercel CLI authentication, a production HTTPS domain, and storage setup are operator prerequisites. See [runtime and dependency resolution](#runtime-and-dependency-resolution) for Node installation and tests. No credentials are copied into generated deployments.

## Bootstrap and Adopting an App

`python3 tools/bootstrap-site.py --origin https://beta.example.com --project PROJECT --scope TEAM --seed 120 --deploy` deploys the empty site and initializes the counter to 120. The next reservation returns 121. Use zero for a new app, or the highest previously used build number when adopting an existing app. An existing counter is never overwritten. The admin token is read from the process environment. A failed initialization can be retried without resetting data. Verify `GET /api/build-number` before reserving.

## Publication

`python3 tools/publish.py --result artifacts/package/result.json --origin https://beta.example.com --output artifacts/site --notes notes.txt` prepares only. Supply `--deploy --project PROJECT --scope TEAM` to publish. The result is the packager's schema-1 receipt with one iOS target, one Mac/Catalyst target, or both. Each target has its own bundle identifier. Artifact checksums and byte sizes must match the receipt. The iOS OTA manifest uses the immutable published IPA. Mac downloads are the packager's signed/notarized ZIP. Publisher checks public immutable bytes, registers durable history, and uploads private symbols/maps. It does not sign, reserve, or silently repackage binaries.

The output directory must be new. After a successful deployment with a failed history or symbol upload, rerun with the same packaging receipt and a new output directory. Equal build identities preserve publication time and notes. Different bytes cannot replace the same build. Higher live builds block an older publication. Debug-symbol uploads use target-qualified immutable paths. Symbol maps are keyed by binary UUID and may be regenerated. Preserve all local receipts and logs until recovery succeeds.

## Diagnostics and Privacy

Apps POST raw minimized MetricKit JSON to `/api/diagnostics`. The endpoint accepts only configured bundle identities and published builds. It validates bounded bodies, keeps original integer precision, and returns `id`, the SHA-256 digest of accepted exact bytes. Private durable quotas bound public ingestion, and reports expire after 30 days. Anonymous reports are untrusted. They are never exposed by the installer. Public ingestion requires app-side consent and appropriate product privacy disclosures.

Administrators read `/api/reports` with the bearer token. `/api/symbols` issues narrowly scoped direct-upload tokens for private dSYM ZIPs and UUID symbol maps. Symbolication names app frames only, retains system offsets, and preserves original reports. Keep storage access and the administrator token restricted. `/api/releases` exposes public release metadata and request counts only. Counts measure requests, not installations or unique users.

The private admin GET `/api/symbol-status?pathname=…` lets publisher recovery skip a previously stored immutable dSYM ZIP. Target-qualified names prevent iOS/Mac collisions. A retained packaging receipt is required for retries. UUID map uploads can be repeated.

## Mac Updates and First Installation

For updater-enabled packages, the packaging receipt includes `sparkle` with canonical `public_ed_key` and `ed_signature`, and `feed_url` read from the signed app. Publisher independently verifies the signature over the exact final ZIP using the adjacent CryptoKit verifier. The signed feed URL must equal the configured HTTPS origin plus `/appcast.xml`. A malformed signature, moved origin, missing updater signature, or changed ZIP blocks preparation.

The generated Sparkle RSS enclosure points directly to the immutable ZIP and carries its exact byte length, reserved build, target marketing version, and EdDSA signature. The feed also declares the exported minimum macOS version and Apple silicon requirement when applicable. It is served as XML with revalidation caching, while immutable package URLs use long-lived immutable caching. After deployment, publisher compares the live feed bytes and MIME type with the prepared feed and checks the public ZIP digest. Deployment recovery regenerates the same update identity and preserves the notes and time when the live build’s identity matches.

An iOS-only release and a Mac app without Sparkle remain installable without generating an update feed. For first Mac installation, the installer explains opening the ZIP, moving the app into Applications, and opening it there. Subsequent in-app updates depend on the app's Sparkle integration and signing configuration. These tools do not add Sparkle to an app that does not use it.

The [installer stylesheet](public/installer.css) controls the layout, purple accent, and light and dark colors of both the empty site and the published release page. On narrow screens the install buttons stack. Testers can expand the installation instructions or scroll through notes for earlier builds.

The header uses the signed app’s display name, falling back to its bundle ID. Pass `--icon path/to/app.png` to use your app’s artwork in the header, browser tabs, and home screen icons. Without artwork, the header shows the name alone.

The page shows each platform’s version and file size, the build number, release date, notes, and download request count. JavaScript localizes dates and refreshes counts while the page is visible. Testers can still install and read release notes with JavaScript disabled.

A single release owner should publish each app site. Publisher rechecks the live release immediately before deployment and refuses source/artifact changes to an existing build.


For a site refresh, publish the existing verified packaging receipt to the same origin. You can pass `--history FILE` to import earlier public release records in the kit's metadata format (an array or an object containing `releases`). Use the historical build, date, bundle IDs, version, and verified artifact identities. Imported records are validated, and registration preserves existing counts while rejecting conflicts. With `--deploy`, the publisher fetches the live release and catalog, and `--source-tree APP` derives first-parent Git titles from the live source when available. A matching same-build identity preserves the live date and notes. Local preview and `release.py --prepare-only` fetch neither, use only imported history, and derive notes from the selected release commit when `--source-tree` is supplied without `--notes`. Supply `--notes FILE` for reviewed notes shared by preview and deployment. Administrative release registration can edit historical notes separately.

Publication checks the live page actions, OTA manifest identity, HEAD download redirects, immutable binaries, and Sparkle feed. An automated redirect check issues HEAD so it does not increment a tester's download count. The deployment and release history are separate services. Serialize production publishes per origin and keep the original receipt until both are verified.

## Compatibility and Provenance Gates

A Mac-only release can later add an iOS product with its own bundle identifier. Once a platform is published, subsequent releases must carry that platform with its established bundle identifier. Keep both identities in `APP_BUNDLE_IDS`. Existing Sparkle public keys remain stable through ordinary releases. A key migration needs a separately verified update path.

Publisher writes compact `release.json` and enforces the iOS update client's 16 KiB limit before deployment. Shorten release notes if the metadata exceeds that bound. The service validates actual calendar dates, boolean platform flags, and artifact sizes up to 1 GiB. Legacy entries without an `ios` field normalize to `ios: true`, preserving their recorded counts. Mac-only primary metadata must match its Mac ZIP identity.

The standard shared appcast supports arm64 and universal Mac updates. An Intel-only updater package needs a separately verified architecture-specific feed strategy. Sparkle documents an `arm64` hardware requirement, which the shared feed emits for arm64-only updates. See [Sparkle hardware requirements](https://sparkle-project.org/documentation/api-reference/Classes/SUAppcastItem.html). Intel-only applications without Sparkle remain available through manual ZIP installation.

Private symbol paths are accepted only with packaging provenance. `symbols_sha256` must match the bounded dSYM ZIP. Each `symbol_maps_manifest` entry binds one UUID filename to its hash and byte size, and the directory must contain exactly the declared map set. Publisher checks these before deployment and again before uploading. Preserve the packager's receipt and original symbols through recovery.

## Runtime and Dependency Resolution

Use the Node runtime supported by `package.json`. Install with `npm install --ignore-scripts --package-lock=false`; the kit uses ordinary manifest resolution and invokes Vercel with `npx --yes vercel`. Run the site tests after dependency updates, including storage concurrency, private uploads, diagnostics, receipts, and symbolication. Check the installed dependency notices when distributing site code. See [dependency maintenance](../tools/DEPENDENCIES.md) and [third-party notices](../README.md#license-and-dependencies).
