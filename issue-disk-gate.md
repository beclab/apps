## The bug

Olares re-checks the chart's declared `requiredDisk` at **every resume**, not only at install. Every Strata-family model app declares its one-time model-download size there (120–160 GiB), so an app whose model is already fully downloaded on disk can no longer be resumed once the data volume gets full:

> Insufficient disk space. Unable to resume the application. Stop other running applications to free up storage.

This silently kills failover standbys and any app that survived a disk filling while running.

## Reproduced on a real host

Reference host: 1.76 TiB data volume, 88% used (~216 GiB free).

- `strataqwen38swift` 1.0.30 (`requiredDisk: 120Gi`): `market resume` → HTTP 500, the message above. Stopping other running apps did not clear it (it is a raw-capacity gate, not only per-app reservations).
- `strataqwen38iq3sv3` 0.0.35 (same 120Gi): same refusal.
- Both apps, after changing only `requiredDisk: 120Gi -> 1Gi` (`market upgrade` then `resume`): resumed cleanly and serve through Router.

## Chart-side fix (two PRs already open)

- #4111 `strataqwen38swift` 1.0.32, #4112 `strataqwen38iq3sv3` 0.0.37
- `requiredDisk` -> `1Gi`: the honest installed steady state (`limitedDisk` unchanged as the quota).
- A new `disk-guard` initContainer in the `llm-init` pod takes over the install-time protection: before the model download it compares free space on the app's huggingface cache volume against `modelDownloadGi` (new `values.yaml` key = the old requiredDisk size) and fails with a clear Model Console error + Retry instead of letting `hf download` fill the disk. Same busybox image the template already uses; lint clean; no image or engine changes.

## Affected listings I am not the owner of

Same template, same latent bug: `strataqwen38iq4xsv3` (0.0.11, 120Gi), `stratahy4flashsq64` (0.0.7, 160Gi), `stratahy4flashsq96` (0.0.1, 160Gi), `stratainkling2minisq20` (0.0.3, 24Gi), `stratainkling2miniiq3s` (0.0.2, 16Gi).

Ready-made single-app branches (lint-clean, version bumps + upgradeDescription in all 7 locales included) are on my fork:

- `xXm-mXx/apps:helper/strataqwen38iq4xsv3-0.0.12`
- `xXm-mXx/apps:helper/stratahy4flashsq64-0.0.8`
- `xXm-mXx/apps:helper/stratahy4flashsq96-0.0.2`
- `xXm-mXx/apps:helper/stratainkling2minisq20-0.0.4`
- `xXm-mXx/apps:helper/stratainkling2miniiq3s-0.0.3`

Owners can cherry-pick one per app or open PRs from them directly; happy to convert them into PRs on request.

## The underlying platform issue

The chart fix papers over platform behavior: a resume should not re-charge an app for bytes that already exist on its own volume. Options for the platform side: count existing files on the target volume, skip the `requiredDisk` capacity gate for already-installed apps (keep it at install), or expose an install-vs-resume distinction in the declaration. The whole catalog carries this latent trap for any download-heavy app.
