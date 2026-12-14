"""P0 regression tests for isolated, atomically published vault indexes."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from typing import TYPE_CHECKING

import pytest

from power_framework.core import generation_index, index_sync
from power_framework.core.constants import DENSE_INDEX_SCHEMA_VERSION
from power_framework.core.db import _init_db
from power_framework.core.generation_index import (
    ActiveGeneration,
    ActiveGenerationError,
    IndexGenerationError,
    _state_db_path,
    invalidate_active_generation_cache,
    resolve_active_generation,
    resolve_active_generation_path,
    sync_vault_atomically,
)
from power_framework.core.index_sync import _stable_chunk_id
from power_framework.core.searcher import _sync_vault_to_db, search_vault
from power_framework.core.vault_storage import ensure_vault_identity, vault_db_path

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def _vault(root: Path, title: str, token: str) -> Path:
    vault = root / title
    note = vault / "01_Projects" / "Test.md"
    note.parent.mkdir(parents=True)
    note.write_text(
        "---\n"
        "type: Project\n"
        f"title: {title}\n"
        "description: generation test note\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\n"
        f"{token}\n",
        encoding="utf-8",
    )
    return vault


def _active_db(vault: Path) -> Path:
    active = resolve_active_generation_path(vault)
    assert active is not None
    return active


def test_embedding_model_switch_rebuilds_unchanged_vectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "model-change", "stable-token")
    requested_model = "fixture-a"
    calls: list[tuple[str, ...]] = []

    class FixtureEmbedder:
        def __init__(self) -> None:
            self.model_name = requested_model

        def embed_batch(self, texts: Sequence[str], batch_size: int = 8) -> list[list[float]]:
            calls.append(tuple(texts))
            vector = [1.0, 0.0, 0.0] if self.model_name == "fixture-a" else [0.0, 1.0, 0.0]
            return [vector for _ in texts]

    def read_active() -> tuple[str, bytes]:
        path = _active_db(vault)
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as conn:
            model = conn.execute(
                "SELECT manifest_value FROM dense_index_manifest "
                "WHERE manifest_key = 'embedding_model'"
            ).fetchone()[0]
            vector = conn.execute("SELECT embedding FROM chunk_embeddings").fetchone()[0]
        assert isinstance(model, str)
        assert isinstance(vector, bytes)
        return model, vector

    monkeypatch.setattr(index_sync, "_get_embedding_manager", FixtureEmbedder)
    monkeypatch.setattr(
        index_sync, "_configured_embedding_identity", lambda: ("FixtureEmbedder", requested_model)
    )
    sync_vault_atomically(vault, sync_embeddings=True)
    first_model, first_vector = read_active()
    assert first_model == "fixture-a"

    calls.clear()
    sync_vault_atomically(vault, sync_embeddings=True)
    assert not calls
    assert read_active() == (first_model, first_vector)

    requested_model = "fixture-b"
    sync_vault_atomically(vault, sync_embeddings=True)
    next_model, next_vector = read_active()
    assert next_model == "fixture-b"
    assert len(next_vector) == len(first_vector)
    assert next_vector != first_vector
    assert calls


def test_same_mtime_edit_only_reembeds_changed_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "same-mtime", "alpha-original-token")
    changed = vault / "01_Projects" / "Test.md"
    (changed.parent / "Unchanged.md").write_text(
        changed.read_text(encoding="utf-8").replace("alpha-original-token", "untouched-token"),
        encoding="utf-8",
    )
    embedded: list[str] = []

    class FixtureEmbedder:
        model_name = "same-mtime-test"

        def embed_batch(self, texts: Sequence[str], batch_size: int = 8) -> list[list[float]]:
            embedded.extend(texts)
            return [[1.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(index_sync, "_get_embedding_manager", FixtureEmbedder)
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (FixtureEmbedder.__name__, FixtureEmbedder.model_name),
    )
    sync_vault_atomically(vault, sync_embeddings=True)
    embedded.clear()
    stat = changed.stat()
    changed.write_text(
        changed.read_text(encoding="utf-8").replace("alpha-original-token", "bravo-modified-token"),
        encoding="utf-8",
    )
    os.utime(changed, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert changed.stat().st_mtime_ns == stat.st_mtime_ns
    assert changed.stat().st_size == stat.st_size

    sync_vault_atomically(vault, sync_embeddings=True)
    assert search_vault(vault, "bravo-modified-token", mode="fts")
    assert not search_vault(vault, "alpha-original-token", mode="fts")
    assert len(embedded) == 2  # One document and one chunk.
    assert all("bravo-modified-token" in text for text in embedded)


def test_dense_sync_reuses_only_unchanged_chunk_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "chunk-reuse", "preamble")
    note = vault / "01_Projects" / "Test.md"
    frontmatter = note.read_text(encoding="utf-8").split("preamble", 1)[0]
    stable = "## Stable\n" + "stableword " * 220 + "\n\n"
    original = "## Edited\n" + "originalword " * 10 + "\n\n"
    revised = original.replace("originalword", "revisionword")
    removed = "## Removed\n" + "removedword " * 10 + "\n"
    note.write_text(frontmatter + stable + original + removed, encoding="utf-8")
    embedded: list[str] = []

    class FixtureEmbedder:
        model_name = "exact-input-test"

        def embed_batch(self, texts: Sequence[str], batch_size: int = 8) -> list[list[float]]:
            embedded.extend(texts)
            return [[float(len(text)), 0.0, 1.0] for text in texts]

    def read_chunks() -> dict[str, tuple[str, bytes]]:
        path = _active_db(vault)
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as conn:
            return {
                content: (chunk_id, vector)
                for chunk_id, content, vector in conn.execute(
                    "SELECT chunk_id, content, embedding FROM chunk_embeddings"
                )
            }

    monkeypatch.setattr(index_sync, "_get_embedding_manager", FixtureEmbedder)
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (FixtureEmbedder.__name__, FixtureEmbedder.model_name),
    )
    sync_vault_atomically(vault, sync_embeddings=True)
    before = read_chunks()
    assert len(before) == 3
    stable_input = next(text for text in before if "stableword" in text)
    embedded.clear()
    note.write_text(frontmatter + stable + revised, encoding="utf-8")

    sync_vault_atomically(vault, sync_embeddings=True)

    after = read_chunks()
    assert len(after) == 2
    assert all("removedword" not in text and "originalword" not in text for text in after)
    assert after[stable_input][1] == before[stable_input][1]
    assert after[stable_input][0] != before[stable_input][0]
    assert len(embedded) == 2  # Full document and edited chunk only.
    assert all("revisionword" in text for text in embedded)


@pytest.mark.parametrize(
    ("model", "dimension", "error", "force_rebuild"),
    [
        ("different", 3, "embedding manager identity changed", False),
        ("different", 3, "embedding manager identity changed", True),
        ("configured", 2, "dense chunk vectors have inconsistent dimensions", False),
    ],
)
def test_dense_sync_rejects_incompatible_manager_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    dimension: int,
    error: str,
    force_rebuild: bool,
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "incompatible-output", "stable-token")

    class FixtureEmbedder:
        def __init__(self, model_name: str, width: int) -> None:
            self.model_name = model_name
            self.width = width

        def embed_batch(self, texts: Sequence[str], batch_size: int = 8) -> list[list[float]]:
            return [[1.0] * self.width for _ in texts]

    monkeypatch.setattr(
        index_sync, "_get_embedding_manager", lambda: FixtureEmbedder("configured", 3)
    )
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (FixtureEmbedder.__name__, "configured"),
    )
    sync_vault_atomically(vault, sync_embeddings=True)
    before = _active_db(vault)

    note = vault / "01_Projects" / "Test.md"
    (note.parent / "Added.md").write_text(
        note.read_text(encoding="utf-8").replace("stable-token", "added-token"),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        index_sync, "_get_embedding_manager", lambda: FixtureEmbedder(model, dimension)
    )
    with pytest.raises(IndexGenerationError, match=error):
        sync_vault_atomically(vault, sync_embeddings=True, force_rebuild=force_rebuild)
    assert _active_db(vault) == before


def test_snapshot_hash_matches_projection_for_prefix_colliding_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A directory and file sharing a prefix must publish one source revision."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = tmp_path / "prefix-collision"
    note_paths = (
        vault / "01_Projects" / "Abazivka" / "nested.md",
        vault / "01_Projects" / "Abazivka-logistics-hub.md",
    )
    for path in note_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\n"
            "type: Project\n"
            f"title: {path.stem}\n"
            "description: prefix collision regression\n"
            "timestamp: 2026-08-28T00:00:00Z\n"
            "---\n\nshared-prefix\n",
            encoding="utf-8",
        )

    report = sync_vault_atomically(vault, sync_embeddings=False)

    with closing(sqlite3.connect(_active_db(vault))) as conn:
        projected_revision = conn.execute(
            "SELECT meta_value FROM source_projection_meta WHERE meta_key = 'source_revision'"
        ).fetchone()[0]
        projected_paths = {row[0] for row in conn.execute("SELECT rel_path FROM source_metadata")}
    assert report.source_snapshot_hash == projected_revision
    assert projected_paths == {
        "01_Projects/Abazivka/nested.md",
        "01_Projects/Abazivka-logistics-hub.md",
    }


def test_vault_identity_and_database_namespace_are_stable_and_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    first = _vault(tmp_path, "first", "alpha-only")
    second = _vault(tmp_path, "second", "bravo-only")

    first_identity = ensure_vault_identity(first)
    assert first_identity == ensure_vault_identity(first)
    assert vault_db_path(first) != vault_db_path(second)
    sync_vault_atomically(first, sync_embeddings=False)
    sync_vault_atomically(second, sync_embeddings=False)
    assert search_vault(first, "alpha-only", mode="fts")
    assert not search_vault(second, "alpha-only", mode="fts")

    identity_json = json.loads((first / ".power" / "vault.json").read_text(encoding="utf-8"))
    assert identity_json["vault_id"] == first_identity.vault_id
    assert str(first.resolve()) not in json.dumps(identity_json)


def test_read_only_generation_probe_does_not_create_vault_state_or_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing generation must remain a pure observation."""
    from power_framework.core import vault_storage

    cache_root = tmp_path / "cache"
    monkeypatch.setattr(vault_storage, "get_cache_dir", lambda *, create=True: cache_root)
    vault = tmp_path / "ephemeral"
    vault.mkdir()

    assert resolve_active_generation_path(vault) is None
    assert not (vault / ".power").exists()
    assert not cache_root.exists()


