#!/usr/bin/env python3
"""Minimal zero-dependency static SPA server + same-origin proxy to `powerd`."""

from __future__ import annotations

import http.server
import json
import os
import posixpath
import urllib.error
import urllib.request
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

MAX_PROXY_BODY_BYTES = 1_048_576
PROXY_PREFIXES = ("/api/", "/mcp")


class SpaProxyHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static SPA files, exact `/healthz`, and same-origin proxy to `POWERD_API_URL`."""

    power_version: str = os.getenv("POWER_VERSION", "3.7.17")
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
        if clean_path.startswith("/api/"):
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
        raw_len = self.headers.get("Content-Length")
        body_bytes: bytes | None = None
        if raw_len is not None:
            if not raw_len.isdigit() or int(raw_len) > MAX_PROXY_BODY_BYTES:
                self.send_error(413, "Payload Too Large")
                return
            body_bytes = self.rfile.read(int(raw_len))

        target = f"{self.powerd_api_url}{self.path}"
        fwd_headers: dict[str, str] = {}
        for h in (
            "Authorization",
            "X-Power-Capability",
            "X-Trace-Id",
            "Content-Type",
            "MCP-Protocol-Version",
            "Mcp-Method",
        ):
            val = self.headers.get(h)
            if val is not None:
                fwd_headers[h] = val
        req = urllib.request.Request(target, data=body_bytes, headers=fwd_headers, method=method)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                payload = resp.read(MAX_PROXY_BODY_BYTES)
                self.send_response(resp.status)
                for h in ("Content-Type", "X-Trace-Id"):
                    val = resp.headers.get(h)
                    if val is not None:
                        self.send_header(h, val)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        except urllib.error.HTTPError as exc:
            err_body = exc.read(65536)
            self.send_response(exc.code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)
        except OSError as exc:
            err_body = json.dumps({"error": f"powerd upstream unavailable: {exc}"}).encode("utf-8")
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_body)))
            self.end_headers()
            self.wfile.write(err_body)


def main() -> None:
    host = os.getenv("POWER_WEB_HOST", "127.0.0.1")
    port = int(os.getenv("POWER_WEB_PORT", "8080"))
    directory = str(Path(__file__).resolve().parent)
    handler_cls = partial(SpaProxyHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer((host, port), handler_cls)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
