"""Thin UDS bridge delegating all MCPFS tool/resource operations to ``powerd``.

Keeps zero duplicated policy or redaction logic outside Rust ``powerd`` / ``power-broker``.
"""

from __future__ import annotations

import json
import os
import socket
import stat
import struct
from pathlib import Path
from typing import Any

UPSTREAM_MCPFS_STATUS = "developer-demo-not-production-ready"
UPSTREAM_MCPFS_FIXED_TIMEOUT_SECS = 5
UPSTREAM_MCPFS_CATALOG_BUDGET_MIB = 64
_MAX_UDS_RESPONSE_BYTES = 4 * 1024 * 1024


def get_runtime_socket_path(explicit: Path | None = None) -> Path:
    """Resolve the ``powerd`` UDS path without falling back to shared world-writable directories."""
    if explicit is not None:
        return explicit
    env_sock = os.getenv("POWERD_SOCKET")
    if env_sock:
        return Path(env_sock)
    runtime_dir = os.getenv("XDG_RUNTIME_DIR")
    if runtime_dir:
        return Path(runtime_dir) / "power" / "powerd.sock"
    msg = "Missing powerd socket path: set POWERD_SOCKET or XDG_RUNTIME_DIR"
    raise RuntimeError(msg)


def _validate_same_uid_socket(sock_path: Path) -> None:
    st = os.lstat(sock_path)
    if stat.S_ISLNK(st.st_mode):
        msg = f"Refusing symlink at powerd socket path: {sock_path}"
        raise PermissionError(msg)
    if not stat.S_ISSOCK(st.st_mode):
        msg = f"Path is not a Unix domain socket: {sock_path}"
        raise RuntimeError(msg)
    if st.st_uid != os.getuid():
        msg = f"Socket UID {st.st_uid} does not match current UID {os.getuid()}"
        raise PermissionError(msg)


class PowerdUdsBridgeClient:
    """Minimal synchronous Unix Domain Socket client forwarding requests to ``powerd``."""

    def __init__(self, socket_path: Path | None = None, *, timeout_secs: float = 10.0) -> None:
        self.socket_path = get_runtime_socket_path(socket_path)
        self.timeout_secs = timeout_secs
        self._next_id = 1

    def call(
        self, method: str, params: dict[str, Any] | None = None, *, trace_id: str | None = None
    ) -> dict[str, Any]:
        """Forward a control-plane or MCP request directly over authenticated ``powerd.sock``."""
        _validate_same_uid_socket(self.socket_path)
        req_id = self._next_id
        self._next_id += 1
        envelope: dict[str, Any] = {
            "id": req_id,
            "method": method,
            "params": params or {},
        }
        if trace_id is not None:
            envelope["trace_id"] = trace_id

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(self.timeout_secs)
            conn.connect(str(self.socket_path))
            if hasattr(socket, "SO_PEERCRED"):
                raw_cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                _, peer_uid, _ = struct.unpack("3i", raw_cred)
                if peer_uid != os.getuid():
                    msg = f"Connected powerd peer UID {peer_uid} != current UID {os.getuid()}"
                    raise PermissionError(msg)
            conn.sendall((json.dumps(envelope, separators=(",", ":")) + "\n").encode("utf-8"))
            chunks: list[bytes] = []
            total = 0
            while True:
                buf = conn.recv(65536)
                if not buf:
                    break
                total += len(buf)
                if total > _MAX_UDS_RESPONSE_BYTES:
                    msg = "powerd UDS response exceeded 4 MiB limit"
                    raise RuntimeError(msg)
                chunks.append(buf)
                if b"\n" in buf:
                    break
        raw_line = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8").strip()
        if not raw_line:
            msg = "powerd closed UDS stream without response"
            raise RuntimeError(msg)
        resp = json.loads(raw_line)
        if not isinstance(resp, dict) or not resp.get("ok"):
            raise RuntimeError(str(resp.get("error", "powerd UDS request failed")))
        result = resp.get("result")
        return result if isinstance(result, dict) else {"value": result}
