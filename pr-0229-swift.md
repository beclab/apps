## What changes

- App/Terminal 0.2.28 → 0.2.29, Control 0.1.75.0 → 0.1.77. The Qwen, Inkling and Ling engines stay at 0.1.73 (the 0.2.25 build): upstream 0.2.29 moves Control and the app/Terminal, and its new Qwen4-family engines (q4-lite 0.1.77) are a separate package this listing does not carry.
- Image `docker.io/mushrxxm/strata:0.2.28-cuda13-amd64-repo` → `docker.io/mushrxxm/strata:0.2.29-cuda13-amd64-repo` — self-built from upstream v0.2.29 (commit 3f72fa282) with the same offline recipe that produced 0.2.24–0.2.28, engine package unchanged, verified anonymously pullable.
- `upgradeDescription` updated in all 7 locales from the upstream 0.2.29 release notes: the empty-answer parser fix (serve side — a code fence glued to the end of thinking no longer swallows the reply), Terminal settings persistence (profile values, thinking level, per-engine hashing), model-file scan improvements, and the download-source choice.
- Version 1.0.32 → 1.0.33.

## Verified on the host

The same chart content is installed on the reference host through the upload bucket (strataqwen38swift 1.0.32, stopped on the 0.2.29 image — it boots 0.2.29 on next resume; the 0.2.28 image of this listing ran and served through Router on the same host). The image is built offline from the tagged source with pinned wheels and a sha-checked engine package.

## Scope

Files under `strataqwen38swift/` only: `Chart.yaml`, `OlaresManifest.yaml`, `values.yaml`, 7 locale manifests. No templates, assets, or `owners` changes.

The sibling PR for `strataqwen38iq3sv3` (0.0.38) carries the same change; reviewers may review one and skim the rest.