def test_resolve_active_generation_returns_verified_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "identity", "identity-token")
    report = sync_vault_atomically(vault, sync_embeddings=False)

    active = resolve_active_generation(vault)

    assert isinstance(active, ActiveGeneration)
    assert active.path == _active_db(vault)
    assert active.generation_id == report.generation_id
    assert active.source_snapshot_hash == report.source_snapshot_hash
    assert active.db_sha256
    assert active.db_size == active.path.stat().st_size


def test_failed_generation_keeps_the_previous_active_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "atomic", "stable-token")
    report = sync_vault_atomically(vault, sync_embeddings=False)
    active_db = _active_db(vault)
    before = active_db.read_bytes()

    def fail_staged_sync(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated disk-full")

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", fail_staged_sync)
    with pytest.raises(IndexGenerationError, match="simulated disk-full"):
        sync_vault_atomically(vault, sync_embeddings=False)

    assert active_db.read_bytes() == before
    assert search_vault(vault, "stable-token", mode="fts")
    with closing(sqlite3.connect(_state_db_path(vault))) as conn:
        state, expected, actual = conn.execute(
            "SELECT state, expected_files, actual_files FROM index_generations "
            "WHERE generation_id = ?",
            (report.generation_id,),
        ).fetchone()
        failed = conn.execute(
            "SELECT COUNT(*) FROM index_generations WHERE state = 'failed'"
        ).fetchone()[0]
    assert (state, expected, actual) == ("ready", 1, 1)
    assert failed == 1


def test_source_change_during_sync_keeps_previous_active_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A generation must not publish rows for a stale source snapshot."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "changing", "stable-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    active_db = _active_db(vault)
    before = active_db.read_bytes()

    original_sync = generation_index._sync_vault_to_db

    def sync_then_change_source(*args: object, **kwargs: object) -> None:
        original_sync(*args, **kwargs)
        note = vault / "01_Projects" / "Test.md"
        note.write_text(
            note.read_text(encoding="utf-8").replace("stable-token", "changed-token"),
            encoding="utf-8",
        )

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", sync_then_change_source)
    with pytest.raises(IndexGenerationError, match=r"snapshot changed during sync.*Test.md"):
        sync_vault_atomically(vault, sync_embeddings=False)

    assert active_db.read_bytes() == before
    assert search_vault(vault, "stable-token", mode="fts")


def test_active_pointer_retains_current_and_previous_generations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "retention", "first-token")
    first = sync_vault_atomically(vault, sync_embeddings=False)
    first_path = _active_db(vault)

    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"), encoding="utf-8"
    )
    second = sync_vault_atomically(vault, sync_embeddings=False)
    second_path = _active_db(vault)

    assert second.generation_id != first.generation_id
    assert second_path != first_path
    assert first_path.is_file()
    assert search_vault(vault, "second-token", mode="fts")
    with closing(sqlite3.connect(_state_db_path(vault))) as conn:
        active_id = conn.execute(
            "SELECT generation_id FROM active_generation WHERE id = 1"
        ).fetchone()[0]
        ready_count = conn.execute(
            "SELECT COUNT(*) FROM index_generations WHERE state = 'ready'"
        ).fetchone()[0]
    assert active_id == second.generation_id
    assert ready_count == 2


