from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import signal
import sys
import threading
import weakref
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, cast

from power_framework.core.egress import EgressOperation, validate_local_ollama_endpoint
from power_framework.core.model_policy import (
    ModelPolicyError,
    PreparedModel,
    acquire_model_files,
    force_model_offline,
    prepare_external_model,
    resolve_model,
    verify_model_files,
)
from power_framework.core.utils import get_cache_dir, get_cpu_worker_limit

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastembed import TextEmbedding

logger = logging.getLogger(__name__)

# Default embedding provider.
#
# POWER 3.0: the ONE canonical backend is **bge-m3** — BAAI/bge-m3 (1024d)
# served through DIRECT onnxruntime + tokenizers (class BGEM3OnnxManager),
# NOT through fastembed.
#
# Why direct onnxruntime and not fastembed?
#   * BGE-M3 is the only backend that ever produced strong UA<->EN retrieval
#     (MAR@5 = 0.573, v2.0.3-TEST-4; cross-lingual cosine ~0.64), vs MiniLM
#     0.208, Granite 0.000 (dead), Qwen3 (multi-GB arena / segfault).
#   * fastembed's custom-model registry (0.6.x-0.8.x) CANNOT resolve BGE-M3's
#     ONNX external-data layout — it raises "External data path does not exist"
#     and silently broke the embedder across 15 releases (DOC-DRIFT / B10).
#   * onnxruntime (a first-class dep now) loads the co-located
#     model.onnx + model.onnx.data with a TAMED BFCArena (R2 fix) at peak RSS
#     ~1.6 GB — inside the POWER 3.0 <=2 GB contract — and exposes
#     dense/sparse/colbert vectors for the Phase 3 late-interaction reranker.
#
# Legacy providers remain reachable for debugging only when their model identity
# is explicitly approved; none are the default anymore.
EMBED_PROVIDER = os.getenv("POWER_EMBED_PROVIDER", "bge-m3").lower()

# Number of threads used by the embedding engine. Strict 50% CPU Throttling Mandate:
# Never exceeds 50% of available CPU cores.
EMBED_NUM_THREADS = get_cpu_worker_limit(
    int(os.getenv("POWER_EMBED_NUM_THREADS", "2")) if os.getenv("POWER_EMBED_NUM_THREADS") else None
)

OLLAMA_EMBED_MODEL = os.getenv("POWER_OLLAMA_EMBED_MODEL") or "qwen3-embedding:0.6b"

