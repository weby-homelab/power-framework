#!/usr/bin/env python3
"""Content-free BGE-M3 ONNX accelerator micro-benchmark.

Compares local CPU and available GPU/NPU ONNX Runtime execution providers
(OpenVINO GPU legacy vs FP16 + cache + bucketed length-sorted batching,
OpenVINO CPU, ORT CPU, CUDA, ROCm, DirectML) using deterministic synthetic
inputs and verifying cosine equivalence against FP32 CPU vectors.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from power_framework.core.utils import get_cpu_worker_limit
from power_framework.experimental.embeddings import (
    BGE_M3_PINNED_REPO,
    BGE_M3_PINNED_REVISION,
    _openvino_gpu_accessible,
)

_SYNTHETIC_SENTENCE = (
    "Intel Iris Xe Graphics OpenVINO ONNX Runtime BGE-M3 dense vector "
    "embeddings benchmark for local knowledge vault indexing and semantic search. "
)


@dataclass(frozen=True)
class ArmSpec:
    """One benchmark arm configuration."""

    name: str
    providers: list[object]
    sorted_batches: bool
    pad_multiple: int | None


@dataclass
class ArmResult:
    """Measured telemetry for a single benchmark arm."""

    name: str
    bound_provider: str
    init_seconds: float
    warmup_seconds: float
    run_seconds: float
    chunks_per_second: float
    speedup_vs_ort_cpu: float | None
    cosine_min_vs_fp32: float | None
    cosine_mean_vs_fp32: float | None
    temp_before_c: float | None
    temp_after_c: float | None


def _read_tcpu_celsius() -> float | None:
    """Read Linux TCPU thermal zone if available; returns None otherwise."""
    thermal_root = Path("/sys/class/thermal")
    if not thermal_root.is_dir():
        return None
    for zone in sorted(thermal_root.glob("thermal_zone*")):
        try:
            if (zone / "type").read_text(encoding="utf-8").strip() == "TCPU":
                return round(int((zone / "temp").read_text(encoding="utf-8").strip()) / 1000.0, 1)
        except (OSError, ValueError):
            continue
    return None


def _resolve_bge_m3_snapshot() -> Path:
    """Locate the cached canonical BGE-M3 ONNX snapshot without network egress."""
    cache_override = os.getenv("HF_HUB_CACHE")
    if cache_override:
        cache_root = Path(cache_override).expanduser()
    elif hf_home := os.getenv("HF_HOME"):
        cache_root = Path(hf_home).expanduser() / "hub"
    elif xdg_cache := os.getenv("XDG_CACHE_HOME"):
        cache_root = Path(xdg_cache).expanduser() / "huggingface" / "hub"
    else:
        cache_root = Path.home() / ".cache" / "huggingface" / "hub"

    repo_dir = f"models--{BGE_M3_PINNED_REPO.replace('/', '--')}"
    snap = cache_root / repo_dir / "snapshots" / BGE_M3_PINNED_REVISION
    if not (snap / "model.onnx").is_file() or not (snap / "tokenizer.json").is_file():
        raise FileNotFoundError(
            f"Cached BGE-M3 ONNX snapshot not found at {snap}. "
            "Prefetch or run 'power sync' once before benchmarking."
        )
    return snap


def _build_synthetic_chunks(count: int, seed: int = 42) -> list[str]:
    """Generate deterministic mixed-length synthetic chunks (content-free)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    repeats = rng.integers(1, 16, size=count).tolist()
    return [f"Chunk {idx}: {_SYNTHETIC_SENTENCE * n}" for idx, n in enumerate(repeats)]


