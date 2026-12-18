## What changes
The new official Strata mark — the three-layer icon the Inkling-2-Mini SQ-20 / IQ3_S and Hy4-Flash listings already use — replaces the older `strata_qwen.png`. All four `icon:` fields (app metadata + the entrance shortcuts) now point at `https://app.cdn.olares.com/appstore/strata/icon.png` (on the Olares app CDN, last modified 27 November, the day v0.2.23 shipped).

No version-content change: `appVersion: "0.2.23"` and image tag `0.2.23-cuda13-amd64-repo` stay as released.

## Verified on the host running the sibling chart
The same icon-swap upgrade was applied on the host: the sibling `strataqwen38iq3sv3` 0.0.31 → 0.0.32 copy-only upgrade was green — `State: running`, strata container ready, restarts frozen at 0 over a **180 s soak**, Router chat gate echoed its marker. This chart (1.0.27 → 1.0.28) was applied on the same host as a stopped-state upgrade without incident.

## Scope
2 files: `Chart.yaml` (version 1.0.27 → 1.0.28), `OlaresManifest.yaml` (4 icon URLs + listing version). No templates, resources, engine args, or locale text change.
