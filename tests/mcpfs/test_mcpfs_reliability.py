"""Reliability and failure-handling tests for POWER MCPFS lifecycle."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from power_framework.mcpfs import UPSTREAM_MCPFS_COMMIT
from power_framework.mcpfs.lifecycle import (
    _installed_binary_info,
    apply_install_plan,
    build_install_plan,
    mount,
    refresh,
    status,
    unmount,
)

UPSTREAM_DIR = Path("/home/weby/projects/openai-mcpfs-upstream")
UPSTREAM_BIN = UPSTREAM_DIR / "target" / "release" / "mcpfs-fusefs"


def test_missing_or_tampered_binary_fails_closed(
    sample_vault: Path,
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    with pytest.raises(RuntimeError, match="Verified pinned mcpfs-fusefs binary is not installed"):
        mount(
            sample_vault,
            enable=True,
            runtime_root=runtime_root,
            data_root=data_root,
        )

    # Tamper binary after writing fake manifest -> verification rejects it.
    (data_root / "bin").mkdir(parents=True)
    binary = data_root / "bin" / "mcpfs-fusefs"
    binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(binary, 0o700)
    (data_root / "manifest.json").write_text(
        json.dumps(
            {
                "upstream_commit": UPSTREAM_MCPFS_COMMIT,
                "cargo_lock_sha256": "0" * 64,
                "binary_sha256": "1" * 64,
            }
        ),
        encoding="utf-8",
    )
    assert _installed_binary_info(data_root)["verified"] is False
    with pytest.raises(RuntimeError, match="Verified pinned mcpfs-fusefs"):
        mount(sample_vault, enable=True, runtime_root=runtime_root, data_root=data_root)


def test_startup_timeout_and_broken_server_leave_zero_orphans(
    sample_vault: Path,
    tmp_path: Path,
) -> None:
    if not UPSTREAM_BIN.is_file() or not Path("/dev/fuse").exists():
        pytest.skip("BLOCKED: compiled upstream mcpfs-fusefs or /dev/fuse unavailable")

    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    apply_install_plan(plan, approved=True)

    try:
        with pytest.raises(RuntimeError, match="failed to become ready"):
            mount(
                sample_vault,
                scope="broken",
                enable=True,
                startup_timeout=3.0,
                runtime_root=runtime_root,
                data_root=data_root,
                server_module="power_framework.mcpfs.nonexistent_module",
            )
    finally:
        unmount("broken", runtime_root=runtime_root)

    st = status("broken", runtime_root=runtime_root)
    assert st["health"] == "stopped"
    assert st["fuse_mounted"] is False
    assert st["pid_alive"] is False


def test_unavailable_fuse_reports_clean_error(
    sample_vault: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not UPSTREAM_BIN.is_file():
        pytest.skip("BLOCKED: compiled upstream mcpfs-fusefs unavailable")

    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    apply_install_plan(plan, approved=True)

    monkeypatch.setattr("power_framework.mcpfs.lifecycle.shutil.which", lambda name: None)
    with pytest.raises(RuntimeError, match="fusermount3 is required"):
        mount(sample_vault, enable=True, runtime_root=runtime_root, data_root=data_root)


def test_sigkill_crash_recovery_and_idempotent_unmount(
    sample_vault: Path,
    tmp_path: Path,
) -> None:
    if not UPSTREAM_BIN.is_file() or not Path("/dev/fuse").exists():
        pytest.skip("BLOCKED: compiled upstream mcpfs-fusefs or /dev/fuse unavailable")

    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    apply_install_plan(plan, approved=True)

    try:
        info = mount(
            sample_vault,
            scope="crash",
            profile="readonly",
            enable=True,
            runtime_root=runtime_root,
            data_root=data_root,
        )
        pid = int(info["pid"])
        assert info["health"] == "healthy"

        # Simulate abrupt crash (SIGKILL) on mcpfs-fusefs.
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                break
            if not Path(f"/proc/{pid}").exists():
                break
            time.sleep(0.05)

        st = status("crash", runtime_root=runtime_root)
        assert st["pid_alive"] is False

        # Refresh/remount recovers cleanly from the stale state.
        recovered = refresh("crash", runtime_root=runtime_root, data_root=data_root)
        assert recovered["health"] == "healthy"
        assert int(recovered["pid"]) != pid

        # Duplicate mount with identical settings is idempotent.
        dup = mount(
            sample_vault,
            scope="crash",
            profile="readonly",
            enable=True,
            runtime_root=runtime_root,
            data_root=data_root,
        )
        assert dup["status"] == "already_mounted"

        # Different configuration on same scope fails cleanly.
        with pytest.raises(RuntimeError, match="already mounted with a different configuration"):
            mount(
                sample_vault,
                scope="crash",
                profile="operator",
                enable=True,
                runtime_root=runtime_root,
                data_root=data_root,
            )
    finally:
        unmount("crash", runtime_root=runtime_root)
        again = unmount("crash", runtime_root=runtime_root)
        assert again["status"] == "already_unmounted"


def test_disabled_mcpfs_does_not_affect_core_cli(sample_vault: Path) -> None:
    power_bin = str(Path(sys.executable).with_name("power"))
    res = subprocess.run(  # noqa: S603
        [power_bin, "doctor", str(sample_vault), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode in {0, 1}, res.stderr
    payload = json.loads(res.stdout)
    assert payload["vault"]["exists"] is True
    assert payload["bootstrap"]["capabilities"]["cli_count"] == 27
