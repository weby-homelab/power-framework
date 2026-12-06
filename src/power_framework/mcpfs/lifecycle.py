"""Unprivileged FUSE3 lifecycle, provenance install, and rollback for POWER MCPFS."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import math
import os
import platform
import shutil
import signal
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from power_framework.core import __version__, validate_vault_path
from power_framework.core.utils import atomic_write

from . import (
    MCPFS_SCHEMA_VERSION,
    UPSTREAM_CARGO_LOCK_SHA256,
    UPSTREAM_LICENSE_SHA256,
    UPSTREAM_MCPFS_COMMIT,
    UPSTREAM_MCPFS_LICENSE,
    UPSTREAM_MCPFS_REPO,
    UPSTREAM_NOTICE_SHA256,
)
from .policy import MCPFSPolicyContext, validate_profile_name, validate_scope_name
from .redaction import redact_secrets, sanitize_mapping, scrubbed_subprocess_env

if TYPE_CHECKING:
    from collections.abc import Iterator

DEFAULT_STARTUP_TIMEOUT_S = 15.0
DEFAULT_SHUTDOWN_TIMEOUT_S = 5.0
_MANIFEST_FILENAME = "manifest.json"
_BINARY_NAME = "mcpfs-fusefs"
_SUBDIRS = (".state", ".locks", ".logs", ".revoked")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _data_dir(data_root: Path | None = None) -> Path:
    """Return the managed user-local installation directory for MCPFS artifacts."""
    if data_root is not None:
        raw = Path(data_root).expanduser()
    else:
        override = os.getenv("POWER_MCPFS_DATA_DIR")
        if override:
            raw = Path(override).expanduser()
        else:
            xdg_data = os.getenv("XDG_DATA_HOME")
            base = Path(xdg_data).expanduser() if xdg_data else (Path.home() / ".local" / "share")
            raw = base / "power" / "mcpfs"
    if raw.is_symlink():
        raise PermissionError("MCPFS data directory must not be a symlink")
    return raw.resolve(strict=False)


def _validate_private_dir(path: Path) -> None:
    """Ensure an existing directory is non-symlink, user-owned, and private (0700)."""
    st = path.lstat()
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise PermissionError(f"MCPFS runtime path must be a regular directory: {path.name}")
    if st.st_uid != os.geteuid():
        raise PermissionError(f"MCPFS runtime path must be owned by current user: {path.name}")
    if stat.S_IMODE(st.st_mode) & 0o077 != 0:
        raise PermissionError(f"MCPFS runtime path must not be group/world accessible: {path.name}")


def _runtime_dir(runtime_root: Path | None = None, *, create: bool = True) -> Path:
    """Resolve and validate the private ``0700`` user runtime directory."""
    if runtime_root is not None:
        base = Path(runtime_root).expanduser()
    else:
        override = os.getenv("POWER_MCPFS_RUNTIME_DIR")
        if override:
            base = Path(override).expanduser()
        else:
            xdg_runtime = os.getenv("XDG_RUNTIME_DIR")
            if not xdg_runtime:
                raise RuntimeError("XDG_RUNTIME_DIR is not set; refusing shared /tmp mount root")
            base = Path(xdg_runtime) / "power" / "mcpfs"

    if base.is_symlink() or (base.parent.exists() and base.parent.is_symlink()):
        raise PermissionError("MCPFS runtime directory must not be a symlink")

    if base.exists():
        _validate_private_dir(base)
        for sub in _SUBDIRS:
            subdir = base / sub
            if subdir.exists():
                _validate_private_dir(subdir)
    elif create:
        base.parent.mkdir(parents=True, exist_ok=True)
        base.mkdir(mode=0o700, exist_ok=True)
        os.chmod(base, 0o700)
        _validate_private_dir(base)

    if create:
        for sub in _SUBDIRS:
            subdir = base / sub
            if subdir.exists():
                _validate_private_dir(subdir)
            else:
                subdir.mkdir(mode=0o700, exist_ok=True)
                os.chmod(subdir, 0o700)

    return base.resolve() if base.exists() else base


@contextmanager
def _lock_file(lock_path: Path) -> Iterator[None]:
    if lock_path.is_symlink():
        raise PermissionError("MCPFS lock path must not be a symlink")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(lock_path, flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


@contextmanager
def _lifecycle_lock(runtime: Path) -> Iterator[None]:
    """Serialize mount, refresh, unmount, and uninstall operations across scopes."""
    locks_dir = runtime / ".locks"
    locks_dir.mkdir(mode=0o700, exist_ok=True)
    with _lock_file(locks_dir / "_lifecycle.lock"):
        yield


def _read_mountinfo() -> list[tuple[Path, str]]:
    """Return ``(mountpoint, fstype)`` entries from ``/proc/self/mountinfo``."""
    mountinfo = Path("/proc/self/mountinfo")
    if not mountinfo.is_file():
        return []
    entries: list[tuple[Path, str]] = []
    for line in mountinfo.read_text(encoding="utf-8", errors="replace").splitlines():
        if " - " not in line:
            continue
        left, right = line.split(" - ", 1)
        left_parts = left.split(" ")
        right_parts = right.split(" ")
        if len(left_parts) < 5 or not right_parts:
            continue
        raw_mount = (
            left_parts[4]
            .replace("\\040", " ")
            .replace("\\011", "\t")
            .replace("\\012", "\n")
            .replace("\\134", "\\")
        )
        fstype = right_parts[0]
        entries.append((Path(raw_mount), fstype))
    return entries


def _is_fuse_mounted(mountpoint: Path) -> bool:
    """Return True if ``mountpoint`` appears in ``/proc/self/mountinfo`` as FUSE."""
    target = mountpoint.resolve(strict=False)
    return any(mp == target and fstype.startswith("fuse") for mp, fstype in _read_mountinfo())


def _read_pid_starttime(pid: int) -> int | None:
    """Read process start time (jiffies) from ``/proc/<pid>/stat`` to guard PID reuse."""
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        after_comm = stat_text.split(") ", 1)[1].split()
        return int(after_comm[19])
    except (OSError, ValueError, IndexError):
        return None


def _reap_child(pid: int, *, timeout: float = 0.5) -> None:
    """Reap a direct child PID briefly so terminated processes leave no zombie."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            reaped_pid, _ = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return
        if reaped_pid == pid:
            return
        if time.monotonic() >= deadline:
            return
        time.sleep(0.02)


