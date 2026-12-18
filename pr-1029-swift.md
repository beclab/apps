# pr-1029-swift.md — fill VERIFY lines after promote gates pass

## What ships
Strata **0.2.24** with the Linux Qwen engine at **0.1.72** (control 0.1.72; the CUDA 13 x86_64 engine asset `strata-engine-0.1.72-linux-x86_64-cuda-cuda13.tar.gz`, sha256 `76cfe4a0…c695be`, verified at build time). Built from the upstream `v0.2.24` tag in this chart's standard source-build pipeline and pushed as `mushrxxm/strata:0.2.24-cuda13-amd64-repo`.

What 0.2.24 brings to this app's users:
- **Thinking-level chats answer faster in multi-slot chats** — a follow-up request reuses the chat's prompt instead of re-reading it: first token in **0.8 s** where it took 6.6 s (SQ-20, 15.5 K-token chat).
- **`--deterministic` for the Qwen engines** (`STRATA_DETERMINISTIC=1`) — the same prompt gives the same answer every run. Off by default; decode ~2 % lower with it on.
- **Long prompts on cards with little free video memory** — the first K/V cache of a request grows through CUDA virtual memory with no copy; a request the card truly cannot hold is refused with the token count it can hold.
- **Redesigned app** (Liquid Glass look, Harness with memory that survives between chats, live tok/s in chat, task board) and archived chats are kept 7 days before deletion.
- Inkling 2 Mini stores its K/V cache in FP8 by default on NVIDIA (halves the cache) — engine-wide change, visible in the startup line; `--kv fp16` restores 0.2.23 behavior.

## Verified on the host running this chart
The copy-only bump 1.0.28 → 1.0.29 was applied live on this host: `State: running`, engine healthy on the fresh pod after **45 s** (exec probe).
**360 s soak clean** — state running, restarts frozen at 0, strata container ready throughout.
Router chat gate echoed `OK-0.2.24` and the vision gate answered "Red" (red-square image). Engine truth from the running pod: `strata 0.2.24 (build 0.1.72)`, context self-sized to 131072 on this card, DFlash2 drafter active at first boot (`--spec 8`).

## Scope
Version + image bump only (`appVersion` 0.2.23 → 0.2.24, image tag `0.2.23-cuda13-amd64-repo` → `0.2.24-cuda13-amd64-repo`, listing changelog bullets in all locales). No template, resource, entrance, icon, or GPU-arg changes.