def test_new_generation_starts_from_active_db_for_incremental_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Atomic publication must not discard the previous mtime cache."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "incremental", "first-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    added = vault / "01_Projects" / "Added.md"
    added.write_text(
        "---\n"
        "type: Project\n"
        "title: Added\n"
        "description: added note\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\nsecond-token\n",
        encoding="utf-8",
    )

    original_sync = generation_index._sync_vault_to_db
    observed: dict[str, int] = {}

    def capture_existing_rows(*args: object, **kwargs: object) -> None:
        conn = args[1]
        assert isinstance(conn, sqlite3.Connection)
        observed["before_sync"] = conn.execute("SELECT COUNT(*) FROM file_metadata").fetchone()[0]
        original_sync(*args, **kwargs)

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", capture_existing_rows)
    sync_vault_atomically(vault, sync_embeddings=False)

    assert observed["before_sync"] == 1
    assert search_vault(vault, "second-token", mode="fts")


def test_missing_active_generation_file_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "missing", "stable-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    _active_db(vault).unlink()

    with pytest.raises(ActiveGenerationError, match="active generation file is missing"):
        search_vault(vault, "stable-token", mode="fts")


def test_cached_generation_rechecks_file_identity_before_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cached identity must not hide an externally corrupted generation."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "corrupted-cache", "stable-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    active = resolve_active_generation(vault)
    assert active is not None

    active.path.write_bytes(active.path.read_bytes() + b"corruption")

    with pytest.raises(ActiveGenerationError, match="identity mismatch"):
        resolve_active_generation(vault)


