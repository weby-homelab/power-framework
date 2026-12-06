"""Focused unit tests for PSE Phase 2 ingestion boundary, privacy modes, and derived SQLite index."""

from __future__ import annotations

import os
import sqlite3
import stat
from typing import TYPE_CHECKING

import pytest

from power_framework.core.canonical_json import compute_event_hash, compute_payload_digest
from power_framework.core.project_ingestion import (
    _get_sqlite_path,
    append_project_event,
    contains_raw_dialogue,
    import_project_events,
    init_derived_database,
    prune_raw_evidence,
    rebuild_derived_index,
    redact_secrets,
    replay_project,
    store_raw_evidence,
    strip_raw_dialogue,
    verify_project_ledger,
)
from power_framework.core.project_models import (
    AppendCommand,
    IdempotencyConflictError,
    LedgerIntegrityError,
    PrivacyMode,
    ProjectEvent,
)
from power_framework.core.project_store import ProjectEventStore

if TYPE_CHECKING:
    from pathlib import Path


def _build_signed_event(
    *,
    project_id: str = "prj_ingest",
    event_id: str,
    sequence: int,
    prev_event_hash: str,
    event_type: str = "observation.recorded",
    payload: dict[str, object] | None = None,
    actor: str = "agent:importer",
    source: str = "cli",
) -> ProjectEvent:
    body = payload or {"content": f"event {sequence}"}
    raw: dict[str, object] = {
        "event_id": event_id,
        "schema_version": "power.project-event.v1",
        "project_id": project_id,
        "sequence": sequence,
        "timestamp": "2026-12-06T00:00:00Z",
        "actor": actor,
        "source": source,
        "session_id": None,
        "event_type": event_type,
        "payload": body,
        "payload_digest": compute_payload_digest(body),
        "prev_event_hash": prev_event_hash,
        "artifact_refs": [],
        "evidence_refs": [],
        "correlation_id": None,
        "causation_id": None,
        "idempotency_key": None,
    }
    raw["event_hash"] = compute_event_hash(raw)
    return ProjectEvent.model_validate(raw)


def test_strip_and_detect_raw_dialogue_recursively() -> None:
    nested = {
        "summary": "safe",
        "transcript": ["turn1", "turn2"],
        "nested": [{"prompt_text": "secret prompt", "ok": 1}, ("x", {"reasoning": "chain"})],
    }
    assert contains_raw_dialogue(nested) is True

    cleaned, extracted = strip_raw_dialogue(nested)
    assert contains_raw_dialogue(cleaned) is False
    assert cleaned == {"summary": "safe", "nested": [{"ok": 1}, ("x", {})]}
    assert extracted == {
        "transcript": ["turn1", "turn2"],
        "nested[0].prompt_text": "secret prompt",
        "nested[1][1].reasoning": "chain",
    }


def test_redact_secrets_covers_tokens_keys_and_sensitive_fields() -> None:
    raw = {
        "note": "Authorization: Bearer abcdef1234567890 token=ghp_1234567890abcdef1234567890",
        "aws": "AKIA1234567890ABCDEF",
        "api_key": "plain-secret-value",
        "numeric_token": 123456,
        "pem": "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----",
    }
    cleaned, record = redact_secrets(raw)

    assert "abcdef1234567890" not in str(cleaned)
    assert "ghp_1234567890abcdef1234567890" not in str(cleaned)
    assert "AKIA1234567890ABCDEF" not in str(cleaned)
    assert "plain-secret-value" not in str(cleaned)
    assert "MIIE" not in str(cleaned)
    redacted_marker = "[REDACTED]"
    assert cleaned["api_key"] == redacted_marker
    assert cleaned["numeric_token"] == redacted_marker
    assert record.replacements_count >= 5
    assert "private_key" in record.detected_secret_classes


