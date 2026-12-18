
## What changes
- Strata app **0.2.19**, engine **0.1.65**, image `docker.io/mushrxxm/strata:0.2.19-cuda13-amd64-repo` (CUDA 13.0, archs 75;86;89;120 — sm_120/Blackwell included; engine tarball sha256-verified against the release digest).
- Model (Qwen3.8-Flash-Next GSQ-RCO **IQ3_S**), drafter, storage and all saved settings are unchanged. Engine version bump only.

## Why users will notice
0.2.19 speeds Qwen3.8-Flash-Next up **with no environment variables set**: RTX 5090 prefill **+76 %** (first token 2.91x sooner) and decode 161.6 tok/s (+19 %); RTX PRO 5000 72 GB prefill +72 % and 265.3 tok/s on 8K agentic decode (+28 %); RTX 4090 prefill +39 %, decode +20–31 %; RX 7900 XT prefill 1.44–2.10x, decode +17–22 %.

## Context sizing (disclosed in the upgrade notes, all 7 locales)
The 0.1.65 setup sizes the running context to the card rather than always taking `--context 262144`: on a 32 GB RTX 5090 the engine reports **131072**. The chart keeps passing `--context 262144 --parallel 1 --resident-budget-gib 48 --kv int8 --kv-streaming auto --vram-reserve-mib 1024`; the engine clamps to the card. Upgrade notes state the sizing instead of promising a fixed 262K. No image-input claim is made for this app.

## Files touched (10)
`Chart.yaml` (appVersion 0.2.19, version 0.0.28), `values.yaml` (image tag), `OlaresManifest.yaml` (`metadata.version`, `spec.versionName` → "0.2.19", `spec.upgradeDescription`), and `spec.upgradeDescription` in all **7** locales (`de-DE en-US es-ES fr-FR it-IT ja-JP zh-CN`). `fullDescription` bodies are byte-identical to `main`.

## Verification on an RTX 5090 (Olares)
- 0.0.27 → 0.0.28 applied while the app stays **stopped** (failover standby); rollback artifact packaged first.
- Boot proof: resumed on a **new** model key (`8e61e0181f76f04334dd`), engine healthy and answering through Router — **no cache seeding needed** (the pinned `mmproj` + `.done` markers arrive with the new key), then stopped again and the driver role returned to the sibling app.
- All 7 locale files parse as YAML, one-line `upgradeDescription`, `fullDescription` intact.

## Note for reviewers
The new `strata-inkling` engine in 0.2.19 targets Thinking Machines Inkling 2 Mini and is **not** part of this app; nothing here claims it.
