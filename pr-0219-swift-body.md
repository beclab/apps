
## What changes
- Strata app **0.2.19**, engine **0.1.65**, image `docker.io/mushrxxm/strata:0.2.19-cuda13-amd64-repo` (CUDA 13.0, archs 75;86;89;120 — sm_120/Blackwell included, engine `BUILD.json` sha256-verified against the release digest).
- Model, quantisation (GSQ-RCO IQ3_S), vision input, drafter, storage and all saved settings are unchanged. This is an engine/app version bump.

## Why users will notice
0.2.19 makes Qwen3.8-Flash-Next faster **with no environment variables set**:

| Card | Prefill | Decode |
|---|---|---|
| RTX 5090 32 GB | **+76 %** (first token 2.91x sooner) | 161.6 tok/s (+19 %) |
| RTX PRO 5000 72 GB | +72 % | 265.3 tok/s at 8K agentic (+28 %) |
| RTX 4090 | +39 % | +20–31 % |
| RX 7900 XT | 1.44–2.10x | +17–22 % |

## Context sizing (disclosed in the upgrade notes, all 7 locales)
The 0.1.65 setup sizes the running context to the card instead of always taking `--context 262144`: on a 32 GB RTX 5090 the engine reports **131072** (`max_model_len`/`n_ctx` from `/v1/models`) and `parallel: 3`. The chart still passes `--context 262144 --parallel 1 --resident-budget-gib 48 --kv int8 --kv-streaming auto --vram-reserve-mib 1024`; the engine clamps it to what the card holds. The listing text therefore says the context is sized to the card rather than promising a fixed 262K.

## Files touched (10)
`Chart.yaml` (appVersion 0.2.19, version 1.0.23), `values.yaml` (image tag), `OlaresManifest.yaml` (`metadata.version`, `spec.upgradeDescription`), and `spec.upgradeDescription` in all **7** locales (`de-DE en-US es-ES fr-FR it-IT ja-JP zh-CN`). `fullDescription` bodies are byte-identical to `main`.

## Verification on an RTX 5090 (Olares)
- Promotion 1.0.22 → 1.0.23 with rollback artifact packaged first.
- Engine healthy **30 s** after the fresh pod; **360 s soak, restarts = 0**.
- Router chat gate returned the version marker (`OK-0.2.19`); red-square vision gate returned **Red** (image input intact).
- DFlash2 drafter active at first boot (`--draft dflash2 --draft-model .../qwen3.8-flash-next-dflash2.q4_0-selq4.pack`), no relaunch needed.
- In-engine version: `strata 0.2.19 (build 0.1.65; python 3.12.15)`.
- All 7 locale files parse as YAML (`yaml.safe_load`), one-line `upgradeDescription`, `fullDescription` intact.

## Note for reviewers
The new `strata-inkling` engine in 0.2.19 targets Thinking Machines Inkling 2 Mini and is **not** part of this app; nothing here claims it.