def _pid_matches_mcpfs(pid: int, *, expected_starttime: int | None = None) -> bool:
    """Verify PID is alive, matches recorded start time, and is ``mcpfs-fusefs``."""
    if pid <= 1:
        return False
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)
    if expected_starttime is not None:
        actual_start = _read_pid_starttime(pid)
        if actual_start is None or actual_start != expected_starttime:
            return False
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    try:
        raw = cmdline_path.read_bytes()
    except OSError:
        return False
    args = [part.decode("utf-8", errors="replace") for part in raw.split(b"\x00") if part]
    if not args:
        # Empty cmdline indicates an exiting or zombie process; try reaping before returning.
        with contextlib.suppress(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
        return False
    return Path(args[0]).name == _BINARY_NAME


def _installed_binary_info(data_root: Path | None = None) -> dict[str, Any]:
    """Inspect the installed pinned ``mcpfs-fusefs`` binary and manifest."""
    try:
        root = _data_dir(data_root)
    except PermissionError as exc:
        return {
            "installed": False,
            "verified": False,
            "error": str(exc),
            "upstream_commit": UPSTREAM_MCPFS_COMMIT,
            "expected_cargo_lock_sha256": UPSTREAM_CARGO_LOCK_SHA256,
        }
    manifest_path = root / _MANIFEST_FILENAME
    binary_path = root / "bin" / _BINARY_NAME
    lock_copy = root / "Cargo.lock"
    result: dict[str, Any] = {
        "data_dir": str(root),
        "manifest_path": str(manifest_path),
        "binary_path": str(binary_path),
        "installed": False,
        "verified": False,
        "upstream_commit": UPSTREAM_MCPFS_COMMIT,
        "expected_cargo_lock_sha256": UPSTREAM_CARGO_LOCK_SHA256,
    }
    if (
        manifest_path.is_symlink()
        or binary_path.is_symlink()
        or not manifest_path.is_file()
        or not binary_path.is_file()
    ):
        return result
    try:
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return result

    actual_sha = _sha256_file(binary_path)
    expected_sha = manifest_data.get("binary_sha256")
    commit_ok = manifest_data.get("upstream_commit") == UPSTREAM_MCPFS_COMMIT
    lock_manifest_ok = manifest_data.get("cargo_lock_sha256") == UPSTREAM_CARGO_LOCK_SHA256
    lock_disk_ok = (
        not lock_copy.is_symlink()
        and lock_copy.is_file()
        and _sha256_file(lock_copy) == UPSTREAM_CARGO_LOCK_SHA256
    )
    executable_ok = os.access(binary_path, os.X_OK)
    verified = bool(
        commit_ok
        and lock_manifest_ok
        and lock_disk_ok
        and executable_ok
        and isinstance(expected_sha, str)
        and actual_sha == expected_sha
    )
    result.update(
        {
            "installed": True,
            "verified": verified,
            "actual_binary_sha256": actual_sha,
            "manifest_binary_sha256": expected_sha,
            "license": manifest_data.get("license"),
            "installed_at": manifest_data.get("installed_at"),
        }
    )
    return result


def build_install_plan(
    *,
    source_dir: Path | None = None,
    binary: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Build a dry-run install plan verifying pinned upstream provenance without executing."""
    if source_dir is None:
        raise ValueError(
            "source_dir pointing to the pinned openai/mcpfs checkout is required for provenance verification"
        )
    src = Path(source_dir).expanduser().resolve(strict=True)
    lock_path = src / "Cargo.lock"
    license_path = src / "LICENSE"
    notice_path = src / "NOTICE"
    for req_file in (lock_path, license_path, notice_path):
        if req_file.is_symlink() or not req_file.is_file():
            raise FileNotFoundError(f"Missing required upstream file: {req_file.name}")

    lock_sha = _sha256_file(lock_path)
    license_sha = _sha256_file(license_path)
    notice_sha = _sha256_file(notice_path)
    if lock_sha != UPSTREAM_CARGO_LOCK_SHA256:
        raise ValueError(
            f"Cargo.lock SHA-256 mismatch: expected {UPSTREAM_CARGO_LOCK_SHA256}, got {lock_sha}"
        )
    if license_sha != UPSTREAM_LICENSE_SHA256:
        raise ValueError("LICENSE SHA-256 mismatch against pinned upstream release")
    if notice_sha != UPSTREAM_NOTICE_SHA256:
        raise ValueError("NOTICE SHA-256 mismatch against pinned upstream release")

    if (src / ".git").exists():
        git_bin = shutil.which("git")
        if git_bin:
            head = subprocess.run(  # noqa: S603 - fixed local git rev-parse
                [git_bin, "rev-parse", "HEAD"],
                cwd=src,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            if head != UPSTREAM_MCPFS_COMMIT:
                raise ValueError(
                    f"Upstream commit mismatch: expected {UPSTREAM_MCPFS_COMMIT}, got {head}"
                )

    raw_bin = (
        Path(binary).expanduser()
        if binary is not None
        else (src / "target" / "release" / _BINARY_NAME)
    )
    if raw_bin.is_symlink():
        raise ValueError("mcpfs-fusefs binary must not be a symlink")
    bin_src = raw_bin.resolve(strict=True)
    try:
        bin_src.relative_to(src)
    except ValueError as exc:
        raise ValueError("mcpfs-fusefs binary must reside inside verified source_dir") from exc
    if not bin_src.is_file() or not os.access(bin_src, os.X_OK):
        raise ValueError("mcpfs-fusefs binary must be an executable regular file")

    bin_sha = _sha256_file(bin_src)
    target_root = _data_dir(data_root)
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "install",
        "status": "ready",
        "source_dir": str(src),
        "source_binary": str(bin_src),
        "target_dir": str(target_root),
        "target_binary": str(target_root / "bin" / _BINARY_NAME),
        "upstream_repo": UPSTREAM_MCPFS_REPO,
        "upstream_commit": UPSTREAM_MCPFS_COMMIT,
        "license": UPSTREAM_MCPFS_LICENSE,
        "cargo_lock_sha256": lock_sha,
        "license_sha256": license_sha,
        "notice_sha256": notice_sha,
        "binary_sha256": bin_sha,
    }


def apply_install_plan(plan: dict[str, Any], *, approved: bool = False) -> dict[str, Any]:
    """Install the verified pinned ``mcpfs-fusefs`` binary and provenance manifest."""
    if not approved:
        raise PermissionError("MCPFS install requires explicit approved=True")
    if plan.get("status") != "ready":
        raise ValueError("Install plan is not ready")

    src_dir = Path(str(plan["source_dir"]))
    src_bin = Path(str(plan["source_binary"]))
    if src_bin.is_symlink() or not src_bin.is_file():
        raise ValueError("Source binary is missing or is a symlink")
    if _sha256_file(src_bin) != plan["binary_sha256"]:
        raise ValueError("Binary digest changed since plan creation")

    probe = subprocess.run(  # noqa: S603 - approved pinned binary --help check
        [str(src_bin), "--help"],
        env=scrubbed_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if probe.returncode != 0:
        raise RuntimeError(f"mcpfs-fusefs --help failed (exit {probe.returncode})")

    target_root = Path(str(plan["target_dir"]))
    if target_root.is_symlink():
        raise PermissionError("Target install directory must not be a symlink")
    bin_dir = target_root / "bin"
    if bin_dir.is_symlink():
        raise PermissionError("Target bin directory must not be a symlink")
    bin_dir.mkdir(parents=True, exist_ok=True)
    target_bin = bin_dir / _BINARY_NAME
    if target_bin.is_symlink():
        raise PermissionError("Target binary path must not be a symlink")

    tmp_bin = bin_dir / f".{_BINARY_NAME}.tmp.{os.getpid()}"
    try:
        shutil.copyfile(src_bin, tmp_bin)
        os.chmod(tmp_bin, 0o700)
        os.replace(tmp_bin, target_bin)
    except Exception:
        if tmp_bin.exists():
            tmp_bin.unlink()
        raise

    for name in ("LICENSE", "NOTICE", "Cargo.lock"):
        dst = target_root / name
        if dst.is_symlink():
            raise PermissionError(f"Target provenance file {name} must not be a symlink")
        shutil.copyfile(src_dir / name, dst)
        os.chmod(dst, 0o600)

    manifest_payload = {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "upstream_repo": plan["upstream_repo"],
        "upstream_commit": plan["upstream_commit"],
        "license": plan["license"],
        "cargo_lock_sha256": plan["cargo_lock_sha256"],
        "license_sha256": plan["license_sha256"],
        "notice_sha256": plan["notice_sha256"],
        "binary_sha256": plan["binary_sha256"],
        "installed_at": datetime.now(UTC).isoformat(),
    }
    manifest_path = target_root / _MANIFEST_FILENAME
    atomic_write(
        manifest_path,
        json.dumps(manifest_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    os.chmod(manifest_path, 0o600)
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "install",
        "status": "applied",
        "target_binary": str(target_bin),
        "binary_sha256": plan["binary_sha256"],
        "upstream_commit": plan["upstream_commit"],
    }


def doctor(
    *,
    runtime_root: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Run read-only diagnostics for POWER MCPFS prerequisites and active mounts."""
    os_name = platform.system()
    uid = os.geteuid()
    dev_fuse = Path("/dev/fuse")
    fusermount3 = shutil.which("fusermount3")
    bash_bin = shutil.which("bash")
    fuse_rw = dev_fuse.exists() and os.access(dev_fuse, os.R_OK | os.W_OK)

    try:
        import mcp  # noqa: F401

        mcp_sdk_ok = True
    except ImportError:
        mcp_sdk_ok = False

    runtime_ok = False
    runtime_error: str | None = None
    runtime_path_str: str | None = None
    try:
        rt = _runtime_dir(runtime_root, create=False)
        runtime_path_str = str(rt)
        if rt.exists():
            _validate_private_dir(rt)
            runtime_ok = True
        else:
            runtime_ok = bool(rt.parent.is_dir() and not rt.parent.is_symlink() and uid != 0)
    except (PermissionError, RuntimeError, OSError) as exc:
        runtime_error = str(exc)

    binary_info = _installed_binary_info(data_root)
    mounts = list_mounts(runtime_root=runtime_root)
    enabled_flag = os.getenv("POWER_MCPFS_ENABLED") == "1"

    ready = bool(
        os_name == "Linux"
        and uid != 0
        and fuse_rw
        and fusermount3
        and bash_bin
        and mcp_sdk_ok
        and runtime_ok
        and binary_info["verified"]
    )
    return sanitize_mapping(
        {
            "schema_version": MCPFS_SCHEMA_VERSION,
            "power_version": __version__,
            "ready": ready,
            "enabled_by_env": enabled_flag,
            "default_enabled": False,
            "os": os_name,
            "arch": platform.machine(),
            "uid": uid,
            "non_root": uid != 0,
            "fuse": {
                "device_exists": dev_fuse.exists(),
                "device_rw": fuse_rw,
                "fusermount3": fusermount3,
            },
            "bash": bash_bin,
            "mcp_sdk_available": mcp_sdk_ok,
            "runtime_dir": runtime_path_str,
            "runtime_dir_ok": runtime_ok,
            "runtime_error": runtime_error,
            "binary": binary_info,
            "mounts": mounts,
        }
    )


def _state_file(runtime: Path, scope: str) -> Path:
    return runtime / ".state" / f"{scope}.json"


def _revocation_file(runtime: Path, scope: str) -> Path:
    return runtime / ".revoked" / f"{scope}.revoked"


def _log_file(runtime: Path, scope: str) -> Path:
    return runtime / ".logs" / f"{scope}.log"


def _read_state(path: Path) -> dict[str, Any] | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _inspect_mount_record(state: dict[str, Any]) -> dict[str, Any]:
    mountpoint = Path(str(state.get("mountpoint", "")))
    pid = int(state.get("pid", 0) or 0)
    raw_start = state.get("pid_starttime")
    expected_start = int(raw_start) if isinstance(raw_start, int) and raw_start > 0 else None
    fuse_mounted = _is_fuse_mounted(mountpoint) if mountpoint else False
    pid_alive = _pid_matches_mcpfs(pid, expected_starttime=expected_start)
    revoked = bool(state.get("revoked")) or (
        bool(state.get("revocation_file")) and Path(str(state["revocation_file"])).exists()
    )
    search_ok = False
    if fuse_mounted and pid_alive and not revoked:
        search_path = mountpoint / "search"
        try:
            search_ok = search_path.is_file() and os.access(search_path, os.R_OK | os.X_OK)
        except OSError:
            search_ok = False

    if fuse_mounted and pid_alive and not revoked:
        health = "healthy" if search_ok else "degraded"
    elif fuse_mounted and not pid_alive:
        health = "stale"
    elif revoked:
        health = "revoked"
    else:
        health = "stopped"

    return sanitize_mapping(
        {
            "scope": state.get("scope"),
            "profile": state.get("profile"),
            "project_scope": state.get("project_scope"),
            "mountpoint": str(mountpoint),
            "pid": pid,
            "pid_alive": pid_alive,
            "fuse_mounted": fuse_mounted,
            "search_accessible": search_ok,
            "revoked": revoked,
            "health": health,
            "started_at": state.get("started_at"),
            "binary_sha256": state.get("binary_sha256"),
        }
    )


def list_mounts(*, runtime_root: Path | None = None) -> list[dict[str, Any]]:
    """List all tracked MCPFS mount states and their live FUSE health."""
    try:
        runtime = _runtime_dir(runtime_root, create=False)
    except (PermissionError, RuntimeError, OSError):
        return []
    state_dir = runtime / ".state"
    if not state_dir.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(state_dir.glob("*.json")):
        state = _read_state(path)
        if state is not None:
            records.append(_inspect_mount_record(state))
    return records


def status(scope: str | None = None, *, runtime_root: Path | None = None) -> dict[str, Any]:
    """Return live status for one scope or all MCPFS mounts."""
    if scope is not None:
        validate_scope_name(scope)
        runtime = _runtime_dir(runtime_root, create=False)
        state = _read_state(_state_file(runtime, scope))
        if state is None:
            return {
                "schema_version": MCPFS_SCHEMA_VERSION,
                "scope": scope,
                "health": "stopped",
                "fuse_mounted": False,
                "pid_alive": False,
            }
        return {"schema_version": MCPFS_SCHEMA_VERSION, **_inspect_mount_record(state)}
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "mounts": list_mounts(runtime_root=runtime_root),
    }


def _fusermount_unmount(mountpoint: Path, *, lazy: bool = False) -> bool:
    fusermount3 = shutil.which("fusermount3")
    if not fusermount3:
        return False
    flag = "-uz" if lazy else "-u"
    res = subprocess.run(  # noqa: S603 - fixed local fusermount3 call
        [fusermount3, flag, "--", str(mountpoint)],
        env=scrubbed_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    return res.returncode == 0


def _signal_mcpfs_group(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, sig)


def _terminate_pid_if_mcpfs(pid: int, *, expected_starttime: int | None = None) -> None:
    if not _pid_matches_mcpfs(pid, expected_starttime=expected_starttime):
        return
    _signal_mcpfs_group(pid, signal.SIGTERM)
    deadline = time.monotonic() + DEFAULT_SHUTDOWN_TIMEOUT_S
    while time.monotonic() < deadline:
        if not _pid_matches_mcpfs(pid, expected_starttime=expected_starttime):
            _reap_child(pid, timeout=1.0)
            return
        time.sleep(0.05)
    if _pid_matches_mcpfs(pid, expected_starttime=expected_starttime):
        _signal_mcpfs_group(pid, signal.SIGKILL)
        _reap_child(pid, timeout=2.0)
        proc_deadline = time.monotonic() + 1.0
        proc_dir = Path(f"/proc/{pid}")
        while proc_dir.exists() and time.monotonic() < proc_deadline:
            time.sleep(0.02)


def _cleanup_stale_state(runtime: Path, scope: str, state: dict[str, Any]) -> None:
    mountpoint = Path(str(state.get("mountpoint", "")))
    pid = int(state.get("pid", 0) or 0)
    raw_start = state.get("pid_starttime")
    expected_start = int(raw_start) if isinstance(raw_start, int) and raw_start > 0 else None
    owned_mountpoint = bool(state.get("owned_mountpoint", True))

    if pid and _pid_matches_mcpfs(pid, expected_starttime=expected_start):
        _terminate_pid_if_mcpfs(pid, expected_starttime=expected_start)

    if mountpoint and _is_fuse_mounted(mountpoint):
        if not _fusermount_unmount(mountpoint, lazy=False):
            _fusermount_unmount(mountpoint, lazy=True)
        if _is_fuse_mounted(mountpoint):
            raise RuntimeError(f"Failed to unmount FUSE mountpoint for scope '{scope}'")

    if (
        owned_mountpoint
        and mountpoint
        and not _is_fuse_mounted(mountpoint)
        and not mountpoint.is_symlink()
        and mountpoint.is_dir()
    ):
        with contextlib.suppress(OSError):
            mountpoint.rmdir()

    for path in (_state_file(runtime, scope), _revocation_file(runtime, scope)):
        if path.exists():
            path.unlink()


def revoke(scope: str = "default", *, runtime_root: Path | None = None) -> dict[str, Any]:
    """Revoke an active MCPFS mount session immediately before unmounting."""
    scope = validate_scope_name(scope)
    runtime = _runtime_dir(runtime_root, create=True)
    with _lifecycle_lock(runtime):
        rev_path = _revocation_file(runtime, scope)
        atomic_write(rev_path, json.dumps({"revoked": True, "scope": scope}) + "\n")
        os.chmod(rev_path, 0o600)
        state_path = _state_file(runtime, scope)
        state = _read_state(state_path)
        if state is not None:
            state["revoked"] = True
            atomic_write(state_path, json.dumps(state, sort_keys=True) + "\n")
            os.chmod(state_path, 0o600)
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "revoke",
        "scope": scope,
        "revoked": True,
    }


def _mount_locked(
    runtime: Path,
    vault_root: Path,
    *,
    scope: str,
    project: str | None,
    profile: str,
    mountpoint: Path | None,
    startup_timeout: float,
    binary_info: dict[str, Any],
    server_module: str,
) -> dict[str, Any]:
    validated_profile = validate_profile_name(profile)
    if mountpoint is not None:
        raw_mp = Path(mountpoint).expanduser()
        if raw_mp.is_symlink() or (raw_mp.parent.exists() and raw_mp.parent.is_symlink()):
            raise PermissionError("Mountpoint must not be a symlink")
        target_mount = raw_mp.resolve(strict=False)
        owned_mountpoint = False
    else:
        target_mount = runtime / scope
        owned_mountpoint = True

    state_path = _state_file(runtime, scope)
    existing = _read_state(state_path)
    if existing is not None:
        inspected = _inspect_mount_record(existing)
        if inspected["health"] in {"healthy", "degraded"}:
            if (
                existing.get("vault_root") == str(vault_root)
                and existing.get("profile") == validated_profile
                and existing.get("project_scope") == project
                and existing.get("mountpoint") == str(target_mount)
                and existing.get("server_module", "power_framework.mcpfs.server") == server_module
            ):
                return {
                    "schema_version": MCPFS_SCHEMA_VERSION,
                    "action": "mount",
                    "status": "already_mounted",
                    **inspected,
                }
            raise RuntimeError(f"Scope '{scope}' is already mounted with a different configuration")
        _cleanup_stale_state(runtime, scope, existing)

    if _is_fuse_mounted(target_mount):
        raise RuntimeError(f"Mountpoint {target_mount} is already in use by another mount")
    if target_mount.is_symlink():
        raise PermissionError("Mountpoint must not be a symlink")
    if target_mount.exists():
        if not target_mount.is_dir():
            raise NotADirectoryError(f"Mountpoint is not a directory: {target_mount}")
        if any(target_mount.iterdir()):
            raise ValueError(f"Mountpoint directory must be empty: {target_mount}")
    else:
        target_mount.mkdir(mode=0o700, exist_ok=True)
        owned_mountpoint = True

    if owned_mountpoint:
        os.chmod(target_mount, 0o700)

    rev_path = _revocation_file(runtime, scope)
    if rev_path.exists():
        rev_path.unlink()

    binary_path = Path(str(binary_info["binary_path"]))
    state_payload: dict[str, Any] = {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "scope": scope,
        "profile": validated_profile,
        "vault_root": str(vault_root),
        "project_scope": project,
        "mountpoint": str(target_mount),
        "owned_mountpoint": owned_mountpoint,
        "server_module": server_module,
        "pid": 0,
        "pid_starttime": None,
        "revoked": False,
        "revocation_file": str(rev_path),
        "binary_sha256": binary_info["actual_binary_sha256"],
        "upstream_commit": UPSTREAM_MCPFS_COMMIT,
        "started_at": datetime.now(UTC).isoformat(),
    }

    child_env = scrubbed_subprocess_env(
        extra={
            "POWER_VAULT_DIR": str(vault_root),
            "POWER_MCPFS_ENABLED": "1",
            "POWER_MCPFS_PROFILE": validated_profile,
            "POWER_MCPFS_SCOPE": scope,
            "POWER_MCPFS_STATE_FILE": str(state_path),
            "POWER_MCPFS_REVOCATION_FILE": str(rev_path),
            "POWER_MODEL_OFFLINE": "1",
            "HF_HUB_OFFLINE": "1",
            "OMP_NUM_THREADS": "4",
            "POWER_EMBED_NUM_THREADS": "4",
        }
    )
    if project is not None:
        child_env["POWER_MCPFS_PROJECT"] = project
    repo_src = str(Path(__file__).resolve().parents[2])
    child_env["PYTHONPATH"] = repo_src

    log_path = _log_file(runtime, scope)
    if log_path.is_symlink():
        raise PermissionError("MCPFS log file must not be a symlink")

    pid = 0
    pid_starttime: int | None = None
    try:
        atomic_write(state_path, json.dumps(state_payload, sort_keys=True) + "\n")
        os.chmod(state_path, 0o600)

        argv = [
            str(binary_path),
            "mount",
            "stdio://",
            str(target_mount),
            "--",
            sys.executable,
            "-m",
            server_module,
        ]
        pid = os.posix_spawn(
            str(binary_path),
            argv,
            child_env,
            file_actions=[
                (os.POSIX_SPAWN_OPEN, 0, "/dev/null", os.O_RDONLY, 0),
                (
                    os.POSIX_SPAWN_OPEN,
                    1,
                    str(log_path),
                    os.O_CREAT | os.O_WRONLY | os.O_TRUNC,
                    0o600,
                ),
                (os.POSIX_SPAWN_DUP2, 1, 2),
            ],
            setpgroup=0,
        )
        pid_starttime = _read_pid_starttime(pid)
        state_payload["pid"] = pid
        state_payload["pid_starttime"] = pid_starttime
        atomic_write(state_path, json.dumps(state_payload, sort_keys=True) + "\n")
        os.chmod(state_path, 0o600)

        deadline = time.monotonic() + startup_timeout
        ready = False
        while time.monotonic() < deadline:
            if not _pid_matches_mcpfs(pid, expected_starttime=pid_starttime):
                break
            if _is_fuse_mounted(target_mount) and (target_mount / "search").is_file():
                ready = True
                break
            time.sleep(0.05)

        if not ready:
            _cleanup_stale_state(runtime, scope, state_payload)
            log_tail = ""
            if log_path.is_file():
                log_tail = redact_secrets(
                    log_path.read_text(encoding="utf-8", errors="replace")[-500:]
                )
            raise RuntimeError(
                f"MCPFS FUSE mount failed to become ready within {startup_timeout:.1f}s"
                + (f": {log_tail.strip()}" if log_tail.strip() else "")
            )
    except BaseException:
        with contextlib.suppress(Exception):
            _cleanup_stale_state(runtime, scope, state_payload)
        raise

    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "mount",
        "status": "mounted",
        **_inspect_mount_record(state_payload),
    }


