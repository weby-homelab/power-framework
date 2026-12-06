"""Optional CLI integration hooks for ``power-plugin-mcpfs``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .bridge import (
    UPSTREAM_MCPFS_CATALOG_BUDGET_MIB,
    UPSTREAM_MCPFS_FIXED_TIMEOUT_SECS,
    UPSTREAM_MCPFS_STATUS,
    PowerdUdsBridgeClient,
)


def register_mcpfs_subparser(integration_sub: Any) -> None:
    """Attach optional ``mcpfs`` plugin commands when plugin is installed."""
    p_mcpfs = integration_sub.add_parser(
        "mcpfs", help="Optional detached FUSE3 bridge plugin delegating to powerd"
    )
    sub = p_mcpfs.add_subparsers(dest="mcpfs_action", required=True)
    p_doc = sub.add_parser("doctor", help="Check powerd socket and upstream mcpfs constraints")
    p_doc.add_argument("--socket", type=Path, default=None)
    p_doc.set_defaults(func=_cmd_doctor)


def _cmd_doctor(args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {
        "schema_version": "power.plugin-mcpfs.v1",
        "upstream_status": UPSTREAM_MCPFS_STATUS,
        "upstream_limits": {
            "fixed_tool_timeout_secs": UPSTREAM_MCPFS_FIXED_TIMEOUT_SECS,
            "catalog_budget_mib": UPSTREAM_MCPFS_CATALOG_BUDGET_MIB,
        },
        "powerd_reachable": False,
    }
    try:
        client = PowerdUdsBridgeClient(args.socket)
        payload["powerd_status"] = client.call("status")
        payload["powerd_reachable"] = True
    except (OSError, RuntimeError, PermissionError) as exc:
        payload["error"] = str(exc)
    print(json.dumps(payload, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Standalone entry point for ``python -m power_plugin_mcpfs``."""
    parser = argparse.ArgumentParser(prog="power-plugin-mcpfs")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--socket", type=Path, default=None)
    ns = parser.parse_args(argv)
    if ns.cmd == "doctor":
        return _cmd_doctor(ns)
    return 1