FASTEMBED_MODEL = (
    os.getenv("POWER_EMBEDDING_MODEL")
    or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

# Qwen3 ONNX backend (qwen3-embed, no torch / no Ollama) — legacy opt-in.
QWEN3_EMBED_MODEL = os.getenv("POWER_QWEN3_EMBED_MODEL") or "n24q02m/Qwen3-Embedding-0.6B-ONNX"
# q4f16 ONNX by default; set to "n24q02m/Qwen3-Embedding-0.6B-ONNX" with
# POWER_QWEN3_EMBED_VARIANT to control which onnx file is used if needed.

# POWER 3.0 canonical BGE-M3 ONNX backend (direct onnxruntime, no fastembed).
# `aapot/bge-m3-onnx` ships a co-located model.onnx + model.onnx.data that
# onnxruntime resolves cleanly (unlike fastembed's registry). Dim is fixed 1024.
BGE_M3_ONNX_REPO = os.getenv("POWER_BGE_M3_ONNX_REPO", "aapot/bge-m3-onnx")
BGE_M3_ONNX_REVISION = os.getenv(
    "POWER_BGE_M3_ONNX_REVISION",
    "76a603396f5eb9f03ed51bbab8f4893fcea7b2fe",
)
BGE_M3_PINNED_REPO = "aapot/bge-m3-onnx"
BGE_M3_PINNED_REVISION = "76a603396f5eb9f03ed51bbab8f4893fcea7b2fe"
BGE_M3_FILE_SHA256 = {
    "model.onnx": "138d09ae2920b7e8731f01cba6b5ad996fd64bdfe34971e2d22ecbcf322e25b1",
    "model.onnx.data": "cfa52ffdb65db76612d6c3ad92130221822f613004113e8c0af18c5eab81a81d",
    "tokenizer.json": "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
}
BGE_M3_DIM = 1024

_FASTEMBED_INIT_LOCK = threading.Lock()
_QWEN3_INIT_LOCK = threading.Lock()
_BGE_M3_INIT_LOCK = threading.Lock()


def _configured_bge_identity() -> tuple[str, str]:
    """Read the BGE repository and revision at loader/probe time."""
    return (
        os.getenv("POWER_BGE_M3_ONNX_REPO") or BGE_M3_PINNED_REPO,
        os.getenv("POWER_BGE_M3_ONNX_REVISION") or BGE_M3_PINNED_REVISION,
    )


def dense_embedding_ready() -> tuple[bool, str]:
    """Report whether the canonical dense runtime is locally ready, read-only.

    This probe never imports an optional backend, downloads a model, or creates
    a cache directory. It is used by the ``auto`` retrieval profile to keep a
    missing optional install or model snapshot on the FTS path.
    """
    if os.getenv("POWER_EMBED_PROVIDER", EMBED_PROVIDER).lower() != "bge-m3":
        return False, "non_canonical_provider"
    repo, revision = _configured_bge_identity()
    required_files = ("model.onnx", "model.onnx.data", "tokenizer.json")
    try:
        spec = resolve_model(
            operation=EgressOperation.EMBEDDINGS,
            repo=repo,
            revision=revision,
            provider="bge-m3-onnx",
            required_files=required_files,
            canonical_repo=BGE_M3_PINNED_REPO,
            canonical_revision=BGE_M3_PINNED_REVISION,
            canonical_provider="bge-m3-onnx",
            canonical_license="MIT",
            canonical_hashes=BGE_M3_FILE_SHA256,
            custom_license="MIT",
        )
    except ModelPolicyError:
        return False, "model_approval_required"
    required_modules = ("onnxruntime", "huggingface_hub", "tokenizers", "numpy")

    def module_available(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            # A partially installed or deliberately blocked optional package is
            # a degraded capability, not an error in the FTS baseline.
            return False

    if any(not module_available(name) for name in required_modules):
        return False, "optional_dependency_missing"

    cache_override = os.getenv("HF_HUB_CACHE")
    if cache_override:
        cache_root = Path(cache_override).expanduser()
    else:
        hf_home = os.getenv("HF_HOME")
        if hf_home:
            cache_root = Path(hf_home).expanduser() / "hub"
        else:
            xdg_cache = os.getenv("XDG_CACHE_HOME")
            cache_root = (
                Path(xdg_cache).expanduser() / "huggingface" / "hub"
                if xdg_cache
                else Path.home() / ".cache" / "huggingface" / "hub"
            )
    snapshot = cache_root / f"models--{repo.replace('/', '--')}" / "snapshots" / revision
    required_files = ("model.onnx", "model.onnx.data", "tokenizer.json")
    if any(not (snapshot / filename).is_file() for filename in required_files):
        return False, "model_snapshot_missing"
    try:
        verify_model_files(
            spec,
            {filename: str(snapshot / filename) for filename in required_files},
        )
    except ModelPolicyError:
        return False, "model_snapshot_integrity_failed"
    return True, "ready"


def _preload_gpu_runtime(ort: Any) -> None:
    """Load pip-owned GPU DLLs before asking ONNX Runtime about providers."""
    preload = getattr(ort, "preload_dlls", None)
    if preload is None:
        return
    try:
        preload()
    except Exception as exc:  # pragma: no cover - defensive backend boundary
        logger.warning("onnxruntime.preload_dlls() failed: %s", exc)


_DEVICE_ID_PROVIDERS = frozenset({"cudaexecutionprovider", "rocmexecutionprovider"})
_DEFAULT_PAD_MULTIPLE = 64


def _pad_bucket_multiple() -> int:
    """Return sequence padding multiple (64 by default; 0 or 1 disables bucketing)."""
    raw = os.getenv("POWER_EMBED_PAD_MULTIPLE")
    if raw is None:
        return _DEFAULT_PAD_MULTIPLE
    stripped = raw.strip()
    if not stripped:
        raise ValueError("invalid_power_embed_pad_multiple:empty")
    try:
        value = int(stripped)
    except ValueError as exc:
        raise ValueError(f"invalid_power_embed_pad_multiple:{stripped}") from exc
    if value < 0:
        raise ValueError(f"invalid_power_embed_pad_multiple:{value}")
    return value


def _enable_bucketed_padding(tokenizer: Any) -> None:
    """Enable padding rounded to a bucket multiple when supported by the tokenizer."""
    multiple = _pad_bucket_multiple()
    if multiple > 1:
        try:
            tokenizer.enable_padding(pad_to_multiple_of=multiple)
            return
        except TypeError:
            pass
    tokenizer.enable_padding()


def _openvino_gpu_accessible() -> bool:
    """Return True when an Intel GPU render node is accessible on this host."""
    if sys.platform != "linux":
        return True
    dri_dir = Path("/dev/dri")
    if not dri_dir.is_dir():
        return False
    for node in sorted(dri_dir.glob("renderD*")):
        if not os.access(node, os.R_OK | os.W_OK):
            continue
        vendor_path = Path("/sys/class/drm") / node.name / "device" / "vendor"
        if not vendor_path.is_file():
            continue
        try:
            vendor = vendor_path.read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        if vendor != "0x8086":
            continue
        return True
    return False


def _openvino_cpu_threads() -> str:
    """Return bounded thread count string for OpenVINO CPU execution."""
    return str(max(1, min(EMBED_NUM_THREADS, get_cpu_worker_limit())))


def requested_device(env_var: str = "POWER_EMBED_DEVICE") -> str:
    """Return the normalized device mode for an embedding or reranker session."""
    value = os.getenv(env_var)
    if value is None and env_var != "POWER_EMBED_DEVICE":
        value = os.getenv("POWER_EMBED_DEVICE")
    return (value or "auto").strip().lower()


def _resolve_provider_name(candidate: str, available: set[str]) -> str | None:
    """Resolve an ORT provider name case-insensitively against the build."""
    if candidate in available:
        return candidate
    lowered = candidate.casefold()
    return next((name for name in available if name.casefold() == lowered), None)


def _provider_name(provider: object) -> str:
    """Extract a provider name from ORT's tuple or string configuration."""
    return str(provider[0]) if isinstance(provider, tuple) else str(provider)


def verify_bound_provider(session: Any, providers: list[object], env_var: str) -> str:
    """Return the active provider and fail closed on an explicit mismatch.

    ``get_available_providers()`` describes compiled support, while
    ``InferenceSession.get_providers()`` describes what actually loaded. Auto
    mode may bind CPU; an explicit mode must bind the requested provider.
    """
    bound = list(session.get_providers())
    actual = bound[0] if bound else "unknown"
    requested = requested_device(env_var)
    logger.info("ONNX Runtime device=%s bound provider=%s", requested, actual)

    if requested == "auto":
        return actual

    expected = (
        "CPUExecutionProvider"
        if requested == "cpu"
        else (_provider_name(providers[0]) if providers else "unknown")
    )
    if actual.casefold() != expected.casefold():
        fallback_hint = (
            f"Set {env_var}=auto to allow CPU fallback."
            if requested != "cpu"
            else f"Set {env_var}=auto to permit fallback."
        )
        raise RuntimeError(
            f"requested_onnx_provider_not_bound:{expected}; session bound {bound}. "
            f"The requested provider may be compiled in but unavailable at runtime. {fallback_hint}"
        )
    # ORT can also replace the EP on a later session.run() failure. Explicit
    # selection is an assertion for the lifetime of this session, not only init.
    disable_fallback = getattr(session, "disable_fallback", None)
    if callable(disable_fallback):
        disable_fallback()
    return actual


def _resolve_openvino_device_type(env_var: str, requested_mode: str | None) -> str:
    """Resolve OpenVINO target device, auto-detecting Intel GPU when mode is auto."""
    explicit = (
        os.getenv("POWER_RERANKER_DEVICE_TYPE")
        if env_var == "POWER_RERANKER_DEVICE"
        else os.getenv("POWER_EMBED_DEVICE_TYPE")
    )
    if explicit is None and env_var == "POWER_RERANKER_DEVICE":
        explicit = os.getenv("POWER_EMBED_DEVICE_TYPE")
    if explicit is not None:
        stripped = explicit.strip()
        if not stripped:
            raise ValueError(f"invalid_{env_var.lower()}_type:empty")
        return stripped
    effective_mode = (requested_mode or requested_device(env_var)).strip().lower()
    if effective_mode == "auto":
        return "GPU" if _openvino_gpu_accessible() else "CPU"
    return "GPU"


def _apply_openvino_gpu_tuning(options: dict[str, object]) -> None:
    """Apply FP16 precision and persistent kernel cache for OpenVINO GPU targets."""
    raw_precision = os.getenv("POWER_OPENVINO_PRECISION")
    if raw_precision is not None:
        stripped = raw_precision.strip()
        if not stripped:
            raise ValueError("invalid_power_openvino_precision:empty")
        if stripped.lower() != "default":
            options["precision"] = stripped
    else:
        options["precision"] = "FP16"

    raw_cache = os.getenv("POWER_OPENVINO_CACHE_DIR")
    if raw_cache is not None:
        stripped_cache = raw_cache.strip()
        if stripped_cache and stripped_cache.lower() not in {"0", "off", "false", "none"}:
            options["cache_dir"] = str(Path(stripped_cache).expanduser())
    else:
        options["cache_dir"] = str(get_cache_dir(create=False) / "openvino")


def _onnx_provider_options(
    provider_name: str,
    env_var: str,
    *,
    requested_mode: str | None = None,
) -> dict[str, object]:
    """Keep provider-specific options identical in explicit and auto modes."""
    if provider_name.casefold() == "openvinoexecutionprovider":
        device_type = _resolve_openvino_device_type(env_var, requested_mode)
        # OpenVINO uses device_type, not CUDA/ROCm device_id or arena options.
        options: dict[str, object] = {"device_type": device_type}
        upper_target = device_type.upper()
        if upper_target.startswith("GPU"):
            _apply_openvino_gpu_tuning(options)
        elif upper_target == "CPU":
            options["num_of_threads"] = _openvino_cpu_threads()
        return options
    if provider_name.casefold() in _DEVICE_ID_PROVIDERS:
        return {
            "device_id": int(os.getenv("POWER_EMBED_DEVICE_ID", "0")),
            "arena_extend_strategy": "kSameAsRequested",
        }
    return {}


def _configure_provider_fallback(session_options: Any, env_var: str) -> None:
    """Keep explicit accelerator sessions from assigning unsupported nodes to CPU EP."""
    if requested_device(env_var) not in {"auto", "cpu"}:
        session_options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")


def create_onnx_session(
    ort: Any,
    model_path: str,
    providers: list[object],
    session_options: Any,
    env_var: str,
) -> tuple[Any, str]:
    """Create an ORT session with bounded auto fallback and explicit fail-closed check."""
    _configure_provider_fallback(session_options, env_var)
    requested = requested_device(env_var)
    candidates: list[list[object]] = [providers]
    if requested == "auto" and len(providers) > 1:
        cpu_provider = providers[-1]
        first = providers[0]
        if isinstance(first, tuple):
            first_name, first_opts = str(first[0]), first[1]
            if (
                first_name.casefold() == "openvinoexecutionprovider"
                and isinstance(first_opts, dict)
                and str(first_opts.get("device_type", "")).upper().startswith("GPU")
            ):
                ov_cpu_opts: dict[str, object] = {
                    "device_type": "CPU",
                    "num_of_threads": _openvino_cpu_threads(),
                }
                candidates.append([(first_name, ov_cpu_opts), cpu_provider])
        candidates.append([cpu_provider])

    last_exc: Exception | None = None
    has_ov_cpu_fallback = (
        requested == "auto"
        and len(candidates) >= 3
        and bool(candidates[1])
        and _provider_name(candidates[1][0]).casefold() == "openvinoexecutionprovider"
    )
    for idx, candidate in enumerate(candidates):
        try:
            session = ort.InferenceSession(
                model_path, providers=candidate, sess_options=session_options
            )
            active_provider = verify_bound_provider(session, candidate, env_var)
            if (
                idx == 0
                and has_ov_cpu_fallback
                and active_provider.casefold() == "cpuexecutionprovider"
            ):
                logger.warning(
                    "ONNX Runtime degraded OpenVINO GPU to CPUExecutionProvider in auto mode; "
                    "trying OpenVINO CPU with bounded threads"
                )
                last_exc = RuntimeError("openvino_gpu_degraded_to_cpu_ep")
                continue
            return session, active_provider
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(candidates):
                logger.warning(
                    "ONNX Runtime provider %s failed in auto mode (%s); trying fallback",
                    _provider_name(candidate[0]) if candidate else "unknown",
                    exc,
                )
    assert last_exc is not None
    raise last_exc


def select_onnx_providers(ort: Any, env_var: str = "POWER_EMBED_DEVICE") -> list[object]:
    """Select ONNX Runtime providers with explicit and automatic device modes.

    ``auto`` prefers GPU-capable providers reported by the installed ORT build
    and always retains CPU as a deterministic fallback. An explicit device is
    fail-closed when unavailable and does not include CPU as a graph fallback.
    """
    _preload_gpu_runtime(ort)
    available = set(ort.get_available_providers())
    requested = requested_device(env_var)
    if requested not in {"auto", "cpu", "cuda", "rocm", "openvino", "directml"}:
        raise ValueError(f"invalid_{env_var.lower()}:{requested}")

    cpu_provider: tuple[str, dict[str, object]] = (
        "CPUExecutionProvider",
        {"arena_extend_strategy": "kSameAsRequested"},
    )
    if requested == "cpu":
        return [cpu_provider]

    gpu_candidates = {
        "cuda": "CUDAExecutionProvider",
        "rocm": "ROCMExecutionProvider",
        "openvino": "OpenVINOExecutionProvider",
        "directml": "DmlExecutionProvider",
    }
    if requested != "auto":
        provider_name = _resolve_provider_name(gpu_candidates[requested], available)
        if provider_name is None:
            raise RuntimeError(
                f"requested_onnx_provider_unavailable:{gpu_candidates[requested]}; "
                f"available={sorted(available)}"
            )
        options = _onnx_provider_options(provider_name, env_var, requested_mode=requested)
        return [(provider_name, options)]

    for candidate in (
        "CUDAExecutionProvider",
        "ROCMExecutionProvider",
        "OpenVINOExecutionProvider",
        "DmlExecutionProvider",
    ):
        provider_name = _resolve_provider_name(candidate, available)
        if provider_name is not None:
            options = _onnx_provider_options(provider_name, env_var, requested_mode=requested)
            logger.info("ONNX Runtime device=auto selected %s", provider_name)
            return [(provider_name, options), cpu_provider]

    logger.info("ONNX Runtime device=auto selected CPUExecutionProvider")
    return [cpu_provider]


def _verify_sha256(path: str, expected: str) -> None:
    digest = hashlib.sha256()
    with Path(path).open("rb") as model_file:
        for chunk in iter(lambda: model_file.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        raise RuntimeError(f"model_sha256_mismatch:{Path(path).name}")


def configured_embedding_identity() -> tuple[str, str]:
    """Return the configured provider/model identity without loading model assets."""
    provider = os.getenv("POWER_EMBED_PROVIDER", EMBED_PROVIDER).lower()
    if provider == "bge-m3":
        repo, revision = _configured_bge_identity()
        return "BGEM3OnnxManager", f"{repo}@{revision}"
    if provider == "qwen3":
        return "Qwen3EmbeddingManager", os.getenv("POWER_QWEN3_EMBED_MODEL") or QWEN3_EMBED_MODEL
    if provider == "ollama":
        return "OllamaEmbeddingManager", os.getenv("POWER_OLLAMA_EMBED_MODEL") or OLLAMA_EMBED_MODEL
    return "FastEmbedManager", os.getenv("POWER_EMBEDDING_MODEL") or FASTEMBED_MODEL


def _get_embedding_dim(model_name: str) -> int:
    n = model_name.lower()
    if "bge-m3" in n or "bge_m3" in n:
        return 1024
    if "qwen3" in n or "qwen" in n:
        return 1024
    if "minilm" in model_name.lower() or "small" in model_name.lower():
        return 384
    if "base" in model_name.lower():
        return 768
    if "large" in model_name.lower():
        return 1024
    if EMBED_PROVIDER == "ollama":
        try:
            import ollama

            validate_local_ollama_endpoint(os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"))
            result = ollama.show(OLLAMA_EMBED_MODEL)
            mi = cast(
                "dict[str, Any]",
                result.modelinfo if hasattr(result, "modelinfo") else result.get("model_info", {}),
            )
            if "general.embedding_dim" in mi:
                return int(mi["general.embedding_dim"])
            if "qwen3.embedding_length" in mi:
                return int(mi["qwen3.embedding_length"])
        except Exception as e:
            logger.debug("Failed to get embedding dim from Ollama: %s", e)
        return 1024
    # Do not import a delegated model package while this module is initializing:
    # its registry may perform acquisition work before the model policy runs.
    return 384


def _default_dim() -> int:
    if EMBED_PROVIDER == "bge-m3":
        return BGE_M3_DIM
    if EMBED_PROVIDER == "ollama":
        return _get_embedding_dim(OLLAMA_EMBED_MODEL)
    if EMBED_PROVIDER == "qwen3":
        return _get_embedding_dim(QWEN3_EMBED_MODEL)
    return _get_embedding_dim(FASTEMBED_MODEL)


EMBEDDING_DIM = _default_dim()


class OllamaEmbeddingManager:
    def __init__(self, model_name: str = OLLAMA_EMBED_MODEL) -> None:
        self.model_name = model_name
        self._dim: int | None = None
        self._timeout: int = int(os.getenv("POWER_OLLAMA_EMBED_TIMEOUT", "30"))
        self._retries: int = int(os.getenv("POWER_OLLAMA_EMBED_RETRIES", "2"))

    @property
    def dimension(self) -> int:
        if self._dim is None:
            self._dim = self._get_dim()
        return self._dim

    def _get_dim(self) -> int:
        if self._dim is None:
            import ollama

            validate_local_ollama_endpoint(os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"))
            try:
                result = ollama.show(self.model_name)
                mi = cast(
                    "dict[str, Any]",
                    result.modelinfo
                    if hasattr(result, "modelinfo")
                    else result.get("model_info", {}),
                )
                if "general.embedding_dim" in mi:
                    self._dim = int(mi["general.embedding_dim"])
                elif "qwen3.embedding_length" in mi:
                    self._dim = int(mi["qwen3.embedding_length"])
                else:
                    self._dim = 1024
            except Exception:
                self._dim = 1024
        return self._dim

    def _safe_call(self, fn: Callable[[], Any]) -> Any:
        for attempt in range(self._retries + 1):
            result, exc = self._do_attempt(fn)
            if exc is None:
                return result
            if not isinstance(exc, TimeoutError):
                raise exc
            if attempt + 1 < self._retries + 1:
                logger.warning(
                    "Ollama embed attempt %d/%d timed out after %ds",
                    attempt + 1,
                    self._retries + 1,
                    self._timeout,
                )
            else:
                raise exc
        raise RuntimeError("ollama_embed_attempts_exhausted")

    def _do_attempt(self, fn: Callable[[], Any]) -> tuple[Any, Exception | None]:
        def _handler(signum, frame):
            raise TimeoutError("ollama embed timed out")

        if (
            not hasattr(signal, "SIGALRM")
            or threading.current_thread() is not threading.main_thread()
        ):
            # SIGALRM is POSIX-only and signal handlers may only be installed
            # by the main thread. Ollama's HTTP client still enforces its own
            # transport timeout on these platforms/threads; avoid crashing the
            # caller merely because the optional POSIX alarm is unavailable.
            return self._run_without_alarm(fn)

        old = signal.signal(signal.SIGALRM, _handler)
        signal.alarm(self._timeout)
        try:
            return fn(), None
        except (TimeoutError, Exception) as e:
            return None, e
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    @staticmethod
    def _run_without_alarm(fn: Callable[[], Any]) -> tuple[Any, Exception | None]:
        try:
            return fn(), None
        except Exception as exc:
            return None, exc

    def embed(self, text: str) -> list[float]:
        import ollama

        validate_local_ollama_endpoint(os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"))

        def _do():
            result = ollama.embed(
                model=self.model_name,
                input=text,
                keep_alive="2m",
                options={"num_thread": int(os.getenv("POWER_OLLAMA_THREADS", "2"))},
            )
            return result.embeddings[0]

        return self._safe_call(_do)

    def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
            raise ValueError("ollama_embedding_batch_size_invalid")
        if not texts:
            return []

        import ollama

        validate_local_ollama_endpoint(os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"))

        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            request_texts = texts[start : start + batch_size]

            def _do(request: list[str] = request_texts) -> list[list[float]]:
                result = ollama.embed(
                    model=self.model_name,
                    input=request,
                    keep_alive="2m",
                    options={"num_thread": int(os.getenv("POWER_OLLAMA_THREADS", "2"))},
                )
                embeddings = result.embeddings
                if len(embeddings) != len(request):
                    raise ValueError("ollama_embedding_output_count_mismatch")
                return embeddings

            vectors.extend(cast("list[list[float]]", self._safe_call(_do)))
        return vectors


class FastEmbedManager:
    def __init__(self, model_name: str | None = None) -> None:
        self.model_name: str = model_name or os.getenv("POWER_EMBEDDING_MODEL") or FASTEMBED_MODEL
        self._model: TextEmbedding | None = None
        self._prepared_model: PreparedModel | None = None

    @property
    def dimension(self) -> int:
        # Derive the true dimensionality from the actual model rather than the
        # provider-level default (which may be qwen3=1024 while we fell back to
        # a 384-d MiniLM). Embed one probe token to learn the real size.
        if self._model is None:
            self._lazy_init()
        assert self._model is not None
        try:
            probe = next(iter(self._model.embed(["dim"])))
            return len(probe)
        except Exception:
            return _get_embedding_dim(self.model_name)

    def _lazy_init(self) -> None:
        if self._model is not None:
            return
        with _FASTEMBED_INIT_LOCK:
            if self._model is not None:
                return
            prepared = prepare_external_model(
                operation=EgressOperation.EMBEDDINGS,
                provider="fastembed-embedding",
                model_reference=self.model_name,
            )
            loader_model_name = self.model_name.rsplit("@", 1)[0]
            try:
                with force_model_offline(
                    extra_environment={
                        "HF_HUB_DISABLE_SYMLINKS": "1",
                        "OMP_NUM_THREADS": str(EMBED_NUM_THREADS),
                        "OPENBLAS_NUM_THREADS": str(EMBED_NUM_THREADS),
                    }
                ):
                    try:
                        from fastembed import TextEmbedding
                    except ImportError:
                        raise ImportError(
                            "fastembed is required. Install it with: pip install fastembed"
                        ) from None
                    logger.info(
                        "Loading embedding model %s (threads=%d) ...",
                        self.model_name,
                        EMBED_NUM_THREADS,
                    )
                    model = TextEmbedding(
                        model_name=loader_model_name,
                        specific_model_path=prepared.local_reference,
                        threads=EMBED_NUM_THREADS,
                        lazy_load=False,
                    )
            except BaseException:
                prepared.close()
                raise
            self._model = model
            self._prepared_model = prepared

    def embed(self, text: str) -> list[float]:
        self._lazy_init()
        assert self._model is not None
        # Bound parallel to EMBED_NUM_THREADS (default 1). Leaving it at
        # fastembed's default (0 = one subprocess per CPU core) makes a *single*
        # query embedding spawn many short-lived ONNX subprocesses, adding
        # 10-30s of fork/startup latency to every semantic/hybrid_reranked call.
        parallel = max(1, EMBED_NUM_THREADS)
        return [float(v) for v in next(iter(self._model.embed([text], parallel=parallel)))]

    def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        self._lazy_init()
        assert self._model is not None
        # NOTE: parallel=0 makes fastembed spawn one subprocess per CPU core,
        # each loading its own copy of the model + ONNXRuntime arena. On a
        # many-core host (e.g. 20 cores) this balloons RSS to ~30 GB and can
        # trigger OOM on small nodes. Bound it to EMBED_NUM_THREADS instead.
        parallel = max(1, EMBED_NUM_THREADS)
        return [
            [float(v) for v in vec]
            for vec in self._model.embed(texts, batch_size=batch_size, parallel=parallel)
        ]

    def close(self) -> None:
        """Close the delegated loader and release its owned staging tree."""
        model = self._model
        prepared = self._prepared_model
        self._model = None
        self._prepared_model = None
        try:
            close = getattr(model, "close", None) if model is not None else None
            if callable(close):
                close()
        finally:
            if prepared is not None:
                prepared.close()


class Qwen3EmbeddingManager:
    """Qwen3-Embedding via the `qwen3-embed` ONNX Runtime backend.

    No PyTorch, no Ollama. Runs entirely on CPU. Designed for low-RAM hosts
    (e.g. i5-5200U / 16GB DDR3). Embedding dim is fixed at 1024 for 0.6B.
    """

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name: str = (
            model_name or os.getenv("POWER_QWEN3_EMBED_MODEL") or QWEN3_EMBED_MODEL
        )
        self._model: Any | None = None
        self._prepared_model: PreparedModel | None = None
        self._dim = 1024

    @property
    def dimension(self) -> int:
        return self._dim

    def _lazy_init(self) -> None:
        if self._model is not None:
            return
        with _QWEN3_INIT_LOCK:
            if self._model is not None:
                return
            prepared = prepare_external_model(
                operation=EgressOperation.EMBEDDINGS,
                provider="qwen3-embedding-onnx",
                model_reference=self.model_name,
            )
            loader_model_name = self.model_name.rsplit("@", 1)[0]
            try:
                with force_model_offline(
                    extra_environment={
                        "OMP_NUM_THREADS": str(EMBED_NUM_THREADS),
                        "OPENBLAS_NUM_THREADS": str(EMBED_NUM_THREADS),
                    }
                ):
                    try:
                        from qwen3_embed import TextEmbedding as Qwen3TextEmbedding
                    except ImportError:
                        raise ImportError(
                            "qwen3-embed is required for the qwen3 provider. "
                            "Install it with: pip install qwen3-embed"
                        ) from None
                    logger.info(
                        "Loading Qwen3 embedding model %s (ONNX, threads=%d) ...",
                        self.model_name,
                        EMBED_NUM_THREADS,
                    )
                    model = Qwen3TextEmbedding(
                        model_name=loader_model_name,
                        specific_model_path=prepared.local_reference,
                        threads=EMBED_NUM_THREADS,
                        local_files_only=True,
                        lazy_load=False,
                    )
                # Probe: ONNXRuntime's BFCArena can request a multi-GB (or, on
                # some hosts, tens-of-GB) buffer for a single MatMul node and
                # fail to allocate even batch_size=1. Detect this eagerly so
                # callers fail instead of silently returning zero embeddings.
                try:
                    _ = next(iter(model.embed(["probe"])))
                except Exception as exc:
                    logger.error(
                        "Qwen3 ONNX backend failed to allocate on this host (%s).",
                        type(exc).__name__,
                    )
                    raise RuntimeError("qwen3_onnx_alloc_failed") from exc
                self._model = model
                self._prepared_model = prepared
            except BaseException:
                self._model = None
                self._prepared_model = None
                prepared.close()
                raise

    def embed(self, text: str) -> list[float]:
        self._lazy_init()
        assert self._model is not None
        if not text or not text.strip():
            return [0.0] * self._dim
        return [float(v) for v in next(iter(self._model.embed([text])))]

    def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        self._lazy_init()
        assert self._model is not None
        if not texts:
            return []
        # Guard against empty strings which ONNX backends reject; emit a
        # zero vector so callers (e.g. sync) never crash on a blank note.
        cleaned: list[str] = [t if t and t.strip() else " " for t in texts]
        vecs = [
            [float(v) for v in vec] for vec in self._model.embed(cleaned, batch_size=batch_size)
        ]
        return [
            ([0.0] * self._dim) if not t or not t.strip() else v
            for t, v in zip(texts, vecs, strict=True)
        ]

    def close(self) -> None:
        """Close the delegated loader and release its owned staging tree."""
        model = self._model
        prepared = self._prepared_model
        self._model = None
        self._prepared_model = None
        try:
            close = getattr(model, "close", None) if model is not None else None
            if callable(close):
                close()
        finally:
            if prepared is not None:
                prepared.close()


class BGEM3OnnxManager:
    """POWER 3.0 canonical embedder: BAAI/bge-m3 via DIRECT onnxruntime.

    Bypasses fastembed entirely (whose custom-model registry cannot resolve
    BGE-M3's ONNX external-data files). Uses ``huggingface_hub`` to fetch the
    co-located ``model.onnx`` + ``model.onnx.data`` and a Rust ``tokenizers``
    fast tokenizer. No PyTorch, no transformers.

    R2 (ONNX Arena Taming): the ONNXRuntime BFCArena is disabled
    (``enable_cpu_mem_arena=False``) and extended only on demand
    (``arena_extend_strategy=kSameAsRequested``) with ``intra_op_num_threads``
    bounded by ``POWER_EMBED_NUM_THREADS``. This keeps peak RSS at ~1.6 GB for
    a full vault, inside the POWER 3.0 <=2 GB contract, and prevents the
    38.6 GB blowups observed with the fastembed/Granite and Qwen3 paths.
    """

    _MAX_TOKENS = int(os.getenv("POWER_BGE_M3_MAX_TOKENS", "512"))

    def __init__(
        self,
        repo: str | None = None,
        revision: str | None = None,
    ) -> None:
        configured_repo, configured_revision = _configured_bge_identity()
        self.repo = repo or configured_repo
        self.revision = revision or configured_revision
        self.model_name = f"{self.repo}@{self.revision}"
        self._session: Any | None = None
        self._tokenizer: Any | None = None
        self._dim = BGE_M3_DIM
        self.active_provider: str | None = None

    @property
    def dimension(self) -> int:
        return self._dim

    def _lazy_init(self) -> None:
        if self._session is not None:
            return
        with _BGE_M3_INIT_LOCK, ExitStack() as stack:
            if self._session is not None:
                return
            runtime = Path(stack.enter_context(TemporaryDirectory(prefix="power-onnx-")))
            try:
                model_files = acquire_model_files(
                    operation=EgressOperation.EMBEDDINGS,
                    repo=self.repo,
                    revision=self.revision,
                    provider="bge-m3-onnx",
                    required_files=("model.onnx", "model.onnx.data", "tokenizer.json"),
                    canonical_repo=BGE_M3_PINNED_REPO,
                    canonical_revision=BGE_M3_PINNED_REVISION,
                    canonical_provider="bge-m3-onnx",
                    canonical_license="MIT",
                    canonical_hashes=BGE_M3_FILE_SHA256,
                    custom_license="MIT",
                    runtime_directory=runtime,
                )
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as e:
                raise ImportError(
                    "bge-m3 provider requires onnxruntime, tokenizers and "
                    "huggingface-hub. Install with: pip install power-framework"
                ) from e

            logger.info(
                "Loading BGE-M3 ONNX embedder from %s (threads=%d, tamed arena) ...",
                self.repo,
                EMBED_NUM_THREADS,
            )
            model_path = model_files["model.onnx"]
            tok_path = model_files["tokenizer.json"]

            so = ort.SessionOptions()
            # R2 arena taming: no persistent CPU mem arena; grow only on demand.
            so.enable_cpu_mem_arena = False
            so.intra_op_num_threads = max(1, min(EMBED_NUM_THREADS, get_cpu_worker_limit()))
            so.inter_op_num_threads = 1
            providers = select_onnx_providers(ort)
            session, active_provider = create_onnx_session(
                ort, model_path, providers, so, "POWER_EMBED_DEVICE"
            )
            self._session = session
            self.active_provider = active_provider
            try:
                self._tokenizer = Tokenizer.from_file(tok_path)
                self._tokenizer.enable_truncation(max_length=self._MAX_TOKENS)
                # Probe: eagerly verify the backend can allocate and produce a
                # dense vector, so callers fail loudly here rather than silently
                # returning [] later (FP-7).
                probe = self._embed_raw(["probe"])
                if probe is None or len(probe) != 1 or len(probe[0]) != self._dim:
                    raise RuntimeError("bge_m3_onnx_probe_failed")
                if Path(model_path).is_relative_to(runtime):
                    # ORT can reopen the model path on execution-provider fallback.
                    weakref.finalize(self, stack.pop_all().close)
            except Exception:
                self._session = None
                self._tokenizer = None
                self.active_provider = None
                raise

    def _embed_raw(self, texts: list[str]) -> list[list[float]] | None:
        import numpy as np

        assert self._session is not None
        assert self._tokenizer is not None
        _enable_bucketed_padding(self._tokenizer)
        encs = self._tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encs], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        out = self._session.run(["dense_vecs"], {"input_ids": ids, "attention_mask": mask})[0]
        bound = list(self._session.get_providers())
        self.active_provider = bound[0] if bound else "unknown"
        arr = np.asarray(out, dtype=np.float32)
        # BGE-M3 dense_vecs are already L2-normalized by the exported graph, but
        # normalize defensively so cosine == dot downstream.
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        arr = arr / norms
        return [[float(v) for v in row] for row in arr]

    def embed(self, text: str) -> list[float]:
        self._lazy_init()
        if not text or not text.strip():
            return [0.0] * self._dim
        vecs = self._embed_raw([text])
        return vecs[0] if vecs else [0.0] * self._dim

    def embed_batch(self, texts: list[str], batch_size: int = 8) -> list[list[float]]:
        self._lazy_init()
        if not texts:
            return []
        results: list[list[float]] = [[0.0] * self._dim for _ in texts]
        non_empty = [(idx, text) for idx, text in enumerate(texts) if text and text.strip()]
        if not non_empty:
            return results
        if len(non_empty) > batch_size:
            non_empty.sort(key=lambda item: len(item[1]))
        for i in range(0, len(non_empty), batch_size):
            batch = non_empty[i : i + batch_size]
            vecs = self._embed_raw([text for _, text in batch])
            if vecs is None:
                continue
            for (orig_idx, _), vec in zip(batch, vecs, strict=True):
                results[orig_idx] = vec
        return results


_EMBED_MANAGER_CACHE: dict[str, object] = {}
_EMBED_MANAGER_CACHE_LOCK = threading.Lock()


def get_embedding_manager(
    model_name: str | None = None,
) -> OllamaEmbeddingManager | FastEmbedManager | Qwen3EmbeddingManager | BGEM3OnnxManager:
    """Return one cache-owned manager per configured provider/model identity."""
    with _EMBED_MANAGER_CACHE_LOCK:
        return _get_embedding_manager_unlocked(model_name)


def _get_embedding_manager_unlocked(
    model_name: str | None = None,
) -> OllamaEmbeddingManager | FastEmbedManager | Qwen3EmbeddingManager | BGEM3OnnxManager:
    # Respect the module-level default (POWER 3.0: bge-m3) unless explicitly
    # overridden via the environment variable.
    provider = os.getenv("POWER_EMBED_PROVIDER", EMBED_PROVIDER).lower()

    effective_provider = provider

    # POWER 3.1 canonical path: pinned BGE-M3 via direct onnxruntime. Integrity,
    # cache, or allocation failures are release-contract failures and must not
    # silently switch the retrieval model.
    if effective_provider == "bge-m3":
        repo, revision = _configured_bge_identity()
        key = f"bge-m3:{repo}@{revision}"
        if key in _EMBED_MANAGER_CACHE:
            return _EMBED_MANAGER_CACHE[key]  # type: ignore[return-value]
        try:
            mgr: (
                OllamaEmbeddingManager | FastEmbedManager | Qwen3EmbeddingManager | BGEM3OnnxManager
            ) = BGEM3OnnxManager(repo, revision)
            mgr._lazy_init()  # eager probe: fail loudly, not silently
            _EMBED_MANAGER_CACHE[key] = mgr
            return mgr
        except ModelPolicyError:
            raise
        except Exception as e:
            raise RuntimeError(
                "bge_m3_init_failed: verify release/models.lock.json, prefetch the pinned "
                "snapshot, and rerun 'power sync'"
            ) from e

    if effective_provider == "ollama":
        configured_model = model_name or os.getenv("POWER_OLLAMA_EMBED_MODEL") or OLLAMA_EMBED_MODEL
        key = f"ollama:{configured_model}"
        if key not in _EMBED_MANAGER_CACHE:
            _EMBED_MANAGER_CACHE[key] = OllamaEmbeddingManager(configured_model)
        return _EMBED_MANAGER_CACHE[key]  # type: ignore[return-value]
    if effective_provider == "qwen3":
        configured_model = model_name or os.getenv("POWER_QWEN3_EMBED_MODEL") or QWEN3_EMBED_MODEL
        key = f"qwen3:{configured_model}"
        if key not in _EMBED_MANAGER_CACHE:
            mgr = Qwen3EmbeddingManager(configured_model)
            mgr._lazy_init()  # probe allocation eagerly
            _EMBED_MANAGER_CACHE[key] = mgr
        return _EMBED_MANAGER_CACHE[key]  # type: ignore[return-value]
    if effective_provider == "fastembed":
        configured_model = model_name or os.getenv("POWER_EMBEDDING_MODEL") or FASTEMBED_MODEL
        key = f"fastembed:{configured_model}"
        if key not in _EMBED_MANAGER_CACHE:
            _EMBED_MANAGER_CACHE[key] = FastEmbedManager(configured_model)
        return _EMBED_MANAGER_CACHE[key]  # type: ignore[return-value]

    # WTF #3 remediation: never silently fall back to an unintended embedding
    # backend. An unknown POWER_EMBED_PROVIDER is a configuration error and must
    # fail closed (ADR 0001 decision 3), not quietly degrade retrieval quality.
    raise RuntimeError(
        f"unknown_embed_provider:{effective_provider}. Set POWER_EMBED_PROVIDER to one of "
        "bge-m3, qwen3, ollama, fastembed, or keep it unset (defaults to bge-m3)."
    )
