# POWER 3.7.17 — Cross-Server ONNX Accelerator Auto-Selection, OpenVINO FP16, and Length-Bucketed Batching

This maintenance release builds on [POWER 3.7.16](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.16) under the
`core-cli-mcp-v1` publication profile (Linux wheel, source distribution,
hash-pinned native requirements, package SBOM, manifest, checksums, acceptance
evidence, and release receipt; no Web container image is published by this
release, while Web source stays in the repository).

## Highlights

- **Cross-server ONNX `auto` selection & graceful fallback:** `select_onnx_providers`
  and `create_onnx_session` inspect Linux `/dev/dri/renderD*` permissions and
  Intel PCI vendor `0x8086` (`/sys/class/drm/renderD*/device/vendor`) when
  selecting `OpenVINOExecutionProvider` in `auto` mode — choosing `GPU` when an
  Intel GPU render node is accessible and `CPU` (bounded `num_of_threads`) on
  headless CPU hosts/containers. On `auto` session-creation errors on GPU,
  POWER automatically falls back to OpenVINO `CPU` and then
  `CPUExecutionProvider`, while explicit accelerator modes (`openvino`,
  `cuda`, `rocm`, `directml`) remain strictly fail-closed.
- **OpenVINO GPU `FP16` + persistent kernel cache:** OpenVINO GPU targets
  default to `precision="FP16"` (overridable via `POWER_OPENVINO_PRECISION`) and
  `cache_dir="$XDG_CACHE_HOME/power-framework/openvino"` (overridable via
  `POWER_OPENVINO_CACHE_DIR`).
- **Length-sorted bucketed batching:** `BGEM3OnnxManager.embed_batch`,
  `BGEM3Reranker.rerank`, and `index_sync._embed_and_store` stably group inputs
  by length while preserving exact output order and pad batches to multiples of
  `POWER_EMBED_PAD_MULTIPLE` (default `64`).
- **Reproducible benchmark & bilingual evidence:** adds
  `scripts/benchmark_embed_accelerators.py` plus bilingual benchmark reports
  (`docs/benchmarks/embedding-accelerators.md` and `.ua.md`). On an `i7-1165G7`
  + Intel Iris Xe host (32 synthetic mixed-length chunks, `batch_size=8`),
  OpenVINO GPU (`FP16` + cache + sorted + bucketed) measured **5.36 ch/s**
  (**6.34×** over `CPUExecutionProvider` at `0.85 ch/s`, with
  `cosine_min=0.999740`, `cosine_mean=0.999931`).
- **Bilingual README & skill drift alignment:** aligns `README.md`,
  `README.ua.md`, OpenVINO guides, API docs, skills, and release metadata to
  `v3.7.17`.

## Guides & Evidence

- [Getting Started](https://github.com/weby-homelab/power-framework/blob/v3.7.17/docs/getting-started.md) — hash-pinned `v3.7.17` installation
  and `power` / `power-mcp` launchers
- [Intel iGPU with OpenVINO](https://github.com/weby-homelab/power-framework/blob/v3.7.17/docs/guides/openvino.md) — automatic Intel GPU detection,
  `FP16`, kernel caching, and explicit fail-closed options
- [Embedding Accelerator Benchmark](https://github.com/weby-homelab/power-framework/blob/v3.7.17/docs/benchmarks/embedding-accelerators.md) —
  Iris Xe iGPU vs CPU measurements and thermal SoC analysis

Verify `SHA256SUMS` with GitHub's build-provenance attestation before checking
the downloaded assets against it.
