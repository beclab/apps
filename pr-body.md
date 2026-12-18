### What this app is

A model application that runs **Qwen3.8-Flash-Next** in ISTA-DASLab's **GSQ-RCO IQ3_S** GGUF quantization locally, via the [Strata](https://github.com/Niko1221/Strata) inference engine (MIT) and Olares Model Console (llm-init). Text + image input, thinking and tool calling through Olares Router, and the bundled Strata web UI (Chat and Statistics) as a second entrance.

- App id / folder: `strataqwen38iq3sv3`
- Chart version: `0.0.10` (matches PR title)
- Image: `docker.io/mushrxxm/strata:0.2.11-cuda13-amd64-repo` — public, single-arch amd64. Built from the upstream `v0.2.11` tag following the project's own `docker/build.sh` instructions, with the release's `strata-engine-0.1.57-linux-x86_64-cuda-cuda13` package verified against the release SHA256SUMS. The packaged `setup.py` hashes identical to the `v0.2.11` tag file.

### Provenance and scope

- Runs today on a real Olares node (RTX 5090 Laptop, 94 GiB RAM) and reaches `running` with the default engine args (`--context 262144 --parallel 1 --kv int8`), vision encoder on CPU.
- `supportArch: [amd64]` only — honest for this image; no arm64 build exists.
- Hardware expectations are stated in the listing copy (AVX2 CPU, NVIDIA R580+, preset tuned for a 96 GiB host, first start downloads ~84 GB).
- Licenses declared: model (Qwen Community License 1.0), quantization (Apache-2.0, ISTA-DASLab), engine (MIT, Niko1221). Developer attribution: upstream authors; the packager appears only as submitter/owner.
- No credentials committed: the only Secret is created from the platform's system HF token env when the installer configures one; verified by grep sweep.

### Locales

`en-US, zh-CN, de-DE, es-ES, fr-FR, it-IT, ja-JP` — each locale file carries only the four supported copy fields; upgrade notes omitted (first listing).

### Verified before submitting

- `olares-cli chart lint` passes.
- Installs and reaches `running` on the submitter's Olares (1.12.7 line) at this exact version.
