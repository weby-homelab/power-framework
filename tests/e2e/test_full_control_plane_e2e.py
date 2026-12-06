"""Full hybrid control-plane E2E test across compiled Rust `powerd`/`power` and Python sidecar."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from power_knowledge.vault_ops import generate_readonly_projections

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACE_ID = "0123456789abcdef0123456789abcdef"
CAPABILITY_TOKEN = secrets.token_hex(16)


def _rust_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_bins = [
        p
        for p in ("/home/weby/.local/mcpfs-build-env/bin", os.path.expanduser("~/.cargo/bin"))
        if Path(p).is_dir()
    ]
    if extra_bins:
        env["PATH"] = f"{':'.join(extra_bins)}:{env.get('PATH', '')}"
    if Path("/home/weby/.local/mcpfs-build-env/bin/cc").exists():
        env["CC"] = "/home/weby/.local/mcpfs-build-env/bin/cc"
        env["AR"] = "/home/weby/.local/mcpfs-build-env/bin/x86_64-conda-linux-gnu-ar"
        env["CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER"] = (
            "/home/weby/.local/mcpfs-build-env/bin/cc"
        )
    env["CARGO_BUILD_JOBS"] = "4"
    return env


def _ensure_rust_binaries() -> tuple[Path, Path]:
    powerd_bin = REPO_ROOT / "target" / "debug" / "powerd"
    cli_bin = REPO_ROOT / "target" / "debug" / "power"
    if not (powerd_bin.exists() and cli_bin.exists()):
        cargo = shutil.which("cargo", path=_rust_env()["PATH"]) or "cargo"
        subprocess.run(  # noqa: S603
            [cargo, "build", "-p", "powerd", "-p", "power-cli"],
            cwd=REPO_ROOT,
            env=_rust_env(),
            check=True,
        )
    return powerd_bin, cli_bin


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_socket(sock_path: Path, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if sock_path.exists():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(0.5)
                    s.connect(str(sock_path))
                    return
            except OSError:
                pass
        time.sleep(0.05)
    raise TimeoutError(f"Unix socket did not become ready: {sock_path}")


def _uds_rpc(sock_path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(10.0)
        conn.connect(str(sock_path))
        conn.sendall(raw)
        chunks: list[bytes] = []
        while True:
            buf = conn.recv(65536)
            if not buf:
                break
            chunks.append(buf)
            if b"\n" in buf:
                break
    return json.loads(b"".join(chunks).split(b"\n", 1)[0].decode("utf-8"))


async def _read_ws_event_after(port: int, project_id: str, trigger_coro: Any) -> dict[str, Any]:
    """Perform authenticated loopback WebSocket handshake and read one pushed ProjectEvent."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /ws/events?project_id={project_id} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"Origin: http://127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {CAPABILITY_TOKEN}\r\n\r\n"
        )
        writer.write(req.encode("ascii"))
        await writer.drain()
        header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        assert b"101 Switching Protocols" in header_bytes

        # Run caller trigger that emits an event into powerd.
        await trigger_coro()

        head = await asyncio.wait_for(reader.readexactly(2), timeout=5.0)
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", await reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await reader.readexactly(8))[0]
        payload = await asyncio.wait_for(reader.readexactly(length), timeout=5.0)
        return json.loads(payload.decode("utf-8"))
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.mark.asyncio
async def test_full_hybrid_control_plane_e2e(tmp_path: Path) -> None:
    powerd_bin, cli_bin = _ensure_rust_binaries()

    workspace = tmp_path / "workspace"
    vault = workspace / "vault"
    vault.mkdir(parents=True)
    (vault / "architecture.md").write_text(
        "---\n"
        "type: System Guide\n"
        'title: "Hybrid Powerd Topology"\n'
        'description: "Single writer powerd daemon with sidecar search."\n'
        "tags: [powerd, architecture]\n"
        "timestamp: 2026-12-06T00:00:00Z\n"
        "---\n\n# Hybrid Powerd\n\nSingle writer WAL ledger and Landlock broker.\n",
        encoding="utf-8",
    )
    (vault / "rerank_target.md").write_text(
        "---\n"
        "type: Resource\n"
        'title: "Rerank Promoted Note"\n'
        'description: "Promoted via SPI reranker trace propagation."\n'
        "tags: [spi, rerank]\n"
        "timestamp: 2026-12-06T00:00:00Z\n"
        "---\n\n# Rerank Promoted Note\n\nSPI_RERANK_TARGET marker inside Hybrid Powerd context.\n",
        encoding="utf-8",
    )

    spi_trace_ids: list[str | None] = []
    spi_paths: list[str] = []

    class _MockSpiHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            spi_paths.append(self.path)
            spi_trace_ids.append(self.headers.get("X-Trace-Id"))
            length = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path.endswith("/v1/embeddings"):
                data = [
                    {
                        "index": idx,
                        "embedding": [1.0, 0.0] if "Landlock" in txt else [0.2, 0.8],
                    }
                    for idx, txt in enumerate(req["input"])
                ]
                body = json.dumps({"data": data}).encode("utf-8")
            elif self.path.endswith("/v1/rerank"):
                results = [
                    {
                        "index": idx,
                        "relevance_score": 0.98 if "SPI_RERANK_TARGET" in doc else 0.1,
                    }
                    for idx, doc in enumerate(req["documents"])
                ]
                results.sort(key=lambda item: item["relevance_score"], reverse=True)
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

    spi_srv = HTTPServer(("127.0.0.1", 0), _MockSpiHandler)
    spi_port = spi_srv.server_address[1]
    spi_thread = threading.Thread(target=spi_srv.serve_forever, daemon=True)
    spi_thread.start()

    powerd_sock = tmp_path / "run" / "powerd.sock"
    knowledge_sock = tmp_path / "run" / "knowledge.sock"
    ledger_db = tmp_path / "ledger.db"
    http_port = _free_loopback_port()

    sidecar_env = os.environ.copy()
    sidecar_env["PYTHONPATH"] = str(REPO_ROOT / "python" / "power-knowledge" / "src")
    sidecar_env["XDG_CACHE_HOME"] = str(tmp_path / "xdg_cache")
    sidecar_env["POWER_EMBED_BASE_URL"] = f"http://127.0.0.1:{spi_port}"
    sidecar_env["POWER_RERANK_BASE_URL"] = f"http://127.0.0.1:{spi_port}"
    sidecar_env["POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI"] = "1"
    sidecar_env["POWER_EMBED_NUM_THREADS"] = "4"

    sidecar_proc: subprocess.Popen[bytes] | None = None
    powerd_proc: subprocess.Popen[bytes] | None = None
    try:
        sidecar_proc = subprocess.Popen(  # noqa: S603
            [
                sys.executable,
                "-m",
                "power_knowledge",
                "--socket",
                str(knowledge_sock),
                "--allowed-root",
                str(workspace),
                "--powerd-socket",
                str(powerd_sock),
            ],
            env=sidecar_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        powerd_proc = subprocess.Popen(  # noqa: S603
            [
                str(powerd_bin),
                "--ledger-db",
                str(ledger_db),
                "--socket",
                str(powerd_sock),
                "--http-bind",
                f"127.0.0.1:{http_port}",
                "--knowledge-socket",
                str(knowledge_sock),
                "--capability-token",
                CAPABILITY_TOKEN,
                "--workspace-root",
                str(workspace),
                "--web-dir",
                str(REPO_ROOT / "web"),
            ],
            env=_rust_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_for_socket(knowledge_sock)
        _wait_for_socket(powerd_sock)

        # 1. CLI status reports healthy powerd + live knowledge sidecar.
        status_proc = subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "--json",
                "--trace-id",
                TRACE_ID,
                "status",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        status_json = json.loads(status_proc.stdout)
        assert status_json["status"] == "ok"
        assert status_json["knowledge_sidecar"]["available"] is True

        # 2. Live WebSocket push receives ledger append emitted via Rust CLI with unified trace_id.
        async def _trigger_append() -> None:
            subprocess.run(  # noqa: S603
                [
                    str(cli_bin),
                    "--socket",
                    str(powerd_sock),
                    "--trace-id",
                    TRACE_ID,
                    "ledger",
                    "append",
                    "--project",
                    "prj_e2e",
                    "--event-type",
                    "observation.recorded",
                    "--actor",
                    "e2e_cli",
                    "--payload",
                    '{"note":"Hybrid E2E"}',
                ],
                check=True,
                capture_output=True,
                text=True,
            )

        ws_event = await _read_ws_event_after(http_port, "prj_e2e", _trigger_append)
        assert ws_event["project_id"] == "prj_e2e"
        assert ws_event["correlation_id"] == TRACE_ID

        # Verify chain integrity & replay state via CLI and project 0o444 read-only Obsidian views.
        subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "ledger",
                "verify",
                "--project",
                "prj_e2e",
            ],
            check=True,
        )
        state_proc = subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "--json",
                "ledger",
                "state",
                "--project",
                "prj_e2e",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        state_json = json.loads(state_proc.stdout)
        proj = generate_readonly_projections(vault, state_json)
        assert (os.stat(proj["power_status_path"]).st_mode & 0o777) == 0o444
        assert (os.stat(proj["power_control_base_path"]).st_mode & 0o777) == 0o444

        # 3. Landlock constrained exec via CLI + HTTP inspection of BrokerAuditEvent.
        exec_proc = subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "--json",
                "--trace-id",
                TRACE_ID,
                "exec",
                "--profile",
                "readonly",
                "--actor",
                "e2e_broker",
                "--audit-project",
                "prj_e2e",
                "/bin/sh",
                "--",
                "-c",
                "echo hello_powerd",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        assert "hello_powerd" in exec_proc.stdout

        # 3b. Negative broker checks: Landlock blocks /etc/shadow & HTTP rejects workspace_write.
        denied_exec = subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "--json",
                "--trace-id",
                TRACE_ID,
                "exec",
                "--profile",
                "readonly",
                "--actor",
                "e2e_broker",
                "/bin/sh",
                "--",
                "-c",
                "cat /etc/shadow",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert denied_exec.returncode != 0 or json.loads(denied_exec.stdout)["exit_code"] != 0

        headers = {
            "Authorization": f"Bearer {CAPABILITY_TOKEN}",
            "Origin": f"http://127.0.0.1:{http_port}",
            "X-Trace-Id": TRACE_ID,
        }
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{http_port}", timeout=10.0
        ) as client:
            forbid_resp = await client.post(
                "/api/v1/exec",
                headers=headers,
                json={
                    "capability_profile": "workspace_write",
                    "command": "/bin/sh",
                    "args": ["-c", "echo blocked"],
                    "actor": "http_client",
                },
            )
            assert forbid_resp.status_code == 403

            ev_resp = await client.get(
                "/api/v1/projects/prj_e2e/events?from_sequence=1", headers=headers
            )
            assert ev_resp.status_code == 200
            events = ev_resp.json()["events"]
            broker_events = [e for e in events if e.get("source") == "power_broker"]
            assert broker_events
            assert all(e["correlation_id"] == TRACE_ID for e in broker_events)

            # 4. Static thin SPA served cleanly via `powerd --web-dir`.
            spa_resp = await client.get("/")
            assert spa_resp.status_code == 200
            assert "P.O.W.E.R. Control Plane" in spa_resp.text

            # 5. Knowledge sync routed through powerd Streamable HTTP `/mcp` -> sidecar -> SPI.
            mcp_headers = {**headers, "MCP-Protocol-Version": "2026-07-28"}
            mcp_sync_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {
                        "name": "knowledge_query",
                        "arguments": {"action": "sync", "vault_root": str(vault)},
                    },
                },
            )
            assert mcp_sync_resp.status_code == 200
            sync_sc = mcp_sync_resp.json()["result"]["structuredContent"]
            assert sync_sc["degraded"] is False
            assert sync_sc["data"]["embeddings_written"] >= 2

            search_resp = await client.post(
                "/api/v1/search",
                headers=headers,
                json={
                    "vault_root": str(vault),
                    "query": "Hybrid Powerd",
                    "mode": "hybrid",
                    "limit": 5,
                    "rerank": True,
                },
            )
            assert search_resp.status_code == 200
            search_body = search_resp.json()
            assert search_body["degraded"] is False
            assert search_body["data"]["hits"][0]["rel_path"] == "rerank_target.md"
            assert "/v1/embeddings" in spi_paths
            assert "/v1/rerank" in spi_paths
            assert TRACE_ID in spi_trace_ids

        # 6. `power mcp-proxy` stdio client -> powerd Streamable HTTP 2026-07-28.
        mcp_requests = (
            "\n".join(
                [
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "initialize",
                            "params": {"protocolVersion": "2026-07-28"},
                        }
                    ),
                    json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": 3,
                            "method": "tools/call",
                            "params": {
                                "name": "ledger_verify",
                                "arguments": {"project_id": "prj_e2e", "include_state": True},
                            },
                        }
                    ),
                ]
            )
            + "\n"
        )
        proxy_proc = subprocess.run(  # noqa: S603
            [
                str(cli_bin),
                "--socket",
                str(powerd_sock),
                "--trace-id",
                TRACE_ID,
                "mcp-proxy",
            ],
            input=mcp_requests,
            capture_output=True,
            text=True,
            check=True,
        )
        mcp_lines = [json.loads(line) for line in proxy_proc.stdout.splitlines() if line.strip()]
        assert len(mcp_lines) == 3
        assert len(mcp_lines[1]["result"]["tools"]) == 7
        sc = mcp_lines[2]["result"]["structuredContent"]
        assert sc["verification"]["valid"] is True
        assert sc["historical_state"]["project_id"] == "prj_e2e"
        assert sc["trace_id"] == TRACE_ID

        # 7. Graceful degradation: stopping Python sidecar leaves ledger/broker healthy.
        sidecar_proc.terminate()
        sidecar_proc.wait(timeout=5)
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{http_port}", timeout=5.0
        ) as client:
            deg_health = await client.get(
                "/api/v1/health", headers={"Origin": f"http://127.0.0.1:{http_port}"}
            )
            assert deg_health.status_code == 200
            body = deg_health.json()
            assert body["status"] == "ok"
            assert body["knowledge_sidecar"]["available"] is False

            deg_search = await client.post(
                "/api/v1/search",
                headers=headers,
                json={"vault_root": str(vault), "query": "Hybrid", "mode": "lexical", "limit": 5},
            )
            assert deg_search.status_code == 200
            assert deg_search.json()["degraded"] is True

            # Verify ledger & broker keep operating normally after sidecar termination.
            post_deg_append = await client.post(
                "/api/v1/projects/prj_e2e/events",
                headers=headers,
                json={
                    "event_type": "observation.recorded",
                    "actor": "e2e_post_degradation",
                    "payload": {"status": "continued_without_sidecar"},
                },
            )
            assert post_deg_append.status_code == 201
            post_deg_exec = await client.post(
                "/api/v1/exec",
                headers=headers,
                json={
                    "capability_profile": "readonly",
                    "command": "/usr/bin/env",
                    "args": [],
                    "actor": "e2e_post_degradation",
                },
            )
            assert post_deg_exec.status_code == 200
    finally:
        for proc in (powerd_proc, sidecar_proc):
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=5)
        spi_srv.shutdown()
        spi_srv.server_close()
