## What changes
- Image `mushrxxm/strata:0.2.23-cuda13-amd64-repo`, built from the `v0.2.23` source tag. This release carries **no Linux Qwen engine asset**: the Linux/aarch64 Qwen engine 0.1.69 shipped with v0.2.22, so the build takes that exact asset (593,430,761 B, sha256 `85e2cb1f1624269eeb42c21b2693400ee898625bccb5be994ff101d3474f083f`, verified against the release API digest).
- App 0.2.20 → 0.2.23. The 0.2.23 release bullet (agent prompt reuse, #6776 accuracy fix, #6713 startup-crash fix, crash loops stop after three tries, #7130 app-page isolation, #7099 no paused chat) lands in the base listing and all 7 locales.

## Verified on the host running this chart
- Upgraded 1.0.26 → 1.0.27 from the packaged chart: `State: running`, engine healthy on the fresh pod in 30 s, **360 s soak clean**.
- Router chat gate returned the 0.2.23 marker; the red-square vision probe answered "Red".
- Engine read inside the pod: `strata 0.2.23 (build 0.1.70)`, `/v1/models` reports `n_ctx=131072` (the chart requests 262144; the engine sizes the context to the card), and the DFlash2 drafter is active from first boot (`--draft dflash2 --spec 8`).

## Scope
10 files: `Chart.yaml`, `values.yaml`, `OlaresManifest.yaml` + 7 locale manifests. Chart 1.0.26 → 1.0.27, `appVersion` "0.2.23", image tag → `0.2.23-cuda13-amd64-repo`. No template, resource, or engine-argument change.