def mount(
    vault_path: str | Path,
    *,
    scope: str = "default",
    project: str | None = None,
    profile: str = "readonly",
    mountpoint: Path | None = None,
    enable: bool = False,
    startup_timeout: float = DEFAULT_STARTUP_TIMEOUT_S,
    runtime_root: Path | None = None,
    data_root: Path | None = None,
    server_module: str = "power_framework.mcpfs.server",
) -> dict[str, Any]:
    """Mount a scoped POWER MCPFS FUSE3 filesystem as an unprivileged user."""
    if os.geteuid() == 0:
        raise PermissionError("POWER MCPFS refuses to mount as root (UID 0)")
    if not enable and os.getenv("POWER_MCPFS_ENABLED") != "1":
        raise PermissionError(
            "POWER MCPFS is disabled by default; pass --enable or set POWER_MCPFS_ENABLED=1"
        )
    if math.isnan(startup_timeout) or math.isinf(startup_timeout) or startup_timeout <= 0:
        raise ValueError("startup_timeout must be a finite positive number")

    scope = validate_scope_name(scope)
    validated_profile = validate_profile_name(profile)
    if validated_profile == "disabled":
        raise PermissionError("Cannot mount MCPFS with profile 'disabled'")

    vault_root = validate_vault_path(str(vault_path))
    if project is not None:
        MCPFSPolicyContext(
            vault_root=vault_root,
            profile=validated_profile,
            scope=scope,
            enabled=True,
            project_scope=project,
        )

    binary_info = _installed_binary_info(data_root)
    if not binary_info["verified"]:
        raise RuntimeError(
            "Verified pinned mcpfs-fusefs binary is not installed; run `power integrations mcpfs install` first"
        )

    if not Path("/dev/fuse").exists() or not os.access("/dev/fuse", os.R_OK | os.W_OK):
        raise RuntimeError("/dev/fuse is unavailable for unprivileged FUSE mount")
    if not shutil.which("fusermount3"):
        raise RuntimeError("fusermount3 is required for unprivileged FUSE mount")

    runtime = _runtime_dir(runtime_root, create=True)
    with _lifecycle_lock(runtime):
        return _mount_locked(
            runtime,
            vault_root,
            scope=scope,
            project=project,
            profile=validated_profile,
            mountpoint=mountpoint,
            startup_timeout=startup_timeout,
            binary_info=binary_info,
            server_module=server_module,
        )


