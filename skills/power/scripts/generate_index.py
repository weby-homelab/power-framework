#!/usr/bin/env python3
"""
P.O.W.E.R. Hierarchical Index Generator Script.

Standalone CLI wrapper around power_core.indexer for generating the vault catalog.
Generates a navigation map (index.md) plus recursive, bounded catalog pages.

Usage:
    python generate_index.py <vault_path>
"""

from __future__ import annotations

import sys
from pathlib import Path

from power_framework.core import (
    generate_log_initial,
    run_generate_hierarchical_index,
    scan_folder_notes,
)
from power_framework.core.mutation import execute_vault_mutation


def resolve_vault_dir() -> Path:
    """Require exactly one explicit existing vault directory."""
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        raise SystemExit("Usage: generate_index.py <vault_path>")
    vault_dir = Path(sys.argv[1]).resolve()
    if not vault_dir.is_dir():
        raise SystemExit(
            f"Error: Vault directory does not exist or is not a directory: {vault_dir}"
        )
    return vault_dir


def main() -> None:
    """Generate hierarchical index (index.md + _index.md files) and optionally initialize log.md."""
    vault_dir = resolve_vault_dir()

    def generate() -> None:
        result = run_generate_hierarchical_index(vault_dir)
        sys.stdout.write(f"{result}\n")

        folder_notes = scan_folder_notes(vault_dir)
        total = sum(len(notes) for notes in folder_notes.values())
        generate_log_initial(vault_dir, total)

    execute_vault_mutation(vault_dir, generate)


if __name__ == "__main__":
    main()
