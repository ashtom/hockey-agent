# Private beta distribution service

Deploy one Vercel project and one private Vercel Blob store per app. The empty deployment serves an installer without downloads. No sample app artifacts or credentials ship in this directory.

## Production configuration

Link a **private** Blob store to the Vercel project so `BLOB_READ_WRITE_TOKEN` is available only to server functions. Configure these production environment variables through Vercel's secret management before deployment.

- `OTA_BUILD_TOKEN` is a randomly generated administrator bearer secret used only by the release machine. Never embed it in an app, public file or command argument.
- `APP_BUNDLE_IDS` is the comma-separated exact bundle IDs of the iOS and Mac apps. `APP_BUNDLE_ID` supports a single app. There is no production identity fallback. Configure the IDs derived from the signed packaging targets before publishing.
- `APP_BINARY_NAMES` is the comma-separated exact native binary names that symbolication may inspect, including extensions. Configure this explicitly for real apps.

Use Node 26 and Python 3.11+. Run `npm ci --ignore-scripts` and `npm test` in `site`. Vercel CLI authentication, a production HTTPS domain and storage setup are operator prerequisites. No credentials are copied into generated deployments.

## Bootstrap and adopting an app

`python3 tools/bootstrap-site.py --origin https://beta.example.com --project PROJECT --scope TEAM --seed 120 --deploy` deploys the empty site and initializes the counter to 120. The next reservation returns 121. Use zero for a new app, or the highest previously used build number when adopting an existing app. An existing counter is never overwritten. The admin token is read from the process environment. A failed initialization can be retried without resetting data. Verify `GET /api/build-number` before reserving.

## Publication

`python3 tools/publish.py --result artifacts/package/result.json --origin https://beta.example.com --output artifacts/site --notes notes.txt` prepares only. Supply `--deploy --project PROJECT --scope TEAM` to publish. The result is the packager's schema-1 receipt with one iOS target, one Mac/Catalyst target, or both. Each target has its own bundle identifier. Artifact checksums and byte sizes must match the receipt. The iOS OTA manifest uses the immutable published IPA. Mac downloads are the packager's signed/notarized ZIP. Publisher checks public immutable bytes, registers durable history and uploads private symbols/maps. It does not sign, reserve or silently repackage binaries.

The output directory must be new. After a successful deployment with a failed history or symbol upload, rerun with the same packaging receipt and a new output directory. Equal build identities preserve publication time and notes. Different bytes cannot replace the same build. Higher live builds block an older publication. Debug-symbol uploads use target-qualified immutable paths. Symbol maps are keyed by binary UUID and may be regenerated. Preserve all local receipts and logs until recovery succeeds.

## Diagnostics and privacy

Apps POST raw minimized MetricKit JSON to `/api/diagnostics`. The endpoint accepts only configured bundle identities and published builds. It validates bounded bodies, keeps original integer precision and returns `id`, the SHA-256 digest of accepted exact bytes. Private durable quotas bound public ingestion, and reports expire after 30 days. Anonymous reports are untrusted. They are never exposed by the installer. Public ingestion requires app-side consent and appropriate product privacy disclosures.

Administrators read `/api/reports` with the bearer token. `/api/symbols` issues narrowly scoped direct-upload tokens for private dSYM ZIPs and UUID symbol maps. Symbolication names app frames only, retains system offsets, and preserves original reports. Keep storage access and the administrator token restricted. `/api/releases` exposes public release metadata and request counts only. Counts measure requests, not installations or unique users.

The private admin GET `/api/symbol-status?pathname=…` lets publisher recovery skip a previously stored immutable dSYM ZIP. Target-qualified names prevent iOS/Mac collisions. A retained packaging receipt is required for retries. UUID map uploads can be repeated.
