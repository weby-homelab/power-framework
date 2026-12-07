"""Ensure the Web image build selects the release wheel version."""

from __future__ import annotations

from pathlib import Path

import yaml

from power_framework import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_web_compose_and_dockerfile_use_current_release() -> None:
    compose = yaml.safe_load((ROOT / "deploy/web/compose.yaml").read_text(encoding="utf-8"))
    service = compose["services"]["power-web"]
    assert service["build"]["args"]["POWER_VERSION"] == __version__
    assert service["image"].endswith(f":{__version__}")
    dockerfile = (ROOT / "deploy/web/Dockerfile").read_text(encoding="utf-8")
    assert f"ARG POWER_VERSION={__version__}" in dockerfile.splitlines()
