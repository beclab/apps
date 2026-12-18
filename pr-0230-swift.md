## What changes

- App/Terminal 0.2.29 → 0.2.30, Control 0.1.77 → 0.1.79. The Qwen, Inkling and Ling engines stay at 0.1.73 (the 0.2.25 build): upstream 0.2.30 states "The other engine families (Flash-Next, Ling, Inkling, HY4, DeepSeek) are carried over unchanged" — its new Qwen4-family engines (q4-lite 0.1.79) and the Qwen4 v3 model files are a separate package this listing does not carry.
- Image `docker.io/mushrxxm/strata:0.2.29-cuda13-amd64-repo` → `docker.io/mushrxxm/strata:0.2.30-cuda13-amd64-repo` — self-built from upstream v0.2.30 (commit 68d642db5) with the same offline recipe that produced 0.2.24–0.2.29 (build pins verified unchanged v0.2.29..v0.2.30: package_terminal.py, wheel lock, requirements, llama.cpp commit), engine package unchanged, verified anonymously pullable.
- `upgradeDescription` updated in all 7 locales from the upstream 0.2.30 release notes: the update-after-a-crash fix (the known issue of 0.2.29 — a dead process's left-over harness.pid no longer blocks Update, and a failed pause no longer leaves the agent paused), and the community Terminal/GUI fixes that touch this app's surfaces (a server whose engine died is restarted, LAN addresses in the Terminal monitor/Desktop sharing, Direct Chat sampling defaults, chat-compaction effort check, unreadable picture turn fallback, Unicode-only workspace skills, tuning held values).
- Version 1.0.33 → 1.0.34.

## Verified on the host

The same chart content is installed on the reference host through the upload bucket (strataqwen38swift 1.0.33, stopped on the 0.2.30 image — it boots 0.2.30 on next resume). The upgrade ran non-disruptively (the RTX 5090 was held by a sibling Basalt-lane app), so the live-swap gate chain did not run; the image passed its in-image smoke (`strata 0.2.30 (build 0.1.79; python 3.12.15)`, engine BUILD.json 0.1.73 / CUDA 13.0, archs sm_75/86/89/120) and is built offline from the tagged source with pinned wheels and an unchanged engine package.

## Scope

Files under `strataqwen38swift/` only: `Chart.yaml`, `OlaresManifest.yaml`, `values.yaml`, 7 locale manifests. No templates, assets, or `owners` changes.

The sibling PR for `strataqwen38iq3sv3` (0.0.39) carries the same change; reviewers may review one and skim the rest.