def test_repeated_resolution_verifies_the_generation_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading the state store must not invalidate the generation cache."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "cache-hit", "first-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    invalidate_active_generation_cache(vault)

    verify = generation_index._verified_generation_path
    calls: list[str] = []

    def counting(*args: object, **kwargs: object) -> object:
        calls.append("verify")
        return verify(*args, **kwargs)

    monkeypatch.setattr(generation_index, "_verified_generation_path", counting)
    # A live reader keeps the WAL and SHM files around, as a long-running server does.
    with closing(sqlite3.connect(_state_db_path(vault), timeout=30)) as conn:
        conn.execute("SELECT 1 FROM active_generation").fetchall()
        for _ in range(5):
            assert resolve_active_generation(vault) is not None
            time.sleep(0.02)

    assert len(calls) == 1


def test_publication_invalidates_generation_identity_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A newly published generation is visible to the next read immediately."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "cache-invalidation", "first-token")
    first = sync_vault_atomically(vault, sync_embeddings=False)
    assert resolve_active_generation(vault) is not None

    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"),
        encoding="utf-8",
    )
    second = sync_vault_atomically(vault, sync_embeddings=False)

    assert second.generation_id != first.generation_id
    active = resolve_active_generation(vault)
    assert active is not None
    assert active.generation_id == second.generation_id

    invalidate_active_generation_cache(vault)
    rechecked = resolve_active_generation(vault)
    assert rechecked is not None
    assert rechecked.generation_id == second.generation_id


def test_external_active_pointer_change_invalidates_cached_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The state WAL is part of the cache key for another publisher's update."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "external-pointer", "first-token")
    first = sync_vault_atomically(vault, sync_embeddings=False)
    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"),
        encoding="utf-8",
    )
    second = sync_vault_atomically(vault, sync_embeddings=False)
    published = resolve_active_generation(vault)
    assert published is not None
    assert published.generation_id == second.generation_id

    with closing(sqlite3.connect(_state_db_path(vault), timeout=30)) as conn:
        conn.execute(
            "UPDATE active_generation SET generation_id = ? WHERE id = 1",
            (first.generation_id,),
        )
        conn.commit()

    active = resolve_active_generation(vault)
    assert active is not None
    assert active.generation_id == first.generation_id


def test_invalid_sources_are_explicitly_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "inventory", "valid-token")
    invalid = vault / "01_Projects" / "Invalid.md"
    invalid.write_text("# no frontmatter\n", encoding="utf-8")

    report = sync_vault_atomically(vault, sync_embeddings=False)

    assert (report.total_scanned, report.invalid_sources, report.expected_files) == (2, 1, 1)
    assert report.excluded_sources == {"01_Projects/Invalid.md": "invalid_metadata"}
    assert report.excluded_reason_counts == {"invalid_metadata": 1}
    with closing(sqlite3.connect(_state_db_path(vault))) as conn:
        invalid_count = conn.execute(
            "SELECT COUNT(*) FROM generation_invalid_sources WHERE generation_id = ?",
            (report.generation_id,),
        ).fetchone()[0]
        reason = conn.execute(
            "SELECT reason FROM generation_invalid_sources WHERE generation_id = ?",
            (report.generation_id,),
        ).fetchone()[0]
    assert (invalid_count, reason) == (1, "invalid_metadata")


def test_generated_catalog_pages_are_outside_generation_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "catalog-boundary", "valid-token")
    catalog = (
        "---\n"
        "type: System Guide\n"
        'title: "Generated catalog"\n'
        'description: "Navigation only"\n'
        "timestamp: 2026-07-27T00:00:00Z\n"
        "x-generated-by: power\n"
        "---\n\n# catalog\n"
    )
    catalog_dir = vault / "03_Resources"
    catalog_dir.mkdir(parents=True)
    for name in ("_index.md", "_index-2.md", "_index-17.md"):
        (catalog_dir / name).write_text(catalog, encoding="utf-8")

    report = sync_vault_atomically(vault, sync_embeddings=False)

    assert (report.total_scanned, report.expected_files, report.actual_files) == (1, 1, 1)
    assert report.excluded_sources == {}
    with closing(sqlite3.connect(_active_db(vault))) as conn:
        indexed = {row[0] for row in conn.execute("SELECT rel_path FROM file_metadata")}
    assert indexed == {"01_Projects/Test.md"}


