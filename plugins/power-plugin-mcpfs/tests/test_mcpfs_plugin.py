"""Unit tests verifying detached mcpfs plugin delegates cleanly to powerd UDS."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
from pathlib import Path

PLUGIN_SRC = Path(__file__).resolve().parents[1] / "src"
if str(PLUGIN_SRC) not in sys.path:
    sys.path.insert(0, str(PLUGIN_SRC))

from power_plugin_mcpfs import (  # noqa: E402
    UPSTREAM_MCPFS_CATALOG_BUDGET_MIB,
    UPSTREAM_MCPFS_FIXED_TIMEOUT_SECS,
    UPSTREAM_MCPFS_STATUS,
    PowerdUdsBridgeClient,
)
from power_plugin_mcpfs.cli import main as plugin_main  # noqa: E402


def test_plugin_does_not_duplicate_policy_or_redaction_or_import_monolith() -> None:
    pkg_dir = PLUGIN_SRC / "power_plugin_mcpfs"
    filenames = {p.name for p in pkg_dir.iterdir() if p.is_file()}
    assert "policy.py" not in filenames
    assert "redaction.py" not in filenames
    for py_file in pkg_dir.glob("*.py"):
        assert "power_framework" not in py_file.read_text(encoding="utf-8")
    assert UPSTREAM_MCPFS_STATUS == "developer-demo-not-production-ready"
    assert UPSTREAM_MCPFS_FIXED_TIMEOUT_SECS == 5
    assert UPSTREAM_MCPFS_CATALOG_BUDGET_MIB == 64


def test_plugin_uds_bridge_delegates_to_powerd_and_rejects_symlink(tmp_path: Path) -> None:
    sock_path = tmp_path / "powerd.sock"
    received: list[dict[str, object]] = []
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    os.chmod(sock_path, 0o600)
    srv.listen(1)

    def _serve() -> None:
        with srv:
            conn, _ = srv.accept()
            with conn:
                raw = conn.recv(4096).decode("utf-8").strip()
                req = json.loads(raw)
                received.append(req)
                conn.sendall(
                    (
                        json.dumps(
                            {
                                "id": req["id"],
                                "ok": True,
                                "result": {"status": "ok", "daemon": "powerd"},
                                "trace_id": req.get("trace_id", "0" * 32),
                            }
                        )
                        + "\n"
                    ).encode("utf-8")
                )

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    client = PowerdUdsBridgeClient(sock_path)
    out = client.call("status", trace_id="a" * 32)
    t.join(timeout=2.0)

    assert out["status"] == "ok"
    assert received[0]["method"] == "status"
    assert received[0]["trace_id"] == "a" * 32

    sym = tmp_path / "sym.sock"
    sym.symlink_to(sock_path)
    bad = PowerdUdsBridgeClient(sym)
    try:
        bad.call("status")
    except PermissionError:
        pass
    else:
        raise AssertionError("Expected PermissionError for symlink socket path")


def test_plugin_cli_doctor_runs_cleanly(tmp_path: Path, capsys: object) -> None:
    assert plugin_main(["doctor", "--socket", str(tmp_path / "absent.sock")]) == 0
    _ = capsys


def test_plugin_rejects_mismatched_uid_socket(tmp_path: Path, monkeypatch: object) -> None:
    sock_path = tmp_path / "foreign.sock"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.close()

    real_lstat = os.lstat

    class _FakeStat:
        def __init__(self, wrapped: os.stat_result) -> None:
            self.st_mode = wrapped.st_mode
            self.st_uid = os.getuid() + 1000

    def _fake_lstat(path: Path | str) -> object:
        res = real_lstat(path)
        if Path(path) == sock_path:
            return _FakeStat(res)
        return res

    monkeypatch.setattr(os, "lstat", _fake_lstat)  # type: ignore[attr-defined]
    client = PowerdUdsBridgeClient(sock_path)
    try:
        client.call("status")
    except PermissionError:
        pass
    else:
        raise AssertionError("Expected PermissionError for mismatched UID socket")
