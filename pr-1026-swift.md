## What changes
Copy only. The 1.0.25 notes had the context right and the card wrong.

- The 0.2.20 notes said "131072 on a 32 GB RTX 5090". On the reference host, in-pod `nvidia-smi` reports `NVIDIA GeForce RTX 5090 Laptop GPU, 24463 MiB`, and the Olares Dashboard GPU total is 23.89 GiB. All 7 locales plus the base listing now say **131072 on a 24 GB RTX 5090 Laptop**.
- Deleted the 0.2.13-era history bullet that still advertised a 262144 context.

Kept on purpose: `appVersion: "0.2.20"`, image tag `0.2.20-cuda13-amd64-repo`, and the listing's `ENGINE_ARGS` default `--context 262144 --parallel 1`. Those are the shipped public configuration; the engine self-sizes that request to 131072 on this card, which is exactly what the notes state.

## Verified on the host running this chart
- App upgraded 1.0.25 → 1.0.26 from the packaged chart: `State: running`, pod 3/3 Ready, **container restarts 0 over a 180 s soak**.
- Router chat probe returned the expected marker; the vision probe on a red square answered "red".
- Engine read inside the pod: `strata 0.2.20 (build 0.1.66)`, `/v1/models` reports `n_ctx=131072`.

## Scope
9 files: `Chart.yaml`, `OlaresManifest.yaml`, 7 locale manifests. Version 1.0.25 → 1.0.26. No template, image, resource, or engine-argument change.