def test_sync_can_fail_closed_before_publishing_excluded_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "strict-inventory", "valid-token")
    invalid = vault / "01_Projects" / "Invalid.md"
    invalid.write_text("# no frontmatter\n", encoding="utf-8")

    with pytest.raises(IndexGenerationError, match=r"sync failed closed.*Invalid\.md"):
        sync_vault_atomically(vault, sync_embeddings=False, allow_partial=False)

    assert resolve_active_generation_path(vault) is None
    report = sync_vault_atomically(vault, sync_embeddings=False, allow_partial=True)
    assert report.invalid_sources == 1


def test_excluded_source_change_during_sync_keeps_previous_active_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A note becoming valid during sync must invalidate the source snapshot."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "excluded-change", "stable-token")
    invalid = vault / "01_Projects" / "Invalid.md"
    invalid.write_text("# no frontmatter\n", encoding="utf-8")
    sync_vault_atomically(vault, sync_embeddings=False)
    active_db = _active_db(vault)
    before = active_db.read_bytes()

    original_sync = generation_index._sync_vault_to_db

    def sync_then_repair_excluded(*args: object, **kwargs: object) -> None:
        original_sync(*args, **kwargs)
        invalid.write_text(
            "---\n"
            "type: Project\n"
            "title: Repaired\n"
            "description: repaired note\n"
            "timestamp: 2026-07-27T00:00:00+00:00\n"
            "---\n\nrepaired-token\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", sync_then_repair_excluded)
    with pytest.raises(IndexGenerationError, match=r"snapshot changed during sync.*Invalid.md"):
        sync_vault_atomically(vault, sync_embeddings=False)

    assert active_db.read_bytes() == before
    assert search_vault(vault, "stable-token", mode="fts")
    assert not search_vault(vault, "repaired-token", mode="fts")


def test_legacy_search_database_is_imported_before_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "legacy", "legacy-token")
    legacy_path = vault_db_path(vault)
    with closing(sqlite3.connect(legacy_path)) as conn:
        _init_db(conn)
        _sync_vault_to_db(vault, conn, sync_embeddings=False)

    report = sync_vault_atomically(vault, sync_embeddings=False)

    assert _active_db(vault).is_file()
    assert not legacy_path.exists()
    archive = legacy_path.parent / "legacy" / f"search.db.{report.generation_id}.bak"
    assert archive.is_file()
    assert search_vault(vault, "legacy-token", mode="fts")


def test_legacy_migration_rebuilds_content_for_changed_source_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A legacy derived row must not be paired with a newer source projection."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "legacy-rewrite", "old-token")
    legacy_path = vault_db_path(vault)
    with closing(sqlite3.connect(legacy_path)) as conn:
        _init_db(conn)
        _sync_vault_to_db(vault, conn, sync_embeddings=False)

    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("old-token", "new-token"), encoding="utf-8"
    )

    report = sync_vault_atomically(vault, sync_embeddings=False)

    assert report.actual_files == 1
    assert search_vault(vault, "new-token", mode="fts")
    assert not search_vault(vault, "old-token", mode="fts")


def test_stale_legacy_database_falls_back_to_source_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A legacy snapshot missing current notes must not block recovery."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "stale-legacy", "legacy-token")
    legacy_path = vault_db_path(vault)
    with closing(sqlite3.connect(legacy_path)) as conn:
        _init_db(conn)
        _sync_vault_to_db(vault, conn, sync_embeddings=False)

    added = vault / "01_Projects" / "Added.md"
    added.write_text(
        "---\n"
        "type: Project\n"
        "title: Added\n"
        "description: added after the legacy snapshot\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\nadded-token\n",
        encoding="utf-8",
    )

    report = sync_vault_atomically(vault, sync_embeddings=False, allow_partial=False)

    assert report.actual_files == 2
    assert not legacy_path.exists()
    archive = legacy_path.parent / "legacy" / f"search.db.{report.generation_id}.bak"
    assert archive.is_file()
    assert search_vault(vault, "legacy-token", mode="fts")
    assert search_vault(vault, "added-token", mode="fts")