def _available_arms(available: set[str], threads: int, ov_cache_dir: str) -> list[ArmSpec]:
    """Assemble benchmark arms matching the host's available ORT providers."""
    arms: list[ArmSpec] = [
        ArmSpec(
            name="ORT CPU (baseline, unsorted)",
            providers=[("CPUExecutionProvider", {"arena_extend_strategy": "kSameAsRequested"})],
            sorted_batches=False,
            pad_multiple=None,
        )
    ]
    if "OpenVINOExecutionProvider" in available:
        arms.append(
            ArmSpec(
                name=f"OpenVINO CPU ({threads} thr, sorted+bucket64)",
                providers=[
                    (
                        "OpenVINOExecutionProvider",
                        {"device_type": "CPU", "num_of_threads": str(threads)},
                    )
                ],
                sorted_batches=True,
                pad_multiple=64,
            )
        )
        if _openvino_gpu_accessible():
            arms.append(
                ArmSpec(
                    name="OpenVINO GPU (legacy, unsorted)",
                    providers=[("OpenVINOExecutionProvider", {"device_type": "GPU"})],
                    sorted_batches=False,
                    pad_multiple=None,
                )
            )
            arms.append(
                ArmSpec(
                    name="OpenVINO GPU (FP16+cache+sorted+bucket64)",
                    providers=[
                        (
                            "OpenVINOExecutionProvider",
                            {
                                "device_type": "GPU",
                                "precision": "FP16",
                                "cache_dir": ov_cache_dir,
                            },
                        )
                    ],
                    sorted_batches=True,
                    pad_multiple=64,
                )
            )
    for ep_name, label in (
        ("CUDAExecutionProvider", "CUDA GPU (sorted+bucket64)"),
        ("ROCMExecutionProvider", "ROCm GPU (sorted+bucket64)"),
        ("DmlExecutionProvider", "DirectML GPU (sorted+bucket64)"),
    ):
        if ep_name in available:
            arms.append(
                ArmSpec(
                    name=label,
                    providers=[(ep_name, {"device_id": 0})]
                    if ep_name != "DmlExecutionProvider"
                    else [ep_name],
                    sorted_batches=True,
                    pad_multiple=64,
                )
            )
    return arms


