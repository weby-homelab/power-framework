"""Tests for the read-only dual-index freshness receipt."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import jsonschema
import pytest

from power_framework.core.index_freshness_receipt import (
    check_index_freshness,
    eligible_notes,
    native_digest,
    native_expected_notes,
    receipt_json,
)

NOTE = """---
type: Project
title: Index receipt fixture
description: Deterministic note for both FTS indexes
timestamp: 2026-12-10T00:00:00Z
---

Distinctive freshness marker.
"""


def _note(vault: Path, name: str = "note.md", text: str = NOTE) -> Path:
    folder = vault / "01_Projects"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _databases(vault: Path, tmp_path: Path) -> tuple[Path, Path]:
    native = tmp_path / "native.db"
    python = tmp_path / "python.db"
    with closing(sqlite3.connect(native)) as conn:
        conn.executescript("""
            CREATE TABLE indexed_files(rel_path TEXT PRIMARY KEY, file_hash TEXT);
            CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, rel_path, heading, text);
        """)
        conn.commit()
    with closing(sqlite3.connect(python)) as conn:
        conn.executescript("""
            CREATE TABLE source_metadata(rel_path TEXT PRIMARY KEY, content_sha256 TEXT);
            CREATE VIRTUAL TABLE fts_notes USING fts5(rel_path, content);
        """)
        conn.commit()
    return native, python


def _sync_databases(vault: Path, native: Path, python: Path) -> None:
    native_notes = native_expected_notes(vault)
    notes = eligible_notes(vault)
    with closing(sqlite3.connect(native)) as conn:
        conn.execute("DELETE FROM indexed_files")
        conn.execute("DELETE FROM chunks_fts")
        for rel, raw in native_notes.items():
            conn.execute(
                "INSERT INTO indexed_files VALUES (?, ?)", (rel, native_digest(raw, "b2b"))
            )
            conn.execute(
                "INSERT INTO chunks_fts(rel_path, heading, text) VALUES (?, ?, ?)",
                (rel, "heading", raw.decode()),
            )
        conn.commit()
    with closing(sqlite3.connect(python)) as conn:
        conn.execute("DELETE FROM source_metadata")
        conn.execute("DELETE FROM fts_notes")
        for rel, raw in notes.items():
            digest = hashlib.sha256(raw).hexdigest()
            conn.execute("INSERT INTO source_metadata VALUES (?, ?)", (rel, digest))
            conn.execute(
                "INSERT INTO fts_notes(rel_path, content) VALUES (?, ?)", (rel, raw.decode())
            )
        conn.commit()


def test_fresh_receipt_has_no_source_values(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _note(vault)
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)

    receipt = check_index_freshness(vault, native_db=native, python_db=python)
    payload = receipt_json(receipt)
    schema_path = (
        Path(__file__).resolve().parent.parent / "docs/schemas/index-freshness-receipt-v1.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(receipt, schema)

    assert receipt["status"] == "fresh"
    assert receipt["native"]["expected"] == receipt["python"]["expected"] == 1
    assert "Distinctive freshness marker" not in payload
    assert "01_Projects/note.md" not in payload
    assert "sha256" not in payload


def test_changed_content_is_stale_without_writing(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    path = _note(vault)
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)
    before = (native.stat().st_mtime_ns, python.stat().st_mtime_ns)

    path.write_text(NOTE.replace("freshness", "replacement"), encoding="utf-8")
    receipt = check_index_freshness(vault, native_db=native, python_db=python)

    assert receipt["status"] == "stale"
    assert "native_stale" in receipt["issues"]
    assert "python_stale" in receipt["issues"]
    assert (native.stat().st_mtime_ns, python.stat().st_mtime_ns) == before


def test_missing_fts_row_is_distinct_from_stale_hash(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _note(vault)
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)
    with closing(sqlite3.connect(native)) as conn:
        conn.execute("DELETE FROM chunks_fts")
        conn.commit()

    receipt = check_index_freshness(vault, native_db=native, python_db=python)

    assert receipt["status"] == "stale"
    assert "native_missing_fts_rows" in receipt["issues"]
    assert "native_stale" not in receipt["issues"]


def test_pending_journal_yields_unknown(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _note(vault)
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)
    (tmp_path / "native.db-wal").write_bytes(b"pending")

    receipt = check_index_freshness(vault, native_db=native, python_db=python)

    assert receipt == {
        "schema_version": "index-freshness-receipt-v1",
        "scope": "vault_markdown",
        "status": "unknown",
        "reason": "inspection_failed",
    }


@pytest.mark.parametrize("tags", ["", "tags: []\n", 'tags: ["  ", framework]\n'])
def test_optional_tags_remain_eligible(tmp_path: Path, tags: str) -> None:
    vault = tmp_path / "vault"
    _note(vault, text=NOTE.replace("timestamp: 2026", f"{tags}timestamp: 2026"))
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)

    assert check_index_freshness(vault, native_db=native, python_db=python)["status"] == "fresh"


def test_empty_note_is_native_scope_but_not_python_scope(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _note(vault)
    (vault / "01_Projects/empty.md").write_bytes(b"")
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)

    receipt = check_index_freshness(vault, native_db=native, python_db=python)

    assert receipt["native"]["expected"] == 2
    assert receipt["python"]["expected"] == 1
    assert receipt["status"] == "fresh"


def test_large_okf_note_is_python_scope_but_not_native_scope(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    _note(vault)
    _note(vault, name="large.md", text=NOTE + "x" * 1_048_600)
    native, python = _databases(vault, tmp_path)
    _sync_databases(vault, native, python)

    receipt = check_index_freshness(vault, native_db=native, python_db=python)

    assert receipt["native"]["expected"] == 1
    assert receipt["python"]["expected"] == 2
    assert receipt["status"] == "fresh"
