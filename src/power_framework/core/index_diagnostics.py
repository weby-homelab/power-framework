"""Read-only index discovery without scanning vector payloads or loading a model."""

from __future__ import annotations

import re
import sqlite3
from contextlib import suppress
from typing import TYPE_CHECKING, Literal

from .constants import DENSE_INDEX_SCHEMA_VERSION
from .sqlite_inspection import inspect_checkpointed_db

if TYPE_CHECKING:
    from pathlib import Path


def _is_valid_fts_table(conn: sqlite3.Connection) -> bool:
    fts_schema = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'fts_notes'"
    ).fetchone()
    if (
        fts_schema is None
        or not isinstance(fts_schema[0], str)
        or re.match(r"^\s*CREATE\s+VIRTUAL\s+TABLE\b", fts_schema[0], re.IGNORECASE) is None
    ):
        return False
    conn.execute(
        "SELECT 1 FROM fts_notes WHERE fts_notes MATCH ? LIMIT 1",
        ('"power_doctor_probe"',),
    ).fetchone()
    return True


def read_index_status(
    database: Path,
) -> tuple[
    int, int | None, bool, Literal["manifest_compatible", "missing", "incompatible", "unavailable"]
]:
    """Inspect the selected index; actual dense retrieval validates the vectors."""
    with inspect_checkpointed_db(database) as conn:
        notes = int(conn.execute("SELECT COUNT(*) FROM file_metadata").fetchone()[0])
        fts_ready = False
        with suppress(sqlite3.Error):
            fts_ready = _is_valid_fts_table(conn)
        dense_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'chunk_embeddings'"
        ).fetchone()
        if dense_table is None:
            if not fts_ready:
                raise sqlite3.DatabaseError("FTS index is not a virtual table")
            return notes, None, True, "unavailable"
        try:
            chunks = int(conn.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0])
        except sqlite3.Error:
            return notes, None, fts_ready, "unavailable"
        if chunks == 0:
            return notes, chunks, fts_ready, "missing"
        try:
            manifest = dict(
                conn.execute("SELECT manifest_key, manifest_value FROM dense_index_manifest")
            )
        except sqlite3.Error:
            return notes, chunks, fts_ready, "incompatible"

    from power_framework.experimental.embeddings import configured_embedding_identity

    provider, model = configured_embedding_identity()
    try:
        dimension = int(manifest.get("embedding_dimension", ""))
    except (TypeError, ValueError):
        dimension = 0
    compatible = (
        dimension > 0
        and manifest.get("schema_version") == DENSE_INDEX_SCHEMA_VERSION
        and manifest.get("chunk_count") == str(chunks)
        and manifest.get("embedding_provider") == provider
        and manifest.get("embedding_model") == model
    )
    return notes, chunks, fts_ready, "manifest_compatible" if compatible else "incompatible"
