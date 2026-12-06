"""Offline provider and manager contracts; these do not prove Intel GPU execution."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from power_framework.experimental import embeddings, reranker

OPENVINO = "OpenVINOExecutionProvider"
CPU = "CPUExecutionProvider"


def _expected_gpu_opts(device_type: str = "GPU") -> dict[str, object]:
    return {
        "device_type": device_type,
        "precision": "FP16",
        "cache_dir": str(embeddings.get_cache_dir(create=False) / "openvino"),
    }


def _expected_cpu_opts() -> dict[str, object]:
    return {
        "device_type": "CPU",
        "num_of_threads": embeddings._openvino_cpu_threads(),
    }


@pytest.fixture(autouse=True)
def clean_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "POWER_EMBED_DEVICE",
        "POWER_RERANKER_DEVICE",
        "POWER_EMBED_DEVICE_TYPE",
        "POWER_RERANKER_DEVICE_TYPE",
        "POWER_EMBED_DEVICE_ID",
        "POWER_OPENVINO_PRECISION",
        "POWER_OPENVINO_CACHE_DIR",
        "POWER_EMBED_PAD_MULTIPLE",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("env_var", ["POWER_EMBED_DEVICE", "POWER_RERANKER_DEVICE"])
@pytest.mark.parametrize("mode", ["openvino", "auto"])
@pytest.mark.parametrize("device_type", [None, "GPU.0", "CPU"])
def test_openvino_options(monkeypatch, env_var, mode, device_type):
    monkeypatch.setattr(embeddings, "_openvino_gpu_accessible", lambda: True)
    monkeypatch.setenv(env_var, mode)
    # OpenVINO must never parse the CUDA/ROCm device ordinal.
    monkeypatch.setenv("POWER_EMBED_DEVICE_ID", "not-an-ordinal")
    if device_type is not None:
        monkeypatch.setenv("POWER_EMBED_DEVICE_TYPE", device_type)
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, OPENVINO])
    target = device_type or "GPU"
    opts = _expected_cpu_opts() if target == "CPU" else _expected_gpu_opts(target)
    expected = [(OPENVINO, opts)]
    if mode == "auto":
        expected.append((CPU, {"arena_extend_strategy": "kSameAsRequested"}))
    assert embeddings.select_onnx_providers(ort, env_var) == expected


@pytest.mark.parametrize(
    ("mode", "provider"),
    [
        ("cuda", "CUDAExecutionProvider"),
        ("rocm", "ROCMExecutionProvider"),
        ("openvino", OPENVINO),
        ("directml", "DmlExecutionProvider"),
    ],
)
def test_explicit_accelerator_mode_omits_cpu_ep(monkeypatch, mode, provider):
    monkeypatch.setenv("POWER_EMBED_DEVICE", mode)
    monkeypatch.setenv("POWER_EMBED_DEVICE_ID", "0")
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, provider])

    providers = embeddings.select_onnx_providers(ort)

    names = [item[0] if isinstance(item, tuple) else item for item in providers]
    assert names == [provider]


def test_reranker_inherits_mode_but_can_override_device_type(monkeypatch):
    monkeypatch.setenv("POWER_EMBED_DEVICE", " OpenVINO ")
    monkeypatch.setenv("POWER_EMBED_DEVICE_TYPE", "GPU.0")
    monkeypatch.setenv("POWER_RERANKER_DEVICE_TYPE", "CPU")
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, OPENVINO])
    assert embeddings.select_onnx_providers(ort)[0] == (OPENVINO, _expected_gpu_opts("GPU.0"))
    assert embeddings.select_onnx_providers(ort, "POWER_RERANKER_DEVICE")[0] == (
        OPENVINO,
        _expected_cpu_opts(),
    )


@pytest.mark.parametrize("env_var", ["POWER_EMBED_DEVICE", "POWER_RERANKER_DEVICE"])
def test_explicit_openvino_fails_closed(monkeypatch, env_var):
    monkeypatch.setenv(env_var, "openvino")
    ort = SimpleNamespace(get_available_providers=lambda: [CPU])
    with pytest.raises(RuntimeError, match=f"requested_onnx_provider_unavailable:{OPENVINO}"):
        embeddings.select_onnx_providers(ort, env_var)
    ort.get_available_providers = lambda: [CPU, OPENVINO]
    providers = embeddings.select_onnx_providers(ort, env_var)
    session = SimpleNamespace(get_providers=lambda: [CPU])
    with pytest.raises(RuntimeError, match=f"requested_onnx_provider_not_bound:{OPENVINO}"):
        embeddings.verify_bound_provider(session, providers, env_var)
    monkeypatch.setenv(env_var, "bogus")
    with pytest.raises(ValueError, match=f"invalid_{env_var.lower()}:bogus"):
        embeddings.select_onnx_providers(ort, env_var)


@pytest.mark.parametrize("preferred", ["CUDAExecutionProvider", "ROCMExecutionProvider", OPENVINO])
def test_auto_priority(monkeypatch, preferred):
    available = [CPU, "DmlExecutionProvider", OPENVINO, preferred]
    ort = SimpleNamespace(get_available_providers=lambda: available)
    assert embeddings.select_onnx_providers(ort)[0][0] == preferred


def test_openvino_case_insensitive_provider_and_empty_type(monkeypatch):
    monkeypatch.setenv("POWER_EMBED_DEVICE", "openvino")
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, OPENVINO.lower()])
    providers = embeddings.select_onnx_providers(ort)
    assert providers[0] == (OPENVINO.lower(), _expected_gpu_opts("GPU"))
    session = SimpleNamespace(get_providers=lambda: [OPENVINO, CPU])
    assert embeddings.verify_bound_provider(session, providers, "POWER_EMBED_DEVICE") == OPENVINO
    monkeypatch.setenv("POWER_EMBED_DEVICE_TYPE", " ")
    with pytest.raises(ValueError, match="invalid_power_embed_device_type:empty"):
        embeddings.select_onnx_providers(ort)


@pytest.mark.parametrize("kind", ["embedding", "reranker"])
@pytest.mark.parametrize(
    ("mode", "bound", "runtime_failure"),
    [
        ("openvino", OPENVINO, False),
        ("openvino", CPU, False),
        ("openvino", OPENVINO, True),
        ("cuda", "CUDAExecutionProvider", False),
        ("rocm", "ROCmExecutionProvider", False),
        ("directml", "DmlExecutionProvider", False),
        ("auto", OPENVINO, False),
        ("auto", CPU, False),
        ("auto", OPENVINO, True),
        ("cpu", CPU, False),
    ],
)
def test_managers_create_and_verify_accelerator_session(
    monkeypatch, kind, mode, bound, runtime_failure
):
    """Exercise lazy-init, inference, options and cleanup with runtime doubles."""
    import numpy as np

    module = embeddings if kind == "embedding" else reranker
    monkeypatch.setattr(embeddings, "_openvino_gpu_accessible", lambda: True)
    monkeypatch.setattr(
        module,
        "acquire_model_files",
        lambda **kwargs: {
            "model.onnx": "model.onnx",
            "onnx/model.onnx": "model.onnx",
            "tokenizer.json": "tokenizer.json",
        },
    )
    monkeypatch.setenv("POWER_EMBED_DEVICE", mode)
    monkeypatch.setenv("POWER_RERANKER_DEVICE", mode)
    monkeypatch.setenv("POWER_EMBED_NUM_THREADS", "1")
    calls = []
    providers_by_mode = {
        "openvino": OPENVINO,
        "cuda": "CUDAExecutionProvider",
        "rocm": "ROCmExecutionProvider",
        "directml": "DmlExecutionProvider",
        "auto": OPENVINO,
        "cpu": CPU,
    }
    options_by_mode = {
        "openvino": _expected_gpu_opts("GPU"),
        "cuda": {"device_id": 0, "arena_extend_strategy": "kSameAsRequested"},
        "rocm": {"device_id": 0, "arena_extend_strategy": "kSameAsRequested"},
        "directml": {},
        "auto": _expected_gpu_opts("GPU"),
        "cpu": {"arena_extend_strategy": "kSameAsRequested"},
    }

    class SessionOptions:
        def __init__(self):
            self.enable_cpu_mem_arena = True
            self.intra_op_num_threads = 0
            self.inter_op_num_threads = 0
            self.config_entries = {}

        def add_session_config_entry(self, key, value):
            self.config_entries[key] = value

    class Session:
        def __init__(self, path, *, providers, sess_options):
            calls.append(providers)
            self.bound = bound
            self.fallback_enabled = True
            if mode == "cpu":
                assert providers == [(CPU, {"arena_extend_strategy": "kSameAsRequested"})]
            else:
                expected_providers = [
                    (providers_by_mode[mode], options_by_mode[mode]),
                ]
                if mode == "auto":
                    expected_providers.append((CPU, {"arena_extend_strategy": "kSameAsRequested"}))
                if len(calls) == 1:
                    assert providers == expected_providers
                else:
                    assert mode == "auto"
                    assert bound == CPU
                    assert providers == [
                        (OPENVINO, _expected_cpu_opts()),
                        (CPU, {"arena_extend_strategy": "kSameAsRequested"}),
                    ]
            assert sess_options.enable_cpu_mem_arena is False
            assert sess_options.intra_op_num_threads >= 1
            assert sess_options.inter_op_num_threads == 1
            config_value = sess_options.config_entries.get("session.disable_cpu_ep_fallback")
            assert config_value == (
                "1" if mode in {"openvino", "cuda", "rocm", "directml"} else None
            )

        def get_providers(self):
            return [self.bound, CPU] if self.bound != CPU else [CPU]

        def disable_fallback(self):
            self.fallback_enabled = False

        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(self, outputs, inputs):
            if runtime_failure and self.bound == OPENVINO:
                if not self.fallback_enabled:
                    raise RuntimeError("synthetic EP failure")
                self.bound = CPU
            width = 1024 if kind == "embedding" else 1
            return [np.ones((len(inputs["input_ids"]), width), dtype=np.float32)]

    class Tokenizer:
        @staticmethod
        def from_file(path):
            return Tokenizer()

        def enable_truncation(self, **kwargs):
            pass

        def enable_padding(self):
            pass

        def token_to_id(self, token):
            return 0

        def encode_batch(self, texts):
            return [
                SimpleNamespace(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0]) for _ in texts
            ]

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(
            SessionOptions=SessionOptions,
            InferenceSession=Session,
            get_available_providers=lambda: [CPU, providers_by_mode[mode]],
        ),
    )
    monkeypatch.setitem(sys.modules, "tokenizers", SimpleNamespace(Tokenizer=Tokenizer))
    manager = embeddings.BGEM3OnnxManager() if kind == "embedding" else reranker.BGEM3Reranker()
    if mode == "openvino" and (bound == CPU or runtime_failure):
        error = (
            f"requested_onnx_provider_not_bound:{OPENVINO}"
            if bound == CPU
            else "synthetic EP failure"
        )
        with pytest.raises(RuntimeError, match=error):
            manager._lazy_init()
        assert manager._session is None
        assert manager.active_provider is None
    else:
        result = manager.embed("probe") if kind == "embedding" else manager.rerank("q", ["doc"])
        assert len(result) == (1024 if kind == "embedding" else 1)
        assert manager.active_provider == (CPU if runtime_failure else bound)
    assert len(calls) == (2 if mode == "auto" and bound == CPU else 1)


@pytest.mark.parametrize("mode", ["auto", "cpu"])
def test_cpu_only_install_ignores_openvino_configuration(monkeypatch, mode):
    monkeypatch.setenv("POWER_EMBED_DEVICE", mode)
    monkeypatch.setenv("POWER_EMBED_DEVICE_TYPE", " ")
    ort = SimpleNamespace(get_available_providers=lambda: ["AzureExecutionProvider", CPU])
    assert embeddings.select_onnx_providers(ort) == [
        (CPU, {"arena_extend_strategy": "kSameAsRequested"}),
    ]


def test_openvino_gpu_accessible_detects_intel_vendor_and_permissions(monkeypatch, tmp_path: Path):
    dri = tmp_path / "dri"
    sys_drm = tmp_path / "sys_drm"
    dri.mkdir()
    render = dri / "renderD128"
    render.write_text("", encoding="utf-8")
    vendor = sys_drm / "renderD128" / "device" / "vendor"
    vendor.parent.mkdir(parents=True)
    vendor.write_text("0x8086\n", encoding="utf-8")

    real_path = Path

    def fake_path(arg: str) -> Path:
        if arg == "/dev/dri":
            return dri
        if arg == "/sys/class/drm":
            return sys_drm
        return real_path(arg)

    monkeypatch.setattr(embeddings, "Path", fake_path)
    monkeypatch.setattr(embeddings.sys, "platform", "linux")
    monkeypatch.setattr(embeddings.os, "access", lambda _p, _m: True)
    assert embeddings._openvino_gpu_accessible() is True

    # Non-Intel GPU (e.g. AMD 0x1002) must not trigger Intel OpenVINO GPU target.
    vendor.write_text("0x1002\n", encoding="utf-8")
    assert embeddings._openvino_gpu_accessible() is False

    # Unreadable Intel render node returns False.
    vendor.write_text("0x8086\n", encoding="utf-8")
    monkeypatch.setattr(embeddings.os, "access", lambda _p, _m: False)
    assert embeddings._openvino_gpu_accessible() is False

    # Missing sysfs vendor file must not be treated as a verified Intel GPU.
    monkeypatch.setattr(embeddings.os, "access", lambda _p, _m: True)
    vendor.unlink()
    assert embeddings._openvino_gpu_accessible() is False


def test_auto_selects_openvino_cpu_when_intel_gpu_inaccessible(monkeypatch):
    monkeypatch.setattr(embeddings, "_openvino_gpu_accessible", lambda: False)
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, OPENVINO])
    monkeypatch.setenv("POWER_EMBED_DEVICE", "auto")
    providers = embeddings.select_onnx_providers(ort)
    assert providers == [
        (OPENVINO, _expected_cpu_opts()),
        (CPU, {"arena_extend_strategy": "kSameAsRequested"}),
    ]


def test_openvino_precision_and_cache_dir_overrides(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("POWER_EMBED_DEVICE", "openvino")
    monkeypatch.setenv("POWER_OPENVINO_PRECISION", "FP32")
    monkeypatch.setenv("POWER_OPENVINO_CACHE_DIR", str(tmp_path / "ov-cache"))
    ort = SimpleNamespace(get_available_providers=lambda: [CPU, OPENVINO])
    opts = embeddings.select_onnx_providers(ort)[0][1]
    assert opts == {
        "device_type": "GPU",
        "precision": "FP32",
        "cache_dir": str(tmp_path / "ov-cache"),
    }

    monkeypatch.setenv("POWER_OPENVINO_PRECISION", "default")
    monkeypatch.setenv("POWER_OPENVINO_CACHE_DIR", "off")
    assert embeddings.select_onnx_providers(ort)[0][1] == {"device_type": "GPU"}

    monkeypatch.setenv("POWER_OPENVINO_PRECISION", "  ")
    with pytest.raises(ValueError, match="invalid_power_openvino_precision:empty"):
        embeddings.select_onnx_providers(ort)


def test_create_onnx_session_auto_falls_back_from_gpu_to_ov_cpu_then_cpu(monkeypatch):
    monkeypatch.setattr(embeddings, "_openvino_gpu_accessible", lambda: True)
    monkeypatch.setenv("POWER_EMBED_DEVICE", "auto")
    attempts: list[list[object]] = []

    class FakeSession:
        def __init__(self, path, *, providers, sess_options):
            attempts.append(providers)
            first = providers[0]
            first_name = first[0] if isinstance(first, tuple) else first
            first_opts = first[1] if isinstance(first, tuple) else {}
            if first_name == OPENVINO and first_opts.get("device_type") == "GPU":
                raise RuntimeError("GPU driver init failed")
            if first_name == OPENVINO and first_opts.get("device_type") == "CPU":
                raise RuntimeError("OpenVINO CPU failed")
            self._bound = [CPU]

        def get_providers(self):
            return self._bound

    class FakeOpts:
        def add_session_config_entry(self, _k, _v):
            pass

    fake_ort = SimpleNamespace(
        InferenceSession=FakeSession,
        get_available_providers=lambda: [CPU, OPENVINO],
    )
    providers = embeddings.select_onnx_providers(fake_ort)
    session, active = embeddings.create_onnx_session(
        fake_ort, "model.onnx", providers, FakeOpts(), "POWER_EMBED_DEVICE"
    )
    assert active == CPU
    assert session.get_providers() == [CPU]
    assert len(attempts) == 3
    assert attempts[0][0][1]["device_type"] == "GPU"
    assert attempts[1][0][1]["device_type"] == "CPU"
    assert attempts[2] == [(CPU, {"arena_extend_strategy": "kSameAsRequested"})]


def test_create_onnx_session_auto_retries_ov_cpu_when_gpu_degrades_to_cpu(monkeypatch):
    monkeypatch.setattr(embeddings, "_openvino_gpu_accessible", lambda: True)
    monkeypatch.setenv("POWER_EMBED_DEVICE", "auto")
    attempts: list[list[object]] = []

    class DegradingSession:
        def __init__(self, path, *, providers, sess_options):
            attempts.append(providers)
            first = providers[0]
            first_name = first[0] if isinstance(first, tuple) else first
            first_opts = first[1] if isinstance(first, tuple) else {}
            if first_name == OPENVINO and first_opts.get("device_type") == "GPU":
                # ORT internally degraded GPU to CPUExecutionProvider without raising.
                self._bound = [CPU]
            else:
                self._bound = [first_name]

        def get_providers(self):
            return self._bound

    class FakeOpts:
        def add_session_config_entry(self, _k, _v):
            pass

    fake_ort = SimpleNamespace(
        InferenceSession=DegradingSession,
        get_available_providers=lambda: [CPU, OPENVINO],
    )
    providers = embeddings.select_onnx_providers(fake_ort)
    session, active = embeddings.create_onnx_session(
        fake_ort, "model.onnx", providers, FakeOpts(), "POWER_EMBED_DEVICE"
    )
    assert active == OPENVINO
    assert session.get_providers() == [OPENVINO]
    assert len(attempts) == 2
    assert attempts[0][0][1]["device_type"] == "GPU"
    assert attempts[1][0][1]["device_type"] == "CPU"


def test_bge_embed_batch_sorts_by_length_buckets_padding_and_preserves_order(monkeypatch):
    import numpy as np

    recorded_batches: list[list[str]] = []
    padding_calls: list[dict[str, object]] = []

    class FakeTokenizer:
        def enable_padding(self, **kwargs):
            padding_calls.append(kwargs)

        def encode_batch(self, texts):
            recorded_batches.append(list(texts))
            return [SimpleNamespace(ids=[len(t)], attention_mask=[1]) for t in texts]

    class FakeSession:
        def get_providers(self):
            return [OPENVINO]

        def run(self, _outputs, feed):
            ids = feed["input_ids"]
            out = np.zeros((len(ids), 1024), dtype=np.float32)
            for row_idx, seq in enumerate(ids):
                out[row_idx, 0] = float(seq[0])
            return [out]

    mgr = embeddings.BGEM3OnnxManager()
    mgr._session = FakeSession()
    mgr._tokenizer = FakeTokenizer()

    inputs = ["very long text " * 5, "", "a", "medium text", "   ", "tiny"]
    vecs = mgr.embed_batch(inputs, batch_size=2)

    assert len(vecs) == len(inputs)
    # Empty / whitespace inputs return exact zero vectors without running model.
    assert vecs[1] == [0.0] * 1024
    assert vecs[4] == [0.0] * 1024
    # Batches were grouped by ascending string length.
    assert recorded_batches == [
        ["a", "tiny"],
        ["medium text", "very long text " * 5],
    ]
    assert padding_calls == [{"pad_to_multiple_of": 64}, {"pad_to_multiple_of": 64}]

    # Disable bucketing when POWER_EMBED_PAD_MULTIPLE=0.
    monkeypatch.setenv("POWER_EMBED_PAD_MULTIPLE", "0")
    padding_calls.clear()
    mgr.embed_batch(["x", "yy"], batch_size=2)
    assert padding_calls == [{}]


def test_reranker_sorts_by_length_buckets_padding_and_preserves_order(monkeypatch):
    import numpy as np

    monkeypatch.setenv("POWER_RERANKER_BATCH_SIZE", "2")

    recorded_shapes: list[tuple[int, int]] = []
    recorded_docs: list[list[str]] = []

    class FakeTokenizer:
        def token_to_id(self, _tok):
            return 0

        def encode_batch(self, pairs):
            recorded_docs.append([doc for _, doc in pairs])
            return [
                SimpleNamespace(
                    ids=[1] * (len(doc) + 5),
                    attention_mask=[1] * (len(doc) + 5),
                    type_ids=[0] * (len(doc) + 5),
                )
                for _, doc in pairs
            ]

    class FakeSession:
        def get_providers(self):
            return [OPENVINO]

        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(self, _outputs, feed):
            ids = feed["input_ids"]
            recorded_shapes.append(ids.shape)
            # Return distinct logits encoding unpadded sum so order is verifiable.
            logits = np.array([[float(row.sum())] for row in ids], dtype=np.float32)
            return [logits]

    rk = reranker.BGEM3Reranker()
    rk._session = FakeSession()
    rk._tokenizer = FakeTokenizer()

    docs = ["long document " * 8, "bb", "medium length doc", "a"]
    scores = rk.rerank("q", docs)
    assert len(scores) == 4
    # Length-sorted order: "a", "bb" -> batch 1; "medium length doc", "long document "*8 -> batch 2.
    assert recorded_docs == [
        ["a", "bb"],
        ["medium length doc", "long document " * 8],
    ]
    # First batch length (2+5=7) rounds up to 64; second batch (112+5=117) rounds up to 128.
    assert recorded_shapes == [(2, 64), (2, 128)]
    # Output order matches input order (longer doc -> larger sum -> higher score).
    assert scores[3] < scores[1] < scores[2] < scores[0]


def test_index_sync_embed_and_store_sorts_chunks_by_length_and_writes_all_rows(tmp_path: Path):
    import sqlite3

    from power_framework.core import index_sync, searcher

    seen_batches: list[list[str]] = []

    class FakeEmbedder:
        def embed_batch(self, texts: list[str], batch_size: int = 8) -> list[list[float]]:
            seen_batches.append(list(texts))
            return [[float(len(t)), 1.0, 2.0] for t in texts]

    db = tmp_path / "search.db"
    conn = sqlite3.connect(str(db))
    searcher._init_db(conn)
    cur = conn.cursor()

    docs = [
        ("long.md", "L" * 80, 1.0),
        ("short.md", "S" * 5, 1.0),
        ("mid.md", "M" * 30, 1.0),
    ]
    chunks = [
        ("c1", "long.md", "C" * 90, 1.0),
        ("c2", "short.md", "A" * 4, 1.0),
        ("c3", "mid.md", "B" * 25, 1.0),
    ]
    index_sync._embed_and_store(FakeEmbedder(), cur, conn, docs, chunks, limits=(2, 50))
    conn.close()

    assert seen_batches == [
        ["S" * 5, "M" * 30],
        ["L" * 80],
        ["A" * 4, "B" * 25],
        ["C" * 90],
    ]
    verify = sqlite3.connect(str(db))
    assert verify.execute("SELECT COUNT(*) FROM doc_embeddings").fetchone()[0] == 3
    assert verify.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0] == 3
    verify.close()
