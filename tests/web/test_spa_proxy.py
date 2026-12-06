"""Unit tests for `web/server.py` upstream proxy route allowlist."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType


def _load_web_server() -> ModuleType:
    server_path = Path(__file__).resolve().parents[2] / "web" / "server.py"
    spec = importlib.util.spec_from_file_location("power_web_spa_server", server_path)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    ("method", "raw_path", "expected"),
    [
        ("GET", "/api/v1/health", "/api/v1/health"),
        ("POST", "/api/v1/exec", "/api/v1/exec"),
        ("POST", "/api/v1/search", "/api/v1/search"),
        ("POST", "/mcp", "/mcp"),
        ("GET", "/mcp", "/mcp"),
        ("GET", "/api/v1/projects/prj_alpha-1.0/state", "/api/v1/projects/prj_alpha-1.0/state"),
        ("POST", "/api/v1/projects/prj_alpha-1.0/events", "/api/v1/projects/prj_alpha-1.0/events"),
        ("GET", "/api/v1/projects/prj_alpha-1.0/events", "/api/v1/projects/prj_alpha-1.0/events"),
        (
            "GET",
            "/api/v1/projects/prj_alpha-1.0/events?from_sequence=42",
            "/api/v1/projects/prj_alpha-1.0/events?from_sequence=42",
        ),
    ],
)
def test_resolve_upstream_path_allows_valid_routes(
    method: str, raw_path: str, expected: str
) -> None:
    mod = _load_web_server()
    assert mod._resolve_upstream_path(method, raw_path) == expected


@pytest.mark.parametrize(
    ("method", "raw_path"),
    [
        ("GET", "//evil.com/api/v1/health"),
        ("GET", "https://evil.com/api/v1/health"),
        ("GET", "/api/v1/health?extra=1"),
        ("GET", "/api/v1/projects/../etc/state"),
        ("GET", "/api/v1/projects/a@b/state"),
        ("GET", "/api/v1/projects/.hidden/state"),
        ("GET", "/api/v1/projects/p1/events?from_sequence=1&evil=x"),
        ("GET", "/api/v1/projects/p1/events?from_sequence=abc"),
        ("GET", "/api/v1/projects/p1/events?from_sequence=-1"),
        ("GET", "/api/v1/admin"),
        ("POST", "/api/v1/health"),
        ("GET", "/api/v1/exec"),
    ],
)
def test_resolve_upstream_path_rejects_ssrf_and_unknown_routes(method: str, raw_path: str) -> None:
    mod = _load_web_server()
    assert mod._resolve_upstream_path(method, raw_path) is None
