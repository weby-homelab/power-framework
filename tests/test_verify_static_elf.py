"""Unit tests for static musl ELF binary verification."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from scripts.verify_static_elf import main, verify_static_elf

if TYPE_CHECKING:
    from pathlib import Path


def _make_exec(tmp_path: Path, name: str = "powerd") -> Path:
    path = tmp_path / name
    path.write_bytes(b"\x7fELF")
    path.chmod(0o755)
    return path


def _fake_runner(
    *,
    header: str,
    segments: str,
    dynamic: str,
    file_out: str,
):
    def _run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["readelf", "-h"]:
            out = header
        elif cmd[:2] == ["readelf", "-l"]:
            out = segments
        elif cmd[:2] == ["readelf", "-d"]:
            out = dynamic
        elif cmd[0] == "file":
            out = file_out
        else:  # pragma: no cover - defensive test guard.
            raise AssertionError(f"Unexpected command: {cmd}")
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    return _run


def test_accepts_static_pie_x86_64(monkeypatch, tmp_path: Path) -> None:
    binary = _make_exec(tmp_path)
    monkeypatch.setattr(
        subprocess,
        "run",
        _fake_runner(
            header="  Class:                             ELF64\n  Machine:                           Advanced Micro Devices X86-64\n",
            segments="  LOAD           0x000000\n",
            dynamic="There is no dynamic section in this file.\n",
            file_out="ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), static-pie linked, stripped",
        ),
    )
    assert verify_static_elf(binary, "x86_64") == []
    assert main(["--arch", "x86_64", str(binary)]) == 0


def test_accepts_statically_linked_aarch64(monkeypatch, tmp_path: Path) -> None:
    binary = _make_exec(tmp_path, "power")
    monkeypatch.setattr(
        subprocess,
        "run",
        _fake_runner(
            header="  Class:                             ELF64\n  Machine:                           AArch64\n",
            segments="  LOAD           0x000000\n",
            dynamic="  0x0000000000000006 (SYMTAB)\n",
            file_out="ELF 64-bit LSB executable, ARM aarch64, version 1 (SYSV), statically linked, not stripped",
        ),
    )
    assert verify_static_elf(binary, "aarch64") == []


def test_rejects_dynamic_glibc_binary(monkeypatch, tmp_path: Path) -> None:
    binary = _make_exec(tmp_path)
    monkeypatch.setattr(
        subprocess,
        "run",
        _fake_runner(
            header="  Class:                             ELF64\n  Machine:                           Advanced Micro Devices X86-64\n",
            segments="  INTERP         0x000318\n      [Requesting program interpreter: /lib64/ld-linux-x86-64.so.2]\n",
            dynamic=" 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]\n",
            file_out="ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /lib64/ld-linux-x86-64.so.2",
        ),
    )
    errors = verify_static_elf(binary, "x86_64")
    assert any("PT_INTERP" in err for err in errors)
    assert any("DT_NEEDED" in err for err in errors)
    assert any("dynamic linkage" in err for err in errors)
    assert main(["--arch", "x86_64", str(binary)]) == 1


def test_rejects_architecture_mismatch(monkeypatch, tmp_path: Path) -> None:
    binary = _make_exec(tmp_path)
    monkeypatch.setattr(
        subprocess,
        "run",
        _fake_runner(
            header="  Class:                             ELF64\n  Machine:                           Advanced Micro Devices X86-64\n",
            segments="  LOAD           0x000000\n",
            dynamic="There is no dynamic section in this file.\n",
            file_out="ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), static-pie linked",
        ),
    )
    errors = verify_static_elf(binary, "aarch64")
    assert any("AArch64" in err for err in errors)
    assert any("architecture mismatch" in err for err in errors)
