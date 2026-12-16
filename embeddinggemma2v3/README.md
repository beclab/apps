# embeddinggemma2v3

Olares app serving [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2) — Google DeepMind's multimodal
embedding model (text, code, images, video and audio mapped into one shared 768-dimensional space, Matryoshka
truncatable down to 128 dimensions, 8,192-token context) — on ONNX Runtime.

## Workloads

| Deployment | Role |
|------------|------|
| `embeddinggemma2v3` (= appid / `Release.Name`) | embed-server engine (internal `http://embed:8080`) |
| `llminit` | llm-init (`ENGINE_KIND=embed`): weights download + API proxy (8090) |

## API paths

| Entrance | Target | Notes |
|----------|--------|-------|
| embedclient / embedapi / shared entrance | `download-svc:8090` | llm-init proxies `/v1/embeddings` to the engine |
| async media tasks | `/v1/embedding-tasks` | audio, video and interleaved media |

## Accelerator → image mapping

| Mode | Docker image |
|------|--------------|
| `cpu` | `docker.io/beclab/embed-server:4e80c4e-onnx-cpu` (amd64/arm64) |

CPU-only for now: the pinned engine revision publishes ONNX CPU images only. GPU (CUDA) and OpenVINO (intel)
variants are intentionally omitted until engine builds exist for this revision.

## Model source (llm-init)

- Weights: `onnx-community/embeddinggemma-2-ONNX` (Apache-2.0 export of `google/embeddinggemma-2`)
- Default serving precision: int8 (`EG2_DTYPE=q8`, ~850 MB on disk); selectable via `EG2_DTYPE`:
  fp32 / fp16 / q8 / q4 / q4f16
- Benchmarked on CPU: q8 reproduces FP32 top-1 retrieval on the test set (cosine fidelity ≥ 0.9993)

## License

- Base model: Gemma Terms of Use (<https://ai.google.dev/gemma/terms>)
- ONNX export: Apache-2.0