def test_append_project_event_privacy_modes_and_governance_rejection(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()

    # Governance events are rejected before creating any raw evidence file
    with pytest.raises(PermissionError, match="governance-bearing"):
        append_project_event(
            vault,
            AppendCommand(
                project_id="prj_ingest",
                event_type="project.created",
                payload={"name": "blocked"},
                actor="agent:x",
                source="cli",
            ),
            privacy_mode=PrivacyMode.FULL_CONTENT,
            raw_content={"raw": "should not persist"},
        )
    raw_dir = vault / ".power" / "raw-evidence" / "prj_ingest"
    assert not raw_dir.exists() or list(raw_dir.iterdir()) == []

    # metadata-only strips keys and preserves only metadata for non-saga events
    meta_ev = append_project_event(
        vault,
        AppendCommand(
            project_id="prj_ingest",
            event_type="observation.recorded",
            payload={"content": "hello", "transcript": ["raw"], "api_key": "secret123456"},
            actor="agent:x",
            source="cli",
            timestamp="2026-12-06T00:00:00Z",
        ),
        privacy_mode=PrivacyMode.METADATA_ONLY,
    )
    assert meta_ev.payload["_privacy_mode"] == "metadata-only"
    assert meta_ev.payload["keys"] == ["api_key", "content"]

    # metadata-only preserves structural fields for saga events
    saga_ev = append_project_event(
        vault,
        AppendCommand(
            project_id="prj_ingest",
            event_type="task.association.requested",
            payload={"project_id": "prj_ingest", "task_id": "task_1"},
            actor="agent:x",
            source="cli",
            timestamp="2026-12-06T00:00:00Z",
        ),
        privacy_mode=PrivacyMode.METADATA_ONLY,
    )
    assert saga_ev.payload["task_id"] == "task_1"

    # full-content stores 0600 raw evidence and attaches sha256 ref
    full_ev = append_project_event(
        vault,
        AppendCommand(
            project_id="prj_ingest",
            event_type="observation.recorded",
            payload={"content": "details", "transcript": ["t1"]},
            actor="agent:x",
            source="cli",
            idempotency_key="full-1",
            timestamp="2026-12-06T00:00:00Z",
        ),
        privacy_mode=PrivacyMode.FULL_CONTENT,
    )
    assert "transcript" not in full_ev.payload
    assert any(ref.startswith("sha256:") for ref in full_ev.evidence_refs)
    evidence_file = vault / ".power" / "raw-evidence" / "prj_ingest" / f"{full_ev.event_id}.json"
    assert evidence_file.exists()
    assert stat.S_IMODE(evidence_file.stat().st_mode) == 0o600


def test_store_raw_evidence_idempotency_conflict_and_ttl_pruning(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()

    ref1 = store_raw_evidence(vault, "prj_ingest", "evt_raw_1", {"a": 1}, ttl_days=0)
    ref2 = store_raw_evidence(vault, "prj_ingest", "evt_raw_1", {"a": 1}, ttl_days=0)
    assert ref1 == ref2

    with pytest.raises(IdempotencyConflictError, match="already exists with different content"):
        store_raw_evidence(vault, "prj_ingest", "evt_raw_1", {"a": 2}, ttl_days=0)

    evidence_file = vault / ".power" / "raw-evidence" / "prj_ingest" / "evt_raw_1.json"
    old_mtime = evidence_file.stat().st_mtime - (30 * 86400)
    os.utime(evidence_file, (old_mtime, old_mtime))

    assert prune_raw_evidence(vault, "prj_ingest", ttl_days=0) == 0
    assert prune_raw_evidence(vault, "prj_ingest", ttl_days=14) == 1
    assert not evidence_file.exists()


def test_import_project_events_fail_closed_and_derived_sqlite_rebuild(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()

    e1 = _build_signed_event(event_id="evt_imp_1", sequence=1, prev_event_hash="")
    e2 = _build_signed_event(
        event_id="evt_imp_2",
        sequence=2,
        prev_event_hash=e1.event_hash,
        payload={"content": "second"},
    )

    # Reject governance event with zero ledger writes
    bad_gov = _build_signed_event(
        event_id="evt_gov_bad",
        sequence=1,
        prev_event_hash="",
        event_type="project.created",
        payload={"name": "bad"},
    )
    with pytest.raises(PermissionError, match="governance-bearing"):
        import_project_events(vault, "prj_ingest", [bad_gov])
    assert verify_project_ledger(vault, "prj_ingest").event_count == 0

    # Reject raw dialogue in import
    bad_raw = _build_signed_event(
        event_id="evt_raw_bad",
        sequence=1,
        prev_event_hash="",
        payload={"content": "ok", "transcript": ["nope"]},
    )
    with pytest.raises(ValueError, match="raw dialogue"):
        import_project_events(vault, "prj_ingest", [bad_raw])

    # Reject sequence gap
    with pytest.raises(ValueError, match="sequence gap"):
        import_project_events(vault, "prj_ingest", [e2])

    # Reject tampered hash
    tampered = e1.model_copy(update={"event_hash": "a" * 64})
    with pytest.raises(ValueError, match="Event hash mismatch"):
        import_project_events(vault, "prj_ingest", [tampered])

    # Valid batch succeeds
    imported = import_project_events(vault, "prj_ingest", [e2, e1])
    assert imported == 2
    assert [ev.sequence for ev in replay_project(vault, "prj_ingest")] == [1, 2]

    # Rebuild derived SQLite database & verify WAL + projection rows
    rebuilt_count = rebuild_derived_index(vault, project_id="prj_ingest")
    assert rebuilt_count == 2
    db_path = _get_sqlite_path(vault)
    conn = sqlite3.connect(str(db_path))
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(mode).lower() == "wal"
        count = conn.execute(
            "SELECT COUNT(*) FROM events WHERE project_id = 'prj_ingest'"
        ).fetchone()[0]
        assert count == 2
    finally:
        conn.close()

    # Corrupt ledger causes rebuild to fail closed
    store = ProjectEventStore("prj_ingest", vault)
    store.active_events_file.write_text("corrupt\n", encoding="utf-8")
    with pytest.raises(LedgerIntegrityError, match="ledger verification failed"):
        rebuild_derived_index(vault, project_id="prj_ingest")

    # Direct init_derived_database sets foreign_keys=ON
    direct_db = tmp_path / "direct.sqlite3"
    direct_conn = init_derived_database(direct_db)
    try:
        fk = direct_conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk == 1
    finally:
        direct_conn.close()