def _unmount_locked(runtime: Path, scope: str) -> dict[str, Any]:
    state_path = _state_file(runtime, scope)
    state = _read_state(state_path)
    if state is None:
        return {
            "schema_version": MCPFS_SCHEMA_VERSION,
            "action": "unmount",
            "scope": scope,
            "status": "already_unmounted",
        }
    rev_path = _revocation_file(runtime, scope)
    rev_path.parent.mkdir(mode=0o700, exist_ok=True)
    atomic_write(rev_path, json.dumps({"revoked": True, "scope": scope}) + "\n")
    os.chmod(rev_path, 0o600)
    _cleanup_stale_state(runtime, scope, state)
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "unmount",
        "scope": scope,
        "status": "unmounted",
    }


def unmount(
    scope: str = "default",
    *,
    all_mounts: bool = False,
    runtime_root: Path | None = None,
) -> dict[str, Any]:
    """Revoke and unmount one or all managed MCPFS FUSE mounts safely."""
    runtime = _runtime_dir(runtime_root, create=False)
    if not runtime.exists():
        return {
            "schema_version": MCPFS_SCHEMA_VERSION,
            "action": "unmount",
            "scope": scope if not all_mounts else None,
            "status": "already_unmounted",
            **({"all": True, "results": []} if all_mounts else {}),
        }

    with _lifecycle_lock(runtime):
        if all_mounts:
            state_dir = runtime / ".state"
            scopes = (
                [path.stem for path in sorted(state_dir.glob("*.json"))]
                if state_dir.is_dir()
                else []
            )
            results = [_unmount_locked(runtime, item) for item in scopes]
            return {
                "schema_version": MCPFS_SCHEMA_VERSION,
                "action": "unmount",
                "all": True,
                "results": results,
            }

        scope = validate_scope_name(scope)
        return _unmount_locked(runtime, scope)