def test_cleanup_failure_after_pointer_commit_keeps_new_generation_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "cleanup", "first-token")
    sync_vault_atomically(vault, sync_embeddings=False)
    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"), encoding="utf-8"
    )

    from power_framework.core import generation_index

    def fail_cleanup(_: Path) -> None:
        raise OSError("simulated cleanup failure")

    monkeypatch.setattr(generation_index, "_cleanup_generations", fail_cleanup)
    report = sync_vault_atomically(vault, sync_embeddings=False)

    assert _active_db(vault).name == f"{report.generation_id}.db"
    assert search_vault(vault, "second-token", mode="fts")


def test_failure_after_generation_move_keeps_previous_pointer_and_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "move-failure", "first-token")
    first = sync_vault_atomically(vault, sync_embeddings=False)
    first_path = _active_db(vault)
    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"), encoding="utf-8"
    )

    from power_framework.core import generation_index

    original_identity = generation_index._file_identity

    def fail_new_generation_identity(path: Path) -> tuple[str, int]:
        if path.parent.name == "generations" and path != first_path:
            raise OSError("simulated generation move identity failure")
        return original_identity(path)

    with monkeypatch.context() as fault:
        fault.setattr(generation_index, "_file_identity", fail_new_generation_identity)
        with pytest.raises(
            IndexGenerationError, match="simulated generation move identity failure"
        ):
            sync_vault_atomically(vault, sync_embeddings=False)

    assert _active_db(vault).name == f"{first.generation_id}.db"
    assert search_vault(vault, "first-token", mode="fts")
    assert not search_vault(vault, "second-token", mode="fts")
    with closing(sqlite3.connect(_state_db_path(vault))) as conn:
        failed = conn.execute(
            "SELECT COUNT(*) FROM index_generations WHERE state = 'failed'"
        ).fetchone()[0]
        half_ready = conn.execute(
            "SELECT COUNT(*) FROM index_generations WHERE state = 'building'"
        ).fetchone()[0]
    assert (failed, half_ready) == (1, 0)


def test_state_transaction_setup_failure_keeps_previous_pointer_and_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "state-failure", "first-token")
    first = sync_vault_atomically(vault, sync_embeddings=False)
    note = vault / "01_Projects" / "Test.md"
    note.write_text(
        note.read_text(encoding="utf-8").replace("first-token", "second-token"), encoding="utf-8"
    )

    from power_framework.core import generation_index

    original_init = generation_index._init_state_db
    calls = 0

    def fail_publish_state_initialization(conn: sqlite3.Connection) -> None:
        nonlocal calls
        calls += 1
        original_init(conn)
        if calls == 2:
            raise sqlite3.OperationalError("simulated state transaction setup failure")

    with monkeypatch.context() as fault:
        fault.setattr(generation_index, "_init_state_db", fail_publish_state_initialization)
        with pytest.raises(IndexGenerationError, match="simulated state transaction setup failure"):
            sync_vault_atomically(vault, sync_embeddings=False)

    assert _active_db(vault).name == f"{first.generation_id}.db"
    assert search_vault(vault, "first-token", mode="fts")
    assert not search_vault(vault, "second-token", mode="fts")


def test_chunk_identity_is_content_addressed_and_path_independent() -> None:
    first = _stable_chunk_id("source-hash-a", "Overview", "# Overview\nStable content")
    same = _stable_chunk_id("source-hash-a", "Overview", "# Overview\nStable content")
    repeated = _stable_chunk_id(
        "source-hash-a", "Overview", "# Overview\nStable content", ordinal=1
    )
    changed_source = _stable_chunk_id("source-hash-b", "Overview", "# Overview\nStable content")
    changed_section = _stable_chunk_id("source-hash-a", "Details", "# Overview\nStable content")

    assert first == same
    assert first != repeated
    assert first != changed_source
    assert first != changed_section
    assert "::chunk_" not in first


def test_library_fts_only_requires_explicit_dense_loss_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shared library boundary must enforce the same fail-closed policy as CLI/MCP."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "library-guard", "stable-token")
    sync_vault_atomically(vault, sync_embeddings=False)

    from power_framework.core import generation_index

    monkeypatch.setattr(generation_index, "active_dense_chunk_count", lambda _: 7)
    with pytest.raises(IndexGenerationError, match=r"Refusing --fts-only.*7 chunks"):
        sync_vault_atomically(vault, sync_embeddings=False)

    report = sync_vault_atomically(vault, sync_embeddings=False, accept_dense_loss=True)
    assert report.actual_files == 1


def test_legacy_dense_state_is_also_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pre-generation dense DBs must not bypass the downgrade guard during migration."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    vault = _vault(tmp_path, "legacy-guard", "legacy-token")
    legacy = vault_db_path(vault)
    with closing(sqlite3.connect(legacy)) as conn:
        _init_db(conn)
        conn.execute(
            "INSERT INTO chunk_embeddings(chunk_id, rel_path, embedding, content, mtime) "
            "VALUES (?, ?, ?, ?, ?)",
            ("legacy", "01_Projects/Test.md", b"\\x00\\x00\\x80?", "legacy", 0.0),
        )
        conn.commit()

    from power_framework.core.generation_index import active_dense_chunk_count

    assert active_dense_chunk_count(vault) == 1
    with pytest.raises(IndexGenerationError, match=r"Refusing --fts-only.*1 chunks"):
        sync_vault_atomically(vault, sync_embeddings=False)


