"""Unit tests for POWER MCPFS configuration, policy, redaction, and lifecycle."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from power_framework.mcpfs import (
    UPSTREAM_CARGO_LOCK_SHA256,
    UPSTREAM_MCPFS_COMMIT,
)
from power_framework.mcpfs.cli import main as mcpfs_cli_main
from power_framework.mcpfs.lifecycle import (
    apply_install_plan,
    build_install_plan,
    doctor,
    mount,
    uninstall,
)
from power_framework.mcpfs.policy import (
    FORBIDDEN_TOOLS,
    OPERATOR_ADDITIONAL_TOOLS,
    READONLY_ALLOWED_TOOLS,
    MCPFSPolicyContext,
    PolicyError,
    policy_from_env,
    validate_profile_name,
    validate_scope_name,
)
from power_framework.mcpfs.redaction import (
    redact_secrets,
    sanitize_mapping,
    scrubbed_subprocess_env,
)
from power_framework.mcpfs.resources import list_scoped_resources, read_scoped_resource


def test_feature_disabled_by_default_and_cli_fails_closed(
    sample_vault: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("POWER_MCPFS_ENABLED", raising=False)
    monkeypatch.delenv("POWER_MCPFS_PROFILE", raising=False)
    monkeypatch.delenv("POWER_MCP_POLICY_PROFILE", raising=False)
    assert policy_from_env() is None

    with pytest.raises(PermissionError, match="disabled by default"):
        mount(
            sample_vault,
            runtime_root=tmp_path / "rt",
            data_root=tmp_path / "data",
        )


def test_profile_and_scope_validation() -> None:
    assert validate_profile_name("readonly") == "readonly"
    assert validate_profile_name("operator") == "operator"
    assert validate_profile_name("disabled") == "disabled"
    with pytest.raises(ValueError, match="Unsupported MCPFS profile"):
        validate_profile_name("admin")

    assert validate_scope_name("alpha-01.scope") == "alpha-01.scope"
    for bad in ("", "../etc", "UPPER", "a/b", "..", "."):
        with pytest.raises(ValueError, match="Invalid MCPFS scope"):
            validate_scope_name(bad)


def test_root_uid_is_rejected(
    sample_vault: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    ctx = MCPFSPolicyContext(vault_root=sample_vault, profile="readonly", enabled=True)
    with pytest.raises(PolicyError, match="refuses to run as root"):
        ctx.check_active()
    with pytest.raises(PermissionError, match="refuses to mount as root"):
        mount(sample_vault, enable=True)


def test_capability_allowlist_and_unknown_tools_denied(sample_vault: Path) -> None:
    ro = MCPFSPolicyContext(vault_root=sample_vault, profile="readonly", enabled=True)
    assert ro.allowed_tools() == READONLY_ALLOWED_TOOLS
    assert "ingest_note" not in ro.allowed_tools()
    for tool in FORBIDDEN_TOOLS:
        assert tool not in ro.allowed_tools()
        with pytest.raises(PolicyError, match="not permitted"):
            ro.authorize_tool_call(tool, {})

    with pytest.raises(PolicyError, match="not permitted"):
        ro.authorize_tool_call("unknown_evil_tool", {})

    # readOnlyHint=True on rot_audit never permits remote egress options.
    with pytest.raises(PolicyError, match="Remote ROT options"):
        ro.authorize_tool_call("rot_audit", {"extended": True, "allow_link_rot": True})
    with pytest.raises(PolicyError, match="Remote ROT options"):
        ro.authorize_tool_call("rot_audit", {"extended": True, "allow_remote_llm": True})

    op = MCPFSPolicyContext(vault_root=sample_vault, profile="operator", enabled=True)
    assert op.allowed_tools() == (READONLY_ALLOWED_TOOLS | OPERATOR_ADDITIONAL_TOOLS)
    with pytest.raises(PolicyError, match="fts_only=False"):
        op.authorize_tool_call("sync_vault", {"fts_only": False})

    disabled = MCPFSPolicyContext(vault_root=sample_vault, profile="disabled", enabled=True)
    assert disabled.allowed_tools() == frozenset()


def test_secret_redaction_and_env_scrubbing() -> None:
    raw = (
        'Authorization: Bearer "super_secret_token_123" '
        "OPENAI_API_KEY='sk-1234567890abcdef' "
        "ghp_abcdefghijklmnopqrstuvwxyz1234"
    )
    redacted = redact_secrets(raw)
    assert "super_secret_token_123" not in redacted
    assert "sk-1234567890abcdef" not in redacted
    assert "ghp_abcdefghijklmnopqrstuvwxyz1234" not in redacted
    assert "[REDACTED]" in redacted

    sanitized = sanitize_mapping(
        {
            "token": "abc123",
            "binary_sha256": "deadbeef" * 8,
            "nested": {"bearer_header": "Bearer secret_xyz_999"},
        }
    )
    assert sanitized["token"] == "[REDACTED]"  # noqa: S105
    assert sanitized["binary_sha256"] == "deadbeef" * 8
    assert "secret_xyz_999" not in sanitized["nested"]["bearer_header"]

    env = scrubbed_subprocess_env(
        {"PATH": "/usr/bin", "MCPFS_BEARER_TOKEN": "leak", "GH_TOKEN": "leak2"},
        extra={"POWER_MCPFS_ENABLED": "1"},
    )
    assert "MCPFS_BEARER_TOKEN" not in env
    assert "GH_TOKEN" not in env
    assert env["POWER_MCPFS_ENABLED"] == "1"


def test_scoped_resources_and_install_verification(
    sample_vault: Path,
    tmp_path: Path,
) -> None:
    ctx = MCPFSPolicyContext(vault_root=sample_vault, profile="readonly", enabled=True)
    descriptors = list_scoped_resources(ctx)
    uris = {item.uri for item in descriptors}
    assert "power://system/info.json" in uris
    assert "power://control/status.md" in uris
    assert "power://tasks/index.json" in uris

    info = read_scoped_resource(ctx, "power://system/info.json")
    info_data = json.loads(str(info.content))
    assert info_data["upstream_mcpfs_commit"] == UPSTREAM_MCPFS_COMMIT
    assert info_data["mcpfs_profile"] == "readonly"

    skill = read_scoped_resource(ctx, "skill://power/SKILL.md")
    assert "P.O.W.E.R." in str(skill.content)
    assert skill.sha256.startswith("sha256:")

    # Tampered Cargo.lock fails provenance verification before install.
    fake_src = tmp_path / "bad-src"
    fake_src.mkdir()
    (fake_src / "Cargo.lock").write_text("tampered", encoding="utf-8")
    (fake_src / "LICENSE").write_text("tampered", encoding="utf-8")
    (fake_src / "NOTICE").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match=r"Cargo\.lock SHA-256 mismatch"):
        build_install_plan(source_dir=fake_src, data_root=tmp_path / "data")


def test_doctor_and_uninstall_preserve_vault(
    sample_vault: Path,
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data"
    runtime_root = tmp_path / "runtime"
    (data_root / "bin").mkdir(parents=True)
    (data_root / "bin" / "mcpfs-fusefs").write_text("stub", encoding="utf-8")
    runtime_root.mkdir(mode=0o700)

    report = doctor(runtime_root=runtime_root, data_root=data_root)
    assert report["default_enabled"] is False
    assert report["binary"]["expected_cargo_lock_sha256"] == UPSTREAM_CARGO_LOCK_SHA256
    assert report["binary"]["verified"] is False

    dry = uninstall(apply=False, runtime_root=runtime_root, data_root=data_root)
    assert dry["status"] == "dry_run"
    assert data_root.exists()

    with pytest.raises(PermissionError, match="approved=True"):
        uninstall(apply=True, approved=False, runtime_root=runtime_root, data_root=data_root)

    done = uninstall(apply=True, approved=True, runtime_root=runtime_root, data_root=data_root)
    assert done["status"] == "uninstalled"
    assert not data_root.exists()
    assert not runtime_root.exists()
    assert sample_vault.is_dir()
    assert list(sample_vault.rglob("*.md"))


def test_cli_doctor_and_main_integration_wire(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "POWER_MCPFS_RUNTIME_DIR", str(Path("/run/user") / str(os.getuid()) / "power" / "mcpfs")
    )
    assert mcpfs_cli_main(["doctor"]) == 0

    power_bin = str(Path(sys.executable).with_name("power"))
    res = subprocess.run(  # noqa: S603
        [power_bin, "integrations", "mcpfs", "doctor"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    assert payload["schema_version"] == "power.mcpfs.v1"
    assert payload["default_enabled"] is False


def test_apply_install_plan_requires_approval(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="approved=True"):
        apply_install_plan({"status": "ready"}, approved=False)
