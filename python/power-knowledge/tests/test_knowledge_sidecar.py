"""Unit and async UDS integration tests for `power-knowledge` sidecar."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from power_knowledge.indexer import KnowledgeIndexer, vault_cache_db_path
from power_knowledge.server import KnowledgeSidecarServer
from power_knowledge.spi import (
    DEFAULT_EMBED_MODEL,
    DEFAULT_RERANK_MODEL,
    ExternalSpiClient,
    SpiConfig,
    SpiSecurityError,
    validate_spi_url,
)
from power_knowledge.vault_ops import (
    READONLY_PROJECTION_BANNER,
    audit_vault,
    generate_readonly_projections,
    plan_or_apply_heal,
)


def _okf_note(title: str, body: str) -> str:
    return (
        "---\n"
        "type: Resource\n"
        f'title: "{title}"\n'
        'description: "Verified test note"\n'
        "tags: [test]\n"
        "timestamp: 2026-12-06T00:00:00Z\n"
        "---\n\n"
        f"# {title}\n\n{body}\n"
    )


def test_spi_url_ssrf_and_2026_apache_defaults() -> None:
    assert "Qwen3-Embedding" in DEFAULT_EMBED_MODEL
    assert "Qwen3-Reranker" in DEFAULT_RERANK_MODEL

    for bad_url in [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://[::1]:8000",
        "http://[::ffff:127.0.0.1]:8000",
        "http://10.0.0.2:8000",
        "file:///etc/passwd",
        "https://user:pass@93.184.216.34",
    ]:
        with pytest.raises(SpiSecurityError):
            validate_spi_url(bad_url, allow_loopback=False)

    assert (
        validate_spi_url("http://127.0.0.1:11434/", allow_loopback=True) == "http://127.0.0.1:11434"
    )
    assert (
        validate_spi_url("http://localhost:11434/v1/", allow_loopback=True)
        == "http://localhost:11434/v1"
    )
    assert (
        validate_spi_url("https://93.184.216.34/v1/", allow_loopback=False)
        == "https://93.184.216.34/v1"
    )


@pytest.mark.asyncio
async def test_incremental_sync_cache_location_and_hybrid_spi_rerank(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    cache_dir = tmp_path / "xdg_cache"
    long_tail = "DETAIL_MARKER_AFTER_2000 " + ("x" * 2100)
    (vault / "rust_broker.md").write_text(
        _okf_note(
            "Rust Broker",
            "Landlock sandbox restricts filesystem and TCP access. Енергія ядра.\n\n" + long_tail,
        ),
        encoding="utf-8",
    )
    (vault / "ledger_wal.md").write_text(
        _okf_note("Ledger WAL", "SQLite WAL guarantees append-only sandbox chain integrity."),
        encoding="utf-8",
    )

    rerank_calls: list[int] = []
    embed_paths: list[str] = []

    class _MockSpiHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path.endswith("/v1/embeddings"):
                embed_paths.append(self.path)
                inputs = req["input"]
                data = []
                for idx, txt in enumerate(inputs):
                    vec = [1.0, 0.0] if "Landlock" in txt else [0.0, 1.0]
                    data.append({"index": idx, "embedding": vec})
                body = json.dumps({"data": data}).encode("utf-8")
            elif self.path.endswith("/v1/rerank"):
                docs = req["documents"]
                rerank_calls.append(len(docs))
                # Deliberately reverse baseline order by scoring ledger_wal higher when requested.
                results = [
                    {
                        "index": idx,
                        "relevance_score": 0.99 if "append-only" in d else 0.15,
                    }
                    for idx, d in enumerate(docs)
                ]
                results.sort(key=lambda r: r["relevance_score"], reverse=True)
                body = json.dumps({"results": results}).encode("utf-8")
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            _ = (fmt, args)

    srv = HTTPServer(("127.0.0.1", 0), _MockSpiHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Use `/v1` suffix to verify endpoint URL does not become `/v1/v1/embeddings`.
        spi = ExternalSpiClient(
            SpiConfig(
                embed_base_url=f"http://127.0.0.1:{port}/v1",
                rerank_base_url=f"http://127.0.0.1:{port}/v1",
                allow_loopback=True,
            )
        )
        indexer = KnowledgeIndexer(vault, spi=spi, cache_root=cache_dir)
        expected_db = vault_cache_db_path(vault, cache_root=cache_dir)
        assert not expected_db.is_relative_to(vault)
        assert indexer.db_path == expected_db

        # Verify lexical-only first sync can be backfilled with embeddings on second sync.
        rep0 = await indexer.sync(with_embeddings=False, trace_id="0" * 32)
        assert rep0.files_indexed == 2
        assert rep0.embeddings_written == 0
        rep1 = await indexer.sync(with_embeddings=True, trace_id="a" * 32)
        assert rep1.files_skipped == 2
        assert rep1.embeddings_written == rep0.chunks_written
        assert "/v1/embeddings" in embed_paths

        # Second hybrid sync with no changes skips all files and writes 0 duplicate embeddings.
        rep2 = await indexer.sync(trace_id="a" * 32)
        assert rep2.files_indexed == 0
        assert rep2.files_skipped == 2
        assert rep2.embeddings_written == 0

        # Modify one file -> only 1 file re-indexed.
        (vault / "rust_broker.md").write_text(
            _okf_note(
                "Rust Broker",
                "Landlock ABI enforces read-only paths and env_clear. Енергія ядра.\n\n"
                + long_tail,
            ),
            encoding="utf-8",
        )
        rep3 = await indexer.sync(trace_id="a" * 32)
        assert rep3.files_indexed == 1
        assert rep3.files_skipped == 1

        lex_ua = await indexer.query("енергія", mode="lexical", limit=5, trace_id="b" * 32)
        assert lex_ua["hits"]
        assert lex_ua["hits"][0]["rel_path"] == "rust_broker.md"

        lex_long = await indexer.query(
            "DETAIL_MARKER_AFTER_2000", mode="lexical", limit=5, trace_id="b" * 32
        )
        assert lex_long["hits"]

        # Hybrid without rerank ranks rust_broker first for "Landlock"; reranker reorders ledger_wal first.
        hyb_no_rerank = await indexer.query(
            "Landlock", mode="hybrid", limit=5, rerank=False, trace_id="c" * 32
        )
        assert hyb_no_rerank["degraded_vector"] is False
        assert hyb_no_rerank["hits"][0]["rel_path"] == "rust_broker.md"

        hyb = await indexer.query(
            "Landlock", mode="hybrid", limit=5, rerank=True, trace_id="c" * 32
        )
        assert hyb["degraded_vector"] is False
        assert rerank_calls
        assert hyb["hits"][0]["rel_path"] == "ledger_wal.md"
    finally:
        srv.shutdown()
        srv.server_close()


def test_okf_audit_heal_with_powerd_report_and_readonly_projection(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "unhealed.md").write_text(
        "# Unhealed Note\n\nNeeds frontmatter here.\n", encoding="utf-8"
    )
    (vault / "dup1.md").write_text(
        _okf_note("Dup1", "Shared heading body\n\nIdentical note body content for ROT check."),
        encoding="utf-8",
    )
    (vault / "dup2.md").write_text(
        _okf_note("Dup1", "Shared heading body\n\nIdentical note body content for ROT check."),
        encoding="utf-8",
    )

    (vault / "expired.md").write_text(
        "---\n"
        "type: Resource\n"
        'title: "Expired Note"\n'
        'description: "Expired expiry check"\n'
        "tags: [test]\n"
        "timestamp: 2025-01-01T00:00:00Z\n"
        "expiry: 2020-01-01\n"
        "---\n\n# Expired\n\nStill long enough body content here for audit.\n",
        encoding="utf-8",
    )

    audit = audit_vault(vault, include_rot=True)
    kinds = {issue["kind"] for issue in audit["issues"]}
    assert "okf_missing" in kinds
    assert "rot_redundant" in kinds
    assert "rot_outdated" in kinds

    powerd_sock = tmp_path / "powerd.sock"
    powerd_calls: list[dict[str, Any]] = []
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(powerd_sock))
    srv.listen(4)

    def _mock_powerd() -> None:
        with srv:
            # Handle status preflight + ledger.append call
            for _ in range(2):
                conn, _ = srv.accept()
                with conn:
                    req = json.loads(conn.recv(8192).decode("utf-8").strip())
                    powerd_calls.append(req)
                    conn.sendall(
                        (
                            json.dumps(
                                {
                                    "id": req["id"],
                                    "ok": True,
                                    "result": {"event_id": "evt_1"},
                                    "trace_id": req["trace_id"],
                                }
                            )
                            + "\n"
                        ).encode("utf-8")
                    )

    t = threading.Thread(target=_mock_powerd, daemon=True)
    t.start()
    healed = plan_or_apply_heal(
        vault,
        apply=True,
        powerd_socket=powerd_sock,
        trace_id="d" * 32,
    )
    t.join(timeout=2.0)

    assert healed["healed_count"] == 1
    assert healed["powerd_audited"] is True
    assert powerd_calls[0]["method"] == "status"
    assert powerd_calls[1]["method"] == "ledger.append"
    assert powerd_calls[1]["params"]["source"] == "power_knowledge"
    assert powerd_calls[1]["trace_id"] == "d" * 32

    proj = generate_readonly_projections(
        vault,
        {
            "project_id": "prj_test",
            "current_phase": "EXECUTION",
            "state_revision": "e" * 64,
            "last_event_sequence": 7,
        },
    )
    status_path = Path(proj["power_status_path"])
    base_path = Path(proj["power_control_base_path"])
    assert (os.stat(status_path).st_mode & 0o777) == 0o400
    assert (os.stat(base_path).st_mode & 0o777) == 0o400
    # Overwriting read-only projections remains idempotent via atomic replace.
    generate_readonly_projections(
        vault,
        {
            "project_id": "prj_test",
            "current_phase": "VALIDATION",
            "state_revision": "f" * 64,
            "last_event_sequence": 8,
        },
    )
    status_txt = status_path.read_text(encoding="utf-8")
    assert READONLY_PROJECTION_BANNER in status_txt
    assert "`VALIDATION`" in status_txt


@pytest.mark.asyncio
async def test_uds_jsonrpc_server_enforces_contracts_and_allowed_root(tmp_path: Path) -> None:
    vault = tmp_path / "workspace" / "vault"
    vault.mkdir(parents=True)
    (vault / "doc.md").write_text(
        _okf_note("Doc", "UDS knowledge server parity check."), encoding="utf-8"
    )
    sock_path = tmp_path / "run" / "knowledge.sock"
    cache_dir = tmp_path / "cache"

    srv = KnowledgeSidecarServer(
        socket_path=sock_path,
        allowed_root=tmp_path / "workspace",
        cache_root=cache_dir,
    )
    await srv.start()
    task = asyncio.create_task(srv.serve_forever())
    try:
        assert (os.stat(sock_path).st_mode & 0o777) == 0o600
        reader, writer = await asyncio.open_unix_connection(str(sock_path))

        sync_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "knowledge.sync",
            "trace_id": "f" * 32,
            "params": {"vault_root": str(vault), "full_rebuild": False, "with_embeddings": False},
        }
        writer.write((json.dumps(sync_req) + "\n").encode("utf-8"))
        await writer.drain()
        sync_resp = json.loads((await reader.readline()).decode("utf-8"))
        assert sync_resp["trace_id"] == "f" * 32
        assert sync_resp["result"]["files_indexed"] == 1

        outside = tmp_path / "outside_vault"
        outside.mkdir()
        escape_req = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "knowledge.audit",
            "trace_id": "f" * 32,
            "params": {"vault_root": str(outside), "include_rot": False},
        }
        writer.write((json.dumps(escape_req) + "\n").encode("utf-8"))
        await writer.drain()
        escape_resp = json.loads((await reader.readline()).decode("utf-8"))
        assert escape_resp["error"]["code"] == -32003

        # Malformed trace_id returns clean JSON-RPC error instead of crashing handler.
        bad_tid = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "knowledge.health",
                    "trace_id": "short_bad_id",
                    "params": {"vault_root": None},
                }
            )
            + "\n"
        )
        writer.write(bad_tid.encode("utf-8"))
        await writer.drain()
        bad_resp = json.loads((await reader.readline()).decode("utf-8"))
        assert bad_resp["error"]["code"] == -32600
        assert bad_resp["trace_id"] == "0" * 32

        writer.close()
        await writer.wait_closed()
    finally:
        task.cancel()
        await srv.close()
