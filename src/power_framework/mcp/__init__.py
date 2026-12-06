"""P.O.W.E.R. MCP Server package."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .power_server import mcp, run

__all__ = ["mcp", "run"]


def __getattr__(name: str) -> Any:
    if name in {"mcp", "run"}:
        from . import power_server

        return getattr(power_server, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
