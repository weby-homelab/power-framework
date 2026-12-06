"""CLI adapter for ``power integrations mcpfs`` and ``python -m power_framework.mcpfs``."""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger(__name__)
_DEFAULT_STARTUP_TIMEOUT_S = 15.0


def register_mcpfs_subparser(integration_sub: argparse._SubParsersAction[Any]) -> None:
    """Register ``mcpfs`` subcommands under ``power integrations``."""
    p_mcpfs = integration_sub.add_parser(
        "mcpfs",
        help="Manage the optional POWER MCPFS FUSE3 bridge (disabled by default)",
    )
    add_mcpfs_subcommands(p_mcpfs)


def add_mcpfs_subcommands(parser: argparse.ArgumentParser) -> None:
    """Attach MCPFS lifecycle subcommands to a parser."""
    sub = parser.add_subparsers(dest="mcpfs_command", required=True)

    p_doc = sub.add_parser("doctor", help="Check OS, FUSE3, pinned binary, and mount health")
    p_doc.set_defaults(func=cmd_mcpfs)

    p_inst = sub.add_parser("install", help="Verify and install pinned upstream mcpfs-fusefs")
    p_inst.add_argument("--source-dir", required=True, help="Pinned openai/mcpfs checkout path")
    p_inst.add_argument("--binary", default=None, help="Optional built mcpfs-fusefs binary path")
    p_inst.add_argument("--apply", action="store_true", help="Apply installation")
    p_inst.add_argument("--approved", action="store_true", help="Explicitly approve install")
    p_inst.set_defaults(func=cmd_mcpfs)

    p_mount = sub.add_parser("mount", help="Mount scoped POWER capabilities over Linux FUSE3")
    p_mount.add_argument("path", help="Path to the POWER vault")
    p_mount.add_argument("--scope", default="default", help="Isolated mount scope name")
    p_mount.add_argument("--project", default=None, help="Optional vault-relative project folder")
    p_mount.add_argument(
        "--profile",
        choices=["readonly", "operator", "disabled"],
        default="readonly",
        help="Capability profile (default: readonly)",
    )
    p_mount.add_argument("--mountpoint", default=None, help="Explicit private mountpoint")
    p_mount.add_argument(
        "--enable",
        action="store_true",
        help="Explicitly opt in to mounting MCPFS for this session",
    )
    p_mount.add_argument(
        "--timeout",
        type=float,
        default=_DEFAULT_STARTUP_TIMEOUT_S,
        help="Mount readiness timeout in seconds",
    )
    p_mount.set_defaults(func=cmd_mcpfs)

    p_status = sub.add_parser("status", help="Inspect live MCPFS mount and backend status")
    p_status.add_argument("--scope", default=None, help="Scope name (default: all)")
    p_status.set_defaults(func=cmd_mcpfs)

    p_list = sub.add_parser("list", help="List all tracked MCPFS mounts")
    p_list.set_defaults(func=cmd_mcpfs)

    p_refresh = sub.add_parser("refresh", help="Unmount and remount a scope to refresh catalog")
    p_refresh.add_argument("--scope", default="default", help="Scope name to refresh")
    p_refresh.add_argument(
        "--timeout",
        type=float,
        default=_DEFAULT_STARTUP_TIMEOUT_S,
        help="Mount readiness timeout in seconds",
    )
    p_refresh.set_defaults(func=cmd_mcpfs)

    p_unmount = sub.add_parser("unmount", help="Revoke and unmount an active MCPFS mount")
    p_unmount.add_argument("--scope", default="default", help="Scope name to unmount")
    p_unmount.add_argument("--all", action="store_true", help="Unmount all managed scopes")
    p_unmount.set_defaults(func=cmd_mcpfs)

    p_uninst = sub.add_parser(
        "uninstall",
        help="Remove MCPFS bridge artifacts without touching vaults or POWER configs",
    )
    p_uninst.add_argument("--apply", action="store_true", help="Apply removal")
    p_uninst.add_argument("--approved", action="store_true", help="Explicitly approve removal")
    p_uninst.set_defaults(func=cmd_mcpfs)


def _write_json(payload: object) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def cmd_mcpfs(args: argparse.Namespace) -> int:
    """Execute one ``mcpfs`` lifecycle subcommand with redacted diagnostics."""
    from .lifecycle import (
        apply_install_plan,
        build_install_plan,
        doctor,
        list_mounts,
        mount,
        refresh,
        status,
        uninstall,
        unmount,
    )
    from .redaction import redact_secrets

    try:
        command = args.mcpfs_command
        if command == "doctor":
            _write_json(doctor())
            return 0
        if command == "install":
            plan = build_install_plan(
                source_dir=Path(args.source_dir),
                binary=Path(args.binary) if args.binary else None,
            )
            _write_json(
                apply_install_plan(plan, approved=bool(args.approved)) if args.apply else plan
            )
            return 0
        if command == "mount":
            _write_json(
                mount(
                    args.path,
                    scope=args.scope,
                    project=args.project,
                    profile=args.profile,
                    mountpoint=Path(args.mountpoint) if args.mountpoint else None,
                    enable=bool(args.enable),
                    startup_timeout=float(args.timeout),
                )
            )
            return 0
        if command == "status":
            _write_json(status(args.scope))
            return 0
        if command == "list":
            _write_json({"mounts": list_mounts()})
            return 0
        if command == "refresh":
            _write_json(refresh(args.scope, startup_timeout=float(args.timeout)))
            return 0
        if command == "unmount":
            _write_json(unmount(args.scope, all_mounts=bool(args.all)))
            return 0
        if command == "uninstall":
            _write_json(uninstall(apply=bool(args.apply), approved=bool(args.approved)))
            return 0
        raise ValueError(f"Unsupported mcpfs subcommand: {command}")
    except (
        FileNotFoundError,
        KeyError,
        PermissionError,
        RuntimeError,
        ValueError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        safe_msg = redact_secrets(str(exc))
        logger.error("MCPFS command failed: %s", safe_msg)
        sys.stderr.write(f"power mcpfs error: {safe_msg}\n")
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Standalone entry point for ``python -m power_framework.mcpfs``."""
    parser = argparse.ArgumentParser(
        prog="power-mcpfs",
        description="Manage the optional POWER MCPFS FUSE3 bridge.",
    )
    add_mcpfs_subcommands(parser)
    args = parser.parse_args(list(argv) if argv is not None else None)
    return cmd_mcpfs(args)
