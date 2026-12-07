#!/usr/bin/env python3
"""Verify that compiled Linux ELF binaries are static and match the target architecture."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

EXPECTED_MACHINE: dict[str, tuple[str, str]] = {
    "x86_64": ("Advanced Micro Devices X86-64", "x86-64"),
    "aarch64": ("AArch64", "ARM aarch64"),
}


def _run_tool(cmd: list[str]) -> str:
    """Run a local inspection utility (`readelf` / `file`) and return stdout."""
    proc = subprocess.run(  # noqa: S603 -- fixed diagnostic binary and local file path.
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        msg = f"{' '.join(cmd)} failed (rc={proc.returncode}): {proc.stderr.strip()}"
        raise RuntimeError(msg)
    return proc.stdout


def verify_static_elf(binary: Path, arch: str) -> list[str]:
    """Return all static-ELF / architecture contract violations for one binary."""
    if arch not in EXPECTED_MACHINE:
        return [f"Unsupported architecture {arch!r}; expected one of {sorted(EXPECTED_MACHINE)}"]
    if binary.is_symlink() or not binary.is_file():
        return [f"{binary}: must be an existing regular file (not a symlink)"]
    if not os.access(binary, os.X_OK):
        return [f"{binary}: file is not executable"]

    errors: list[str] = []
    readelf_machine, file_arch = EXPECTED_MACHINE[arch]

    header = _run_tool(["readelf", "-h", str(binary)])
    if not re.search(r"Class:\s+ELF64\b", header):
        errors.append(f"{binary}: expected ELF64 class")
    if not re.search(rf"Machine:\s+{re.escape(readelf_machine)}\b", header):
        errors.append(f"{binary}: ELF machine does not match {readelf_machine!r}")

    segments = _run_tool(["readelf", "-l", str(binary)])
    if re.search(r"^\s*INTERP\b", segments, re.MULTILINE):
        errors.append(f"{binary}: contains PT_INTERP dynamic linker segment (glibc/interpreter)")

    dynamic = _run_tool(["readelf", "-d", str(binary)])
    if "(NEEDED)" in dynamic:
        errors.append(f"{binary}: contains DT_NEEDED shared library dependencies")

    file_out = _run_tool(["file", "-b", str(binary)])
    lowered = file_out.lower()
    if "dynamically linked" in lowered or "interpreter" in lowered:
        errors.append(f"{binary}: `file` reports dynamic linkage ({file_out.strip()})")
    if "statically linked" not in lowered and "static-pie linked" not in lowered:
        errors.append(f"{binary}: `file` does not confirm static linkage ({file_out.strip()})")
    if file_arch.lower() not in lowered:
        errors.append(f"{binary}: `file` architecture mismatch ({file_out.strip()})")

    return errors


def main(argv: list[str] | None = None) -> int:
    """Validate one or more Linux ELF binaries as static for `--arch`."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", required=True, choices=sorted(EXPECTED_MACHINE))
    parser.add_argument("binaries", nargs="+", type=Path)
    args = parser.parse_args(argv)

    all_errors: list[str] = []
    for binary in args.binaries:
        try:
            all_errors.extend(verify_static_elf(binary, args.arch))
        except RuntimeError as exc:
            all_errors.append(str(exc))

    if all_errors:
        print("Static ELF verification failed:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    names = ", ".join(str(p) for p in args.binaries)
    print(f"Static ELF verification passed ({args.arch}): {names}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
