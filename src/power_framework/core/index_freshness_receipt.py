"""Read-only receipt comparing vault Markdown with both POWER 3.8 FTS indexes.

The receipt intentionally exposes counts and stable reason codes only: never
note paths, database paths, hashes, snippets, or raw exception text. It checks
content hashes and the presence of an FTS row for each eligible note; it does
not validate postings quality, dense vectors, or search relevance.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import argparse

from .constants import SKIP_FILES, is_catalog_filename
from .generation_index import ActiveGenerationError, resolve_active_generation
from .ignore import should_skip
from .parser import validate_metadata
from .sqlite_inspection import inspect_checkpointed_db
from .utils import iter_vault_markdown_files, read_file_bytes_no_follow

SCHEMA_VERSION = "index-freshness-receipt-v1"
_NATIVE_MAX_BYTES = 1_048_576
_PYTHON_MAX_BYTES = 10_000_000
_ALGORITHMS = frozenset({"b2b", "b3"})


def native_digest(contents: bytes, algorithm: str) -> str:
    """Digest sidecar bytes using the algorithm recorded in the index."""
    if algorithm == "b2b":
        return f"b2b:{hashlib.blake2b(contents, digest_size=32).hexdigest()}"
    if algorithm == "b3":
        try:
            module = importlib.import_module("blake3")
        except ImportError as exc:
            raise ValueError("unsupported native digest") from exc
        return f"b3:{module.blake3(contents).hexdigest()}"
    raise ValueError("unsupported native digest")


def native_cache_path(vault_root: Path) -> Path:
    """Derive the sidecar DB path without creating directories or databases."""
    cache = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    digest = hashlib.sha256(os.fsencode(vault_root.resolve())).hexdigest()[:16]
    return cache.resolve() / "power" / digest / "index.db"


def native_expected_notes(vault_root: Path) -> dict[str, bytes]:
    """Every Markdown file the native sidecar indexes, including empty notes."""
    root = vault_root.resolve()
    skipped = {".git", ".power", ".venv", "venv", "target", "node_modules", "__pycache__"}
    result: dict[str, bytes] = {}
    for path in root.rglob("*.md"):
        if path.is_symlink() or skipped.intersection(path.relative_to(root).parts):
            continue
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                continue
            if resolved.stat().st_size > _NATIVE_MAX_BYTES:
                continue
            result[path.relative_to(root).as_posix()] = read_file_bytes_no_follow(
                path, max_bytes=_NATIVE_MAX_BYTES
            )
        except (OSError, ValueError):
            continue
    return result


def eligible_notes(vault_root: Path) -> dict[str, bytes]:
    """In-scope OKF notes used by the Python search generation (up to 10 MiB)."""
    notes: dict[str, bytes] = {}
    for path in iter_vault_markdown_files(vault_root):
        rel = path.relative_to(vault_root).as_posix()
        if (
            path.name in SKIP_FILES
            or is_catalog_filename(path.name)
            or should_skip(vault_root, rel)
        ):
            continue
        try:
            raw = read_file_bytes_no_follow(path, max_bytes=_PYTHON_MAX_BYTES)
            if not raw.strip():
                continue
            if validate_metadata(raw.decode("utf-8", errors="ignore")) is None:
                continue
        except (OSError, ValueError):
            continue
        notes[rel] = raw
    return notes


def _algorithm(rows: dict[str, str]) -> str | None:
    prefixes = {value.split(":", 1)[0] for value in rows.values() if ":" in value}
    if len(prefixes) != 1:
        return None
    algorithm = prefixes.pop()
    return algorithm if algorithm in _ALGORITHMS else None


def _counts(indexed: dict[str, str], rows: set[str], expected: dict[str, str]) -> dict[str, int]:
    markdown_extra = {
        rel for rel in (indexed.keys() | rows) - expected.keys() if rel.endswith(".md")
    }
    return {
        "expected": len(expected),
        "missing": len(expected.keys() - indexed.keys()),
        "stale": sum(indexed[rel] != expected[rel] for rel in expected.keys() & indexed.keys()),
        "missing_fts_rows": len((expected.keys() & indexed.keys()) - rows),
        "extra_markdown": len(markdown_extra),
    }


def _receipt(**values: Any) -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "scope": "vault_markdown", **values}


def check_index_freshness(
    vault_root: Path,
    *,
    native_db: Path | None = None,
    python_db: Path | None = None,
) -> dict[str, Any]:
    """Compare eligible Markdown with both indexes without any writes."""
    try:
        root = vault_root.resolve(strict=True)
        python_notes = eligible_notes(root)
        native_notes = native_expected_notes(root)
        native_path = (native_db or native_cache_path(root)).resolve(strict=True)
        if python_db is None:
            active = resolve_active_generation(root, inspection_only=True)
            if active is None:
                raise ValueError("no active Python generation")
            python_path = active.path
            generation = active.generation_id
        else:
            python_path = python_db.resolve(strict=True)
            generation = "injected"
        with (
            inspect_checkpointed_db(native_path) as native_conn,
            inspect_checkpointed_db(python_path) as python_conn,
        ):
            native_rows = {
                str(rel): str(digest)
                for rel, digest in native_conn.execute(
                    "SELECT rel_path, file_hash FROM indexed_files WHERE rel_path LIKE '%.md'"
                )
            }
            if native_rows:
                algorithm = _algorithm(native_rows)
                if algorithm is None:
                    raise ValueError("unsupported native digest")
            else:
                algorithm = "b2b"
            native_expected = {
                rel: native_digest(raw, algorithm) for rel, raw in native_notes.items()
            }
            native_fts = {
                str(row[0])
                for row in native_conn.execute("SELECT DISTINCT rel_path FROM chunks_fts")
            }
            python_rows = {
                str(rel): str(digest)
                for rel, digest in python_conn.execute(
                    "SELECT rel_path, content_sha256 FROM source_metadata"
                )
            }
            python_expected = {
                rel: hashlib.sha256(raw).hexdigest() for rel, raw in python_notes.items()
            }
            python_fts = {
                str(row[0])
                for row in python_conn.execute("SELECT DISTINCT rel_path FROM fts_notes")
            }
        native_counts = _counts(native_rows, native_fts, native_expected)
        python_counts = _counts(python_rows, python_fts, python_expected)
        if python_db is None:
            again = resolve_active_generation(root, inspection_only=True)
            if again is None or again.generation_id != generation:
                raise ValueError("active generation changed during inspection")
    except (
        ActiveGenerationError,
        FileNotFoundError,
        OSError,
        sqlite3.Error,
        ValueError,
    ):
        return _receipt(status="unknown", reason="inspection_failed")
    issues: list[str] = []
    for name, counts in (("native", native_counts), ("python", python_counts)):
        issues.extend(
            f"{name}_{key}"
            for key in ("missing", "stale", "missing_fts_rows", "extra_markdown")
            if counts[key]
        )
    return _receipt(
        status="stale" if issues else "fresh",
        issues=sorted(issues),
        native=native_counts,
        python=python_counts,
    )


def receipt_json(receipt: dict[str, Any]) -> str:
    """Serialize a compact, content-free receipt."""
    return json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def register_cli_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--verify-index-freshness",
        action="store_true",
        default=False,
        help="Emit a content-free receipt comparing vault Markdown with both FTS indexes",
    )


def run_cli(path: str | None) -> int:
    if not path:
        raise SystemExit("doctor --verify-index-freshness requires a vault path")
    receipt = check_index_freshness(Path(path))
    sys.stdout.write(receipt_json(receipt) + "\n")
    return {"fresh": 0, "stale": 1, "unknown": 2}[receipt["status"]]
