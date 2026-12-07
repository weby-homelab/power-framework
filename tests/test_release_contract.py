"""Hermetic checks for the unified POWER release and runtime contract."""

from __future__ import annotations

import json
from pathlib import Path

from power_framework.core.integrations import build_integrations_doctor, build_native_install_plan

ROOT = Path(__file__).resolve().parents[1]


def test_release_manifest_has_one_native_profile_and_web_adapter() -> None:
    manifest = json.loads(
        (ROOT / "release" / "power-release-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["schema"] == "power.release.manifest.template.v1"
    assert manifest["authority"] == "candidate-only"
    assert manifest["generated_manifest"] == "dist/power-release-manifest.json"
    assert manifest["version"] == "3.8.1"
    assert manifest["artifacts"] == {}
    assert manifest["profiles"]["native"] == ["power", "power-mcp"]
    assert manifest["profiles"]["web"] == ["power-web"]
    assert manifest["profiles"]["profile_a"]["status"] == "mcp-required"
    assert manifest["profiles"]["profile_b"]["capabilities"] == [
        "web",
        "semantic",
        "rerank",
    ]
    assert manifest["mcp"] == {
        "entry_point": "power-mcp",
        "transport": "stdio",
        "vault_environment": "POWER_VAULT_DIR",
    }
    assert manifest["web"]["entry_point"] == "power-web"
    assert "power-gui" not in json.dumps(manifest, sort_keys=True)


def test_native_install_requires_exact_release_inputs(tmp_path: Path) -> None:
    plan = build_native_install_plan(home=tmp_path)
    assert plan["schema"] == "power.native-install.v2"
    assert plan["installer_version"] == 2
    assert len(plan["plan_hash"]) == 64
    assert plan["status"] == "blocked"
    assert "release manifest" in plan["reason"]


def test_integrations_doctor_does_not_require_retired_gui_launcher() -> None:
    report = build_integrations_doctor()
    assert set(report["native"]["launchers"]) == {"power", "power-mcp"}
    assert "power-gui" not in report["native"]["launchers"]


def test_build_manifest_records_x86_64_and_aarch64_rust_archives(tmp_path: Path) -> None:
    import hashlib
    import zipfile

    from scripts.build_release_manifest import build_manifest

    version = "3.8.1"
    wheel = tmp_path / f"power_framework-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            f"power_framework-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: power-framework\nVersion: {version}\nRequires-Python: >=3.13,<3.15\n",
        )
        archive.writestr("power_framework/mcp/__init__.py", "# mcp\n")
        skill_root = ROOT / "skills" / "power"
        for file_path in skill_root.rglob("*"):
            if file_path.is_file() and "__pycache__" not in file_path.parts:
                rel = file_path.relative_to(skill_root).as_posix()
                archive.write(file_path, f"power_framework/data/skills/power/{rel}")

    lock = tmp_path / "power-native-requirements.txt"
    lock.write_text(f"example==1.0.0 --hash=sha256:{'a' * 64}\n", encoding="utf-8")
    x86_tar = tmp_path / f"power-v{version}-linux-x86_64.tar.gz"
    arm_tar = tmp_path / f"power-v{version}-linux-aarch64.tar.gz"
    x86_tar.write_bytes(b"x86_64-archive")
    arm_tar.write_bytes(b"aarch64-archive")

    manifest = build_manifest(
        repo_root=ROOT,
        wheel=wheel,
        sdist=None,
        version=version,
        commit="a" * 40,
        web_image=None,
        web_image_digest=None,
        package_sbom=None,
        web_sbom=None,
        profile_evidence=None,
        native_dependency_lock=lock,
        attestations=[],
        rust_archive=x86_tar,
        rust_archive_aarch64=arm_tar,
    )
    assert manifest["artifacts"]["rust_control_plane_archive"] == {
        "filename": x86_tar.name,
        "sha256": hashlib.sha256(b"x86_64-archive").hexdigest(),
    }
    assert manifest["artifacts"]["rust_control_plane_archive_aarch64"] == {
        "filename": arm_tar.name,
        "sha256": hashlib.sha256(b"aarch64-archive").hexdigest(),
    }
