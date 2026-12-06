"""Live Linux FUSE3 end-to-end integration tests with pinned openai/mcpfs."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from power_framework.core import ApplicationService, RequestContext
from power_framework.core.indexer import run_generate_hierarchical_index
from power_framework.mcpfs.lifecycle import (
    apply_install_plan,
    build_install_plan,
    doctor,
    list_mounts,
    mount,
    refresh,
    revoke,
    status,
    uninstall,
    unmount,
)
from power_framework.mcpfs.redaction import scrubbed_subprocess_env

UPSTREAM_DIR = Path("/home/weby/projects/openai-mcpfs-upstream")
UPSTREAM_BIN = UPSTREAM_DIR / "target" / "release" / "mcpfs-fusefs"


def _require_live_fuse() -> None:
    if not UPSTREAM_BIN.is_file():
        pytest.skip("BLOCKED: compiled upstream mcpfs-fusefs binary unavailable")
    if not Path("/dev/fuse").exists() or not os.access("/dev/fuse", os.R_OK | os.W_OK):
        pytest.skip("BLOCKED: /dev/fuse unavailable")
    if not shutil.which("fusermount3"):
        pytest.skip("BLOCKED: fusermount3 unavailable")


@pytest.fixture
def fuse_vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    for folder in ("01_Projects/alpha", "01_Projects/beta", "03_Resources"):
        (vault / folder).mkdir(parents=True)
    (vault / "01_Projects" / "alpha" / "architecture.md").write_text(
        "---\n"
        "type: Project\n"
        'title: "Alpha Architecture"\n'
        'description: "FUSE architecture note"\n'
        "timestamp: 2026-12-01T10:00:00+00:00\n"
        "---\n\n"
        "# Alpha Architecture\n\nMCPFS FUSE3 bridge integration verification note.\n",
        encoding="utf-8",
    )
    (vault / "01_Projects" / "beta" / "secret_beta.md").write_text(
        "---\n"
        "type: Project\n"
        'title: "Beta Confidential"\n'
        'description: "Sibling project note"\n'
        "timestamp: 2026-12-01T10:00:00+00:00\n"
        "---\n\n"
        "# Beta Confidential\n\nBETA_ONLY_STRING_777.\n",
        encoding="utf-8",
    )
    (vault / "03_Resources" / "guide.md").write_text(
        "---\n"
        "type: Resource\n"
        'title: "Ops Guide"\n'
        'description: "Operational resource"\n'
        "timestamp: 2026-12-01T10:00:00+00:00\n"
        "---\n\n"
        "# Ops Guide\n\nRead-only resource check.\n",
        encoding="utf-8",
    )
    run_generate_hierarchical_index(vault)
    ApplicationService(vault).sync_vault(
        fts_only=True,
        context=RequestContext(actor="test", authority="apply"),
    )
    return vault


def _parse_tool_json(stdout: str) -> dict[str, Any]:
    """Parse tool stdout, unwrapping MCP SDK ``{"result": "<json>"}`` envelopes."""
    outer = json.loads(stdout)
    if isinstance(outer, dict) and isinstance(outer.get("result"), str):
        inner = json.loads(outer["result"])
        assert isinstance(inner, dict)
        return inner
    assert isinstance(outer, dict)
    return outer


def _direct_ioctl_invoke(tool_path: Path, payload: bytes) -> tuple[int, str]:
    """Invoke a mounted mcpfs tool directly via Linux ioctl (bypassing tool.sh)."""
    import fcntl
    import struct

    frame = 4096
    # Matches openai/mcpfs ioctl/src/lib.rs: APPEND (_IOW('M', 0x70, 4096)),
    # RUN (_IO('M', 0x71)), NEXT (_IOR('M', 0x72, 4096)).
    ioctl_append = (1 << 30) | (frame << 16) | (ord("M") << 8) | 0x70
    ioctl_run = (ord("M") << 8) | 0x71
    ioctl_next = (2 << 30) | (frame << 16) | (ord("M") << 8) | 0x72

    fd = os.open(tool_path, os.O_RDONLY)
    try:
        offset = 0
        chunk_max = frame - 4
        while offset < len(payload):
            chunk = payload[offset : offset + chunk_max]
            buf = bytearray(frame)
            buf[:4] = struct.pack("<I", len(chunk))
            buf[4 : 4 + len(chunk)] = chunk
            fcntl.ioctl(fd, ioctl_append, buf, True)
            offset += len(chunk)
        status_code = fcntl.ioctl(fd, ioctl_run, 0)
        chunks: list[bytes] = []
        while True:
            out_buf = bytearray(frame)
            fcntl.ioctl(fd, ioctl_next, out_buf, True)
            n = struct.unpack("<I", out_buf[:4])[0]
            if n == 0:
                break
            chunks.append(bytes(out_buf[4 : 4 + n]))
        return status_code, b"".join(chunks).decode("utf-8", errors="replace")
    finally:
        os.close(fd)


def test_live_fuse_mount_discovery_tools_resources_skills_refresh_and_rollback(
    fuse_vault: Path,
    tmp_path: Path,
) -> None:
    _require_live_fuse()
    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    installed = apply_install_plan(plan, approved=True)
    assert installed["status"] == "applied"

    doc = doctor(runtime_root=runtime_root, data_root=data_root)
    assert doc["ready"] is True

    try:
        mounted = mount(
            fuse_vault,
            scope="live-ro",
            profile="readonly",
            enable=True,
            runtime_root=runtime_root,
            data_root=data_root,
        )
        assert mounted["status"] == "mounted"
        assert mounted["health"] == "healthy"
        mp = Path(mounted["mountpoint"])
        pid = int(mounted["pid"])

        # Top-level structure matches upstream mcpfs.
        top = sorted(p.name for p in mp.iterdir())
        assert top == ["resources", "search", "skills", "tools"]

        # Only readonly-authorized tools are mounted; mutating tools are absent.
        tools = sorted(p.name for p in (mp / "tools").iterdir())
        assert "get_server_info" in tools
        assert "search_vault_tool" in tools
        assert "ingest_note" not in tools
        assert "archive_notes" not in tools
        assert "apply_memory_change" not in tools

        # Search script discovers tools, resources, and skills.
        search_tools = subprocess.run(  # noqa: S603
            [str(mp / "search"), "--tools", "search"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "tools/search_vault_tool" in search_tools.stdout

        search_skills = subprocess.run(  # noqa: S603
            [str(mp / "search"), "--skills", "power"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "skills/power/SKILL.md" in search_skills.stdout

        # --help renders schema without invoking the backend.
        help_proc = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "search_vault_tool"), "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "--query" in help_proc.stdout

        # Execute real POWER tools over FUSE ioctl -> mcpfs -> stdio -> POWER.
        info_proc = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "get_server_info"), "{}"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        info_json = _parse_tool_json(info_proc.stdout)
        assert info_json["runtime"]["power_framework"] == "3.7.17"
        assert info_json["mcp"]["tool_count"] == 10

        search_proc = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "search_vault_tool"), "--query", "MCPFS FUSE3", "--max_results=5"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        search_json = _parse_tool_json(search_proc.stdout)
        assert search_json["result_count"] >= 1
        assert search_json["results"][0]["source"]["path"] == "01_Projects/alpha/architecture.md"

        # Security: shell injection via argument stays literal data, never executes `id`.
        inj_proc = subprocess.run(  # noqa: S603
            [
                str(mp / "tools" / "search_vault_tool"),
                "--query",
                "$(id); touch /tmp/should_not_exist",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        inj_json = _parse_tool_json(inj_proc.stdout)
        assert inj_json["query"] == "$(id); touch /tmp/should_not_exist"

        # Direct ioctl bypass attempt on rot_audit with allow_link_rot=True is denied.
        ioctl_status, ioctl_out = _direct_ioctl_invoke(
            mp / "tools" / "rot_audit",
            json.dumps({"extended": True, "allow_link_rot": True}).encode("utf-8"),
        )
        assert ioctl_status == 2  # RUN_FAILED
        assert "denied" in ioctl_out.lower() or "not permitted" in ioctl_out.lower()

        # Invalid JSON input via positional arg fails cleanly.
        bad_json = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "search_vault_tool"), "{invalid-json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad_json.returncode != 0

        # Read real scoped resources and skills directly via filesystem AND `/bin/cat`.
        cat_bin = shutil.which("cat") or "/bin/cat"
        cat_info = subprocess.run(  # noqa: S603
            [cat_bin, str(mp / "resources" / "power" / "system" / "info.json")],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        sys_info = json.loads(cat_info.stdout)
        assert sys_info["mcpfs_scope"] == "live-ro"
        cat_status = subprocess.run(  # noqa: S603
            [cat_bin, str(mp / "resources" / "power" / "control" / "status.md")],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        assert "POWER Status" in cat_status.stdout
        assert (
            "Alpha Architecture"
            in (
                mp / "resources" / "power" / "notes" / "01_Projects" / "alpha" / "architecture.md"
            ).read_text()
        )

        skill_md = (mp / "skills" / "power" / "SKILL.md").read_text()
        assert "P.O.W.E.R." in skill_md
        digest_xattr = os.getxattr(mp / "skills" / "power" / "SKILL.md", "user.mcp.digest")
        assert digest_xattr.startswith(b"sha256:")

        # Add a new note -> refresh remounts and surfaces it.
        (fuse_vault / "03_Resources" / "added_after_mount.md").write_text(
            "---\n"
            "type: Resource\n"
            'title: "Added Note"\n'
            'description: "Post-mount note"\n'
            "timestamp: 2026-12-01T10:05:00+00:00\n"
            "---\n\n"
            "Freshly added.\n",
            encoding="utf-8",
        )
        assert not (
            mp / "resources" / "power" / "notes" / "03_Resources" / "added_after_mount.md"
        ).exists()
        refreshed = refresh("live-ro", runtime_root=runtime_root, data_root=data_root)
        assert refreshed["health"] == "healthy"
        refreshed_pid = int(refreshed["pid"])
        assert (
            mp / "resources" / "power" / "notes" / "03_Resources" / "added_after_mount.md"
        ).is_file()

        # Revoke active mount -> subsequent tool invocations fail closed immediately.
        revoke("live-ro", runtime_root=runtime_root)
        revoked_tool = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "get_server_info"), "{}"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        assert revoked_tool.returncode != 0
        assert "revoked" in (revoked_tool.stderr + revoked_tool.stdout).lower()

        assert len(list_mounts(runtime_root=runtime_root)) == 1
        assert status("live-ro", runtime_root=runtime_root)["revoked"] is True

        # Clean unmount and uninstall preserve the vault and leave zero orphan processes.
        unmount("live-ro", runtime_root=runtime_root)
        time.sleep(0.2)
        assert not Path(f"/proc/{pid}").exists()
        assert not Path(f"/proc/{refreshed_pid}").exists()
        assert status("live-ro", runtime_root=runtime_root)["fuse_mounted"] is False

        uninstall(apply=True, approved=True, runtime_root=runtime_root, data_root=data_root)
        assert not runtime_root.exists()
        assert not data_root.exists()
        assert (fuse_vault / "01_Projects" / "alpha" / "architecture.md").is_file()
    finally:
        unmount("live-ro", runtime_root=runtime_root)


def test_live_fuse_project_isolation_and_multi_server_collision(
    fuse_vault: Path,
    tmp_path: Path,
) -> None:
    _require_live_fuse()
    data_root = tmp_path / "data"
    runtime_root = tmp_path / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    apply_install_plan(plan, approved=True)

    # 1. Project-scoped mount isolates alpha from beta.
    try:
        alpha_mount = mount(
            fuse_vault,
            scope="alpha-only",
            project="01_Projects/alpha",
            profile="readonly",
            enable=True,
            runtime_root=runtime_root,
            data_root=data_root,
        )
        mp = Path(alpha_mount["mountpoint"])
        notes_dir = mp / "resources" / "power" / "notes" / "01_Projects"
        assert (notes_dir / "alpha" / "architecture.md").is_file()
        assert not (notes_dir / "beta").exists()
        assert not (mp / "resources" / "power" / "control").exists()
        assert not (mp / "tools" / "lint_vault").exists()

        # Search for term present in beta returns 0 results from beta.
        res = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "search_vault_tool"), "--query", "BETA_ONLY_STRING_777"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        data = _parse_tool_json(res.stdout)
        assert data["result_count"] == 0
    finally:
        unmount("alpha-only", runtime_root=runtime_root)

    # 2. Multi-server collision test directly against mcpfs-fusefs binary.
    multi_mp = tmp_path / "multi"
    multi_mp.mkdir(mode=0o700)
    bin_path = data_root / "bin" / "mcpfs-fusefs"
    repo_src = str(Path(__file__).resolve().parents[2] / "src")
    env = scrubbed_subprocess_env(
        extra={
            "POWER_VAULT_DIR": str(fuse_vault),
            "POWER_MCPFS_ENABLED": "1",
            "POWER_MCPFS_PROFILE": "readonly",
            "POWER_MCPFS_SCOPE": "multi",
            "POWER_MODEL_OFFLINE": "1",
            "HF_HUB_OFFLINE": "1",
            "PYTHONPATH": repo_src,
        }
    )
    import sys

    with subprocess.Popen(  # noqa: S603
        [
            str(bin_path),
            "mount",
            str(multi_mp),
            "--server",
            "srv_a",
            "stdio://",
            "--command",
            sys.executable,
            "-m",
            "power_framework.mcpfs.server",
            "--server",
            "srv_b",
            "stdio://",
            "--command",
            sys.executable,
            "-m",
            "power_framework.mcpfs.server",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as proc:
        try:
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                if (multi_mp / "search").is_file():
                    break
                if proc.poll() is not None:
                    err = proc.stderr.read().decode() if proc.stderr else ""
                    raise AssertionError(f"multi-server mount exited: {err}")
                time.sleep(0.05)
            assert (multi_mp / "search").is_file()
            merged_tools = {p.name for p in (multi_mp / "tools").iterdir()}
            assert "srv_a:get_server_info" in merged_tools
            assert "srv_b:get_server_info" in merged_tools
        finally:
            fusermount3 = shutil.which("fusermount3") or "fusermount3"
            subprocess.run([fusermount3, "-uz", "--", str(multi_mp)], check=False)  # noqa: S603
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, 15)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, 9)
                proc.wait(timeout=5)
