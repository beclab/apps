## What changes
Same fix for every Strata-family model app, shared across the sibling PRs.

- **The bug:** Olares re-checks the declared `requiredDisk` at **every resume**, not just at install. After the one-time model download, an installed app on a fuller disk could no longer be resumed: 'Insufficient disk space. Unable to resume the application. Stop other running applications to free up storage.' - even though nothing new needs to be written. The app still declares its full download size (120Gi requiredDisk), which it only ever needs during the first download.
- **The fix:** `requiredDisk` -> `1Gi` (the honest installed steady state), and a new `disk-guard` initContainer in the `llm-init` pod takes over the install-time protection: before the model download it compares free space on the app's huggingface cache volume against `modelDownloadGi: 120` (new `values.yaml` key, the old requiredDisk size) and fails with a clear Model Console error ('... 120 GiB needed. Free disk space and press Retry.') instead of letting `hf download` fill the disk. Resume of an installed app is never re-gated again.
- `upgradeDescription` updated in all 7 locales; version 0.0.35 -> 0.0.37.

## Verified on the host
`strataqwen38swift` (1.0.30 -> 1.0.31 with only the requiredDisk change) and `strataqwen38iq3sv3` (0.0.35 -> 0.0.36, same) both resumed cleanly on the reference host whose data volume sits at 88% used / ~216 GiB free, after both were blocked by the resume gate before the change. Engines run and serve through Router. The disk-guard initContainer itself passes `chart lint`; its fail path was not exercised (no fresh model download on the reference host).

## Scope
11 files: `Chart.yaml`, `OlaresManifest.yaml`, 7 locale manifests, `values.yaml` (+`modelDownloadGi: 120`), `templates/llm-init.yaml` (+disk-guard initContainer). No image, engine-argument, or copy changes beyond `upgradeDescription`.

All seven sibling PRs share one commit series and rationale; reviewers may review one and skim the rest.