def _run_arm(
    ort: Any,
    tokenizer: Any,
    model_path: Path,
    texts: list[str],
    spec: ArmSpec,
    *,
    batch_size: int,
    threads: int,
) -> tuple[ArmResult, Any]:
    """Execute one benchmark arm and return telemetry plus normalized vectors."""
    import numpy as np

    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    first_provider = spec.providers[0]
    expected_provider = str(
        first_provider[0] if isinstance(first_provider, tuple) else first_provider
    )
    if expected_provider.casefold() != "cpuexecutionprovider":
        so.add_session_config_entry("session.disable_cpu_ep_fallback", "1")

    t0 = time.perf_counter()
    session = ort.InferenceSession(str(model_path), providers=spec.providers, sess_options=so)
    init_s = time.perf_counter() - t0
    bound = session.get_providers()
    bound_provider = str(bound[0]) if bound else "unknown"
    if bound_provider.casefold() != expected_provider.casefold():
        raise RuntimeError(
            f"Benchmark arm {spec.name!r} requested {expected_provider} but bound {bound}"
        )
    disable_fallback = getattr(session, "disable_fallback", None)
    if callable(disable_fallback):
        disable_fallback()

    if spec.pad_multiple and spec.pad_multiple > 1:
        tokenizer.enable_padding(pad_to_multiple_of=spec.pad_multiple)
    else:
        tokenizer.enable_padding()

    warm_enc = tokenizer.encode_batch(texts[: min(batch_size, len(texts))])
    tw0 = time.perf_counter()
    session.run(
        ["dense_vecs"],
        {
            "input_ids": np.array([e.ids for e in warm_enc], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in warm_enc], dtype=np.int64),
        },
    )
    warm_s = time.perf_counter() - tw0

    order = (
        sorted(range(len(texts)), key=lambda idx: len(texts[idx]))
        if spec.sorted_batches
        else list(range(len(texts)))
    )
    out_vecs: list[Any] = [None] * len(texts)
    temp_before = _read_tcpu_celsius()
    t1 = time.perf_counter()
    for start in range(0, len(order), batch_size):
        idxs = order[start : start + batch_size]
        enc = tokenizer.encode_batch([texts[idx] for idx in idxs])
        raw = session.run(
            ["dense_vecs"],
            {
                "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
            },
        )[0]
        arr = np.asarray(raw, dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        arr = arr / norms
        for orig_idx, vec in zip(idxs, arr, strict=True):
            out_vecs[orig_idx] = vec
    run_s = time.perf_counter() - t1
    temp_after = _read_tcpu_celsius()
    post_bound = session.get_providers()
    post_provider = str(post_bound[0]) if post_bound else "unknown"
    if post_provider.casefold() != bound_provider.casefold():
        raise RuntimeError(
            f"Benchmark arm {spec.name!r} fell back from {bound_provider} to {post_provider}"
        )

    del session
    stacked = np.stack(out_vecs)
    result = ArmResult(
        name=spec.name,
        bound_provider=bound_provider,
        init_seconds=round(init_s, 3),
        warmup_seconds=round(warm_s, 3),
        run_seconds=round(run_s, 3),
        chunks_per_second=round(len(texts) / max(run_s, 1e-6), 2),
        speedup_vs_ort_cpu=None,
        cosine_min_vs_fp32=None,
        cosine_mean_vs_fp32=None,
        temp_before_c=temp_before,
        temp_after_c=temp_after,
    )
    return result, stacked


def run_benchmark(
    *, chunks: int = 32, batch_size: int = 8, threads: int | None = None
) -> dict[str, Any]:
    """Run all locally available BGE-M3 arms and return a content-free report."""
    if chunks <= 0:
        raise ValueError("chunks must be > 0")
    if batch_size <= 0:
        raise ValueError("batch_size must be > 0")
    if threads is not None and threads <= 0:
        raise ValueError("threads must be > 0")

    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    effective_threads = threads if threads is not None else get_cpu_worker_limit()
    snap = _resolve_bge_m3_snapshot()
    tokenizer = Tokenizer.from_file(str(snap / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    texts = _build_synthetic_chunks(chunks)

    available = set(ort.get_available_providers())
    results: list[ArmResult] = []
    baseline_vecs: Any = None
    baseline_run_s: float | None = None

    with tempfile.TemporaryDirectory(prefix="power-ov-bench-") as ov_cache:
        for spec in _available_arms(available, effective_threads, ov_cache):
            result, vecs = _run_arm(
                ort,
                tokenizer,
                snap / "model.onnx",
                texts,
                spec,
                batch_size=batch_size,
                threads=effective_threads,
            )
            if baseline_vecs is None:
                baseline_vecs = vecs
                baseline_run_s = result.run_seconds
                result.speedup_vs_ort_cpu = 1.0
                result.cosine_min_vs_fp32 = 1.0
                result.cosine_mean_vs_fp32 = 1.0
            else:
                if baseline_run_s and result.run_seconds > 0:
                    result.speedup_vs_ort_cpu = round(baseline_run_s / result.run_seconds, 2)
                cos = np.sum(baseline_vecs * vecs, axis=1)
                result.cosine_min_vs_fp32 = round(float(cos.min()), 6)
                result.cosine_mean_vs_fp32 = round(float(cos.mean()), 6)
            results.append(result)

    return {
        "schema_version": "power.embed-accelerator-bench.v1",
        "content_free": True,
        "synthetic": True,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "onnxruntime_version": getattr(ort, "__version__", "unknown"),
            "available_providers": sorted(available),
            "openvino_gpu_accessible": _openvino_gpu_accessible()
            if sys.platform == "linux"
            else None,
        },
        "parameters": {
            "model": f"{BGE_M3_PINNED_REPO}@{BGE_M3_PINNED_REVISION}",
            "chunks": chunks,
            "batch_size": batch_size,
            "threads": effective_threads,
        },
        "arms": [asdict(r) for r in results],
    }


def _format_markdown(report: dict[str, Any]) -> str:
    """Format benchmark report as a Markdown summary table."""
    lines = [
        "| Arm | Bound Provider | Init (s) | Warmup (s) | Run (s) | Throughput (ch/s) | Speedup vs ORT CPU | Min Cosine vs FP32 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    lines.extend(
        f"| {arm['name']} | `{arm['bound_provider']}` | "
        f"{arm['init_seconds']:.2f} | {arm['warmup_seconds']:.2f} | "
        f"{arm['run_seconds']:.2f} | {arm['chunks_per_second']:.2f} | "
        f"{arm['speedup_vs_ort_cpu']:.2f}x | {arm['cosine_min_vs_fp32']:.6f} |"
        for arm in report["arms"]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark BGE-M3 ONNX accelerators")
    parser.add_argument("--chunks", type=int, default=32, help="Number of synthetic chunks")
    parser.add_argument("--batch-size", type=int, default=8, help="Inference batch size")
    parser.add_argument("--threads", type=int, default=None, help="CPU intra-op thread count")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output path")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown table")
    args = parser.parse_args()
    if args.chunks <= 0:
        parser.error("--chunks must be > 0")
    if args.batch_size <= 0:
        parser.error("--batch-size must be > 0")
    if args.threads is not None and args.threads <= 0:
        parser.error("--threads must be > 0")

    report = run_benchmark(chunks=args.chunks, batch_size=args.batch_size, threads=args.threads)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.markdown:
        print(_format_markdown(report))
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