def test_empty_legacy_dense_migration_writes_zero_count_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty forced rebuild must not inherit a legacy dense identity."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = tmp_path / "empty-legacy-dense"
    vault.mkdir()
    legacy = vault_db_path(vault)
    with closing(sqlite3.connect(legacy)) as conn:
        _init_db(conn)
        conn.execute(
            "INSERT INTO chunk_embeddings(chunk_id, rel_path, embedding, content, mtime) "
            "VALUES (?, ?, ?, ?, ?)",
            ("legacy", "01_Projects/Removed.md", b"old", "old", 0.0),
        )
        conn.executemany(
            "INSERT INTO dense_index_manifest(manifest_key, manifest_value) VALUES (?, ?)",
            [
                ("schema_version", DENSE_INDEX_SCHEMA_VERSION),
                ("embedding_dimension", "3"),
                ("chunk_count", "1"),
                ("embedding_provider", "legacy-provider"),
                ("embedding_model", "legacy-model"),
            ],
        )
        conn.commit()

    class EmptyDenseManager:
        model_name = "empty-migration"

        def dimension(self) -> int:
            return 3

        def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
            del batch_size
            return [[0.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(index_sync, "_get_embedding_manager", lambda: EmptyDenseManager())
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (EmptyDenseManager.__name__, EmptyDenseManager.model_name),
    )

    report = sync_vault_atomically(vault, sync_embeddings=True, force_rebuild=True)

    assert report.actual_chunks == 0
    active = _active_db(vault)
    with closing(sqlite3.connect(active)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0] == 0
        manifest = dict(
            conn.execute("SELECT manifest_key, manifest_value FROM dense_index_manifest")
        )
        validated = generation_index._validate_staging(
            conn,
            set(),
            True,
            expected_source_revision=report.source_snapshot_hash,
        )

    assert manifest == {
        "schema_version": DENSE_INDEX_SCHEMA_VERSION,
        "embedding_dimension": "3",
        "chunk_count": "0",
        "embedding_provider": "EmptyDenseManager",
        "embedding_model": "empty-migration",
    }
    assert validated[1:] == (0, "EmptyDenseManager", "empty-migration")


def test_nonempty_legacy_dense_migration_rewrites_manifest_from_new_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-empty forced migration keeps the regular manifest contract."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "nonempty-legacy-dense", "current-token")
    legacy = vault_db_path(vault)
    with closing(sqlite3.connect(legacy)) as conn:
        _init_db(conn)
        conn.execute(
            "INSERT INTO chunk_embeddings(chunk_id, rel_path, embedding, content, mtime) "
            "VALUES (?, ?, ?, ?, ?)",
            ("legacy", "01_Projects/Test.md", b"old", "old", 0.0),
        )
        conn.executemany(
            "INSERT INTO dense_index_manifest(manifest_key, manifest_value) VALUES (?, ?)",
            [
                ("schema_version", DENSE_INDEX_SCHEMA_VERSION),
                ("embedding_dimension", "99"),
                ("chunk_count", "1"),
                ("embedding_provider", "legacy-provider"),
                ("embedding_model", "legacy-model"),
            ],
        )
        conn.commit()

    class DenseMigrationManager:
        dimension = 3
        model_name = "nonempty-migration"

        def embed_batch(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
            del batch_size
            return [[float(index), 1.0, 0.0] for index, _ in enumerate(texts)]

    monkeypatch.setattr(index_sync, "_get_embedding_manager", lambda: DenseMigrationManager())
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (DenseMigrationManager.__name__, DenseMigrationManager.model_name),
    )

    report = sync_vault_atomically(vault, sync_embeddings=True, force_rebuild=True)

    assert report.actual_chunks > 0
    with closing(sqlite3.connect(_active_db(vault))) as conn:
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunk_embeddings").fetchone()[0]
        manifest = dict(
            conn.execute("SELECT manifest_key, manifest_value FROM dense_index_manifest")
        )

    assert manifest["schema_version"] == DENSE_INDEX_SCHEMA_VERSION
    assert manifest["embedding_dimension"] == "3"
    assert manifest["chunk_count"] == str(chunk_count)
    assert manifest["embedding_provider"] == "DenseMigrationManager"
    assert manifest["embedding_model"] == "nonempty-migration"


def test_concurrent_edit_during_sync_reconciles_without_reembedding_unchanged_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A single concurrent edit during embedding must reconcile instead of discarding work."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "reconcile-concurrent", "alpha-token")
    (vault / "01_Projects" / "Beta.md").write_text(
        "---\n"
        "type: Project\n"
        "title: Beta\n"
        "description: beta note\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\n"
        "beta-original-token\n",
        encoding="utf-8",
    )

    embedded_texts: list[str] = []

    class SpyEmbedder:
        dimension = 3
        model_name = "spy-embedder"

        def embed_batch(self, texts: list[str], batch_size: int = 8) -> list[list[float]]:
            del batch_size
            embedded_texts.extend(texts)
            return [[1.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(index_sync, "_get_embedding_manager", lambda: SpyEmbedder())
    monkeypatch.setattr(
        index_sync,
        "_configured_embedding_identity",
        lambda: (SpyEmbedder.__name__, SpyEmbedder.model_name),
    )

    original_sync = generation_index._sync_vault_to_db
    sync_calls = 0

    def sync_with_concurrent_edit(*args: object, **kwargs: object) -> None:
        nonlocal sync_calls
        sync_calls += 1
        original_sync(*args, **kwargs)
        if sync_calls == 1:
            beta = vault / "01_Projects" / "Beta.md"
            beta.write_text(
                beta.read_text(encoding="utf-8").replace(
                    "beta-original-token", "beta-updated-token"
                ),
                encoding="utf-8",
            )

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", sync_with_concurrent_edit)

    report = sync_vault_atomically(
        vault, sync_embeddings=True, force_rebuild=True, max_reconcile_rounds=3
    )

    assert sync_calls == 2
    assert report.actual_files == 2
    active = resolve_active_generation(vault)
    assert active is not None
    assert active.source_snapshot_hash == report.source_snapshot_hash
    assert search_vault(vault, "beta-updated-token", mode="fts")
    assert not search_vault(vault, "beta-original-token", mode="fts")
    # Pass 1 embedded Test.md + Beta.md (doc + chunk = 4 texts); pass 2 embedded ONLY Beta.md (2 texts).
    assert len(embedded_texts) == 6
    assert all("beta-updated-token" in text for text in embedded_texts[4:])

    # Continuous concurrent edits past max_reconcile_rounds must still fail closed.
    def sync_always_mutating(*args: object, **kwargs: object) -> None:
        original_sync(*args, **kwargs)
        beta = vault / "01_Projects" / "Beta.md"
        beta.write_text(beta.read_text(encoding="utf-8") + "x", encoding="utf-8")

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", sync_always_mutating)
    with pytest.raises(IndexGenerationError, match=r"snapshot changed during sync.*Beta.md"):
        sync_vault_atomically(vault, sync_embeddings=True, max_reconcile_rounds=3)


def test_concurrent_invalidation_same_tick_mtime_and_invalid_max_rounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same-tick invalidation reconciles under allow_partial=True and fails closed otherwise."""
    monkeypatch.delenv("POWER_SEARCH_DB", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    vault = _vault(tmp_path, "reconcile-invalid-same-tick", "alpha-token")
    beta = vault / "01_Projects" / "Beta.md"
    beta.write_text(
        "---\n"
        "type: Project\n"
        "title: Beta\n"
        "description: beta note\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\n"
        "beta-live-token\n",
        encoding="utf-8",
    )

    with pytest.raises(IndexGenerationError, match=r"max_rounds must be >= 1"):
        sync_vault_atomically(vault, sync_embeddings=False, max_reconcile_rounds=0)

    original_sync = generation_index._sync_vault_to_db
    calls = 0

    def invalidate_with_preserved_mtime(*args: object, **kwargs: object) -> None:
        nonlocal calls
        calls += 1
        original_sync(*args, **kwargs)
        if calls == 1:
            st = beta.stat()
            beta.write_text("broken-frontmatter-no-okf\n", encoding="utf-8")
            os.utime(beta, ns=(st.st_atime_ns, st.st_mtime_ns))

    monkeypatch.setattr(generation_index, "_sync_vault_to_db", invalidate_with_preserved_mtime)
    report = sync_vault_atomically(
        vault, sync_embeddings=False, allow_partial=True, max_reconcile_rounds=3
    )
    assert calls == 2
    assert report.actual_files == 1
    assert report.invalid_sources == 1
    assert not search_vault(vault, "beta-live-token", mode="fts")

    # Under allow_partial=False, concurrent invalidation must fail closed immediately.
    beta.write_text(
        "---\n"
        "type: Project\n"
        "title: Beta\n"
        "description: beta restored\n"
        "timestamp: 2026-07-27T00:00:00+00:00\n"
        "---\n\n"
        "beta-restored-token\n",
        encoding="utf-8",
    )
    calls = 0
    with pytest.raises(IndexGenerationError, match=r"sync failed closed.*Beta\.md"):
        sync_vault_atomically(
            vault, sync_embeddings=False, allow_partial=False, max_reconcile_rounds=3
        )
    assert calls == 1
