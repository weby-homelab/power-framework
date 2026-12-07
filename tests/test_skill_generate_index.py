"""Safety checks for the bundled skill index generators."""

from __future__ import annotations

import runpy
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [
    ROOT / "skills/power/scripts/generate_index.py",
    ROOT / ".agents/skills/power/scripts/generate_index.py",
]


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("arg", [None, "", "missing", "../regular-file"])
def test_invalid_vault_never_writes_to_nearby_vault(
    tmp_path: Path, script: Path, arg: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "brain"
    vault.mkdir()
    (vault / "existing.md").write_text("existing", encoding="utf-8")
    (tmp_path / "regular-file").write_text("not a directory", encoding="utf-8")
    before = {
        path.relative_to(vault): path.read_bytes() for path in vault.rglob("*") if path.is_file()
    }
    isolated_script = tmp_path / "checkout" / script.relative_to(ROOT)
    isolated_script.parent.mkdir(parents=True)
    shutil.copyfile(script, isolated_script)
    args = [str(isolated_script)]
    if arg is not None:
        args.append(arg)
    monkeypatch.chdir(vault)
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(isolated_script), run_name="__main__")
    after = {
        path.relative_to(vault): path.read_bytes() for path in vault.rglob("*") if path.is_file()
    }
    assert result.value.code != 0
    assert after == before


@pytest.mark.parametrize("script", SCRIPTS)
def test_explicit_vault_is_indexed(
    tmp_path: Path, script: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    monkeypatch.setattr(sys, "argv", [str(script), str(vault)])
    runpy.run_path(str(script), run_name="__main__")
    assert (vault / "index.md").is_file()


@pytest.mark.parametrize("script", SCRIPTS)
def test_index_generation_uses_vault_mutation_lock(
    tmp_path: Path, script: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from power_framework.core import mutation

    vault = tmp_path / "vault"
    vault.mkdir()
    calls: list[Path] = []
    original = mutation.execute_vault_mutation

    def record_lock(path, operation):
        calls.append(path)
        return original(path, operation)

    monkeypatch.setattr(mutation, "execute_vault_mutation", record_lock)
    monkeypatch.setattr(sys, "argv", [str(script), str(vault)])
    runpy.run_path(str(script), run_name="__main__")
    assert calls == [vault]
    assert (vault / ".power" / "mutation.lock").is_file()