def refresh(
    scope: str = "default",
    *,
    startup_timeout: float = DEFAULT_STARTUP_TIMEOUT_S,
    runtime_root: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Atomically unmount and remount an active scope to refresh catalog snapshots."""
    if math.isnan(startup_timeout) or math.isinf(startup_timeout) or startup_timeout <= 0:
        raise ValueError("startup_timeout must be a finite positive number")
    scope = validate_scope_name(scope)
    runtime = _runtime_dir(runtime_root, create=False)
    if not runtime.exists():
        raise RuntimeError(f"Scope '{scope}' has no active or recorded mount state to refresh")

    binary_info = _installed_binary_info(data_root)
    if not binary_info["verified"]:
        raise RuntimeError(
            "Verified pinned mcpfs-fusefs binary is not installed; run `power integrations mcpfs install` first"
        )

    with _lifecycle_lock(runtime):
        state = _read_state(_state_file(runtime, scope))
        if state is None:
            raise RuntimeError(f"Scope '{scope}' has no active or recorded mount state to refresh")
        vault_root = validate_vault_path(str(state["vault_root"]))
        profile = str(state["profile"])
        project_scope = state.get("project_scope")
        owned = bool(state.get("owned_mountpoint", True))
        mountpoint = None if owned else Path(str(state["mountpoint"]))
        server_module = str(state.get("server_module", "power_framework.mcpfs.server"))

        _unmount_locked(runtime, scope)
        remounted = _mount_locked(
            runtime,
            vault_root,
            scope=scope,
            project=str(project_scope) if project_scope else None,
            profile=profile,
            mountpoint=mountpoint,
            startup_timeout=startup_timeout,
            binary_info=binary_info,
            server_module=server_module,
        )
    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "refresh",
        **remounted,
    }


def uninstall(
    *,
    apply: bool = False,
    approved: bool = False,
    runtime_root: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Remove only MCPFS Bridge binaries and runtime state; never touch vaults."""
    data = _data_dir(data_root)
    if not apply:
        try:
            runtime = _runtime_dir(runtime_root, create=False)
            runtime_str: str | None = str(runtime)
        except (PermissionError, RuntimeError, OSError):
            runtime_str = None
        return {
            "schema_version": MCPFS_SCHEMA_VERSION,
            "action": "uninstall",
            "status": "dry_run",
            "remove_paths": [path for path in (str(data), runtime_str) if path],
            "preserves": ["vault_notes", "vault_indexes", "search_databases", "power_configs"],
        }

    if not approved:
        raise PermissionError("MCPFS uninstall requires explicit approved=True")

    runtime = _runtime_dir(runtime_root, create=False)
    if runtime.exists():
        with _lifecycle_lock(runtime):
            state_dir = runtime / ".state"
            scopes = (
                [path.stem for path in sorted(state_dir.glob("*.json"))]
                if state_dir.is_dir()
                else []
            )
            for item in scopes:
                _unmount_locked(runtime, item)
        shutil.rmtree(runtime, ignore_errors=False)

    if data.exists():
        if data.is_symlink():
            raise PermissionError("Refusing to remove symlinked MCPFS data directory")
        has_marker = (data / _MANIFEST_FILENAME).exists() or (data / "bin" / _BINARY_NAME).exists()
        if not has_marker:
            raise ValueError(f"Refusing to remove {data}: missing MCPFS manifest or binary marker")
        shutil.rmtree(data, ignore_errors=False)

    return {
        "schema_version": MCPFS_SCHEMA_VERSION,
        "action": "uninstall",
        "status": "uninstalled",
        "remove_paths": [str(data), str(runtime)],
        "preserves": ["vault_notes", "vault_indexes", "search_databases", "power_configs"],
    }
