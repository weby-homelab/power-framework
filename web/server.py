#!/usr/bin/env python3
"""Minimal zero-dependency static SPA server + same-origin proxy to `powerd`."""

from __future__ import annotations

import http.client
import http.server
import json
import os
import posixpath
import string
from functools import partial
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

MAX_PROXY_BODY_BYTES = 1_048_576
PROXY_PREFIXES = ("/api/", "/mcp")
_SAFE_ID_MAP: dict[str, str] = {ch: ch for ch in (string.ascii_letters + string.digits + "._-")}
_STATIC_UPSTREAM_ROUTES: dict[tuple[str, str], str] = {
    ("GET", "/api/v1/health"): "/api/v1/health",
    ("POST", "/api/v1/exec"): "/api/v1/exec",
    ("POST", "/api/v1/search"): "/api/v1/search",
    ("GET", "/mcp"): "/mcp",
    ("POST", "/mcp"): "/mcp",
}


def _resolve_upstream_path(method: str, raw_request_path: str) -> str | None:
    """Validate and reconstruct an allowlisted `powerd` upstream path without taint flow."""
    parsed = urlsplit(raw_request_path)
    if parsed.scheme or parsed.netloc or parsed.path.startswith("//"):
        return None

    static_target = _STATIC_UPSTREAM_ROUTES.get((method, parsed.path))
    if static_target is not None:
        return static_target if not parsed.query else None

    parts = parsed.path.split("/")
    if len(parts) != 6 or parts[:4] != ["", "api", "v1", "projects"]:
        return None

    raw_pid = parts[4]
    if not (1 <= len(raw_pid) <= 128) or not raw_pid[0].isalnum():
        return None
    if any(ch not in _SAFE_ID_MAP for ch in raw_pid):
        return None
    safe_pid = "".join(_SAFE_ID_MAP[ch] for ch in raw_pid)

    resource = parts[5]
    if method == "GET" and resource == "state":
        return f"/api/v1/projects/{safe_pid}/state" if not parsed.query else None
    if method == "POST" and resource == "events":
        return f"/api/v1/projects/{safe_pid}/events" if not parsed.query else None
    if method == "GET" and resource == "events":
        if not parsed.query:
            return f"/api/v1/projects/{safe_pid}/events"
        try:
            params = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            return None
        if set(params.keys()) != {"from_sequence"}:
            return None
        vals = params["from_sequence"]
        if len(vals) != 1 or not vals[0].isdigit():
            return None
        seq = int(vals[0])
        if seq < 0:
            return None
        return f"/api/v1/projects/{safe_pid}/events?from_sequence={seq:d}"
    return None


class SpaProxyHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static SPA files, exact `/healthz`, and same-origin proxy to `POWERD_API_URL`."""

    power_version: str = os.getenv("POWER_VERSION", "3.8.1")
    powerd_api_url: str = os.getenv("POWERD_API_URL", "http://127.0.0.1:7420").rstrip("/")

    def do_GET(self) -> None:
        clean_path = urlsplit(self.path).path
        if clean_path == "/healthz":
            body = json.dumps({"status": "ok", "version": self.power_version}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if clean_path.startswith("/api/") or clean_path == "/mcp":
            self._proxy_request("GET")
            return
        normalized = posixpath.normpath(clean_path)
        if normalized in {"/", "/index.html", "/styles.css", "/app.js", "/healthz"}:
            super().do_GET()
            return
        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        clean_path = urlsplit(self.path).path
        if any(clean_path == p or clean_path.startswith(p) for p in PROXY_PREFIXES):
            self._proxy_request("POST")
            return
        self.send_error(404, "Not Found")

    def _proxy_request(self, method: str) -> None:
        upstream_path = _resolve_upstream_path(method, self.path)
        if upstream_path is None:
            self.send_error(404, "Not Found")
            return

        raw_len = self.headers.get("Content-Length")
        body_bytes: bytes | None = None
        if raw_len is not None:
            if not raw_len.isdigit() or int(raw_len) > MAX_PROXY_BODY_BYTES:
                self.send_error(413, "Payload Too Large")
                return
            body_bytes = self.rfile.read(int(raw_len))

        base = urlsplit(self.powerd_api_url)
        if base.scheme not in {"http", "https"} or not base.hostname:
            err_body = json.dumps({"error": "invalid POWERD_API_URL configuration"}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)
            return

        fwd_headers: dict[str, str] = {}
        for h in (
            "Authorization",
            "X-Power-Capability",
            "X-Trace-Id",
            "Content-Type",
            "MCP-Protocol-Version",
            "Mcp-Method",
            "Origin",
        ):
            val = self.headers.get(h)
            if val is not None:
                fwd_headers[h] = val

        conn: http.client.HTTPConnection
        if base.scheme == "https":
            conn = http.client.HTTPSConnection(base.hostname, base.port or 443, timeout=15)
        else:
            conn = http.client.HTTPConnection(base.hostname, base.port or 80, timeout=15)
        try:
            conn.request(method, upstream_path, body=body_bytes, headers=fwd_headers)
            resp = conn.getresponse()
            payload = resp.read(MAX_PROXY_BODY_BYTES)
            self.send_response(resp.status)
            for h in ("Content-Type", "X-Trace-Id"):
                val = resp.getheader(h)
                if val is not None:
                    self.send_header(h, val)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (OSError, http.client.HTTPException) as exc:
            err_body = json.dumps({"error": f"powerd upstream unavailable: {exc}"}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)
        finally:
            conn.close()


def main() -> None:
    host = os.getenv("POWER_WEB_HOST", "127.0.0.1")
    port = int(os.getenv("POWER_WEB_PORT", "8080"))
    directory = str(Path(__file__).resolve().parent)
    handler_cls = partial(SpaProxyHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer((host, port), handler_cls)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
