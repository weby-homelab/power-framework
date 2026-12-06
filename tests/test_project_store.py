"""Focused unit tests for ProjectEventStore, canonical JSON hashing, and ledger integrity."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from power_framework.core.canonical_json import (
    canonical_json_bytes,
    canonical_json_dumps,
    compute_command_fingerprint,
    compute_event_hash,
    compute_payload_digest,
)
from power_framework.core.project_models import (
    AppendCommand,
    IdempotencyConflictError,
    LedgerIntegrityError,
    generate_deterministic_event_id,
    validate_event_id,
    validate_project_id,
)
from power_framework.core.project_store import (
    PSE_GOVERNANCE_EVENT_TYPES as STORE_GOVERNANCE_EVENTS,
)
from power_framework.core.project_store import (
    ProjectEventStore,
    recover_torn_tail,
    replay_verified_events,
    verify_ledger_integrity,
)

if TYPE_CHECKING:
    from pathlib import Path


def _obs_cmd(
    project_id: str = "prj_store_test",
    *,
    content: str = "observed event",
    actor: str = "agent:tester",
    source: str = "cli",
    idempotency_key: str | None = None,
    event_id: str | None = None,
    timestamp: str | None = "2026-12-06T00:00:00Z",
) -> AppendCommand:
    return AppendCommand(
        project_id=project_id,
        event_type="observation.recorded",
        payload={"content": content},
        actor=actor,
        source=source,
        idempotency_key=idempotency_key,
        event_id=event_id,
        timestamp=timestamp,
    )


def test_validate_identifiers_rejects_traversal_and_bad_formats() -> None:
    assert validate_project_id("prj_alpha_01") == "prj_alpha_01"
    assert validate_event_id("evt_alpha.01-beta") == "evt_alpha.01-beta"

    for bad_project in ("../prj_escape", "prj_a/b", "prj_a\\b", "bad_prefix", "prj_"):
        with pytest.raises(ValueError, match=r"Path traversal|Invalid project_id"):
            validate_project_id(bad_project)

    for bad_event in ("event_1", "evt_", "evt_bad/slash"):
        with pytest.raises(ValueError, match="Invalid event_id"):
            validate_event_id(bad_event)


def test_canonical_json_determinism_unicode_and_non_finite_rejection() -> None:
    a = {"b": 2, "a": {"z": None, "абв": "Київ 🚀"}}
    b = {"a": {"абв": "Київ 🚀", "z": None}, "b": 2}
    assert canonical_json_dumps(a) == canonical_json_dumps(b)
    assert '"Київ 🚀"' in canonical_json_dumps(a)
    assert canonical_json_bytes(a) == canonical_json_dumps(a).encode("utf-8")

    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="NaN and Infinity"):
            canonical_json_dumps({"x": bad})

    fp1 = compute_command_fingerprint(
        actor="agent:a",
        event_type="observation.recorded",
        payload={"k": "v"},
        artifact_refs=["b.txt", "a.txt"],
        evidence_refs=["e2", "e1"],
    )
    fp2 = compute_command_fingerprint(
        actor="agent:a",
        event_type="observation.recorded",
        payload={"k": "v"},
        artifact_refs=["a.txt", "b.txt"],
        evidence_refs=["e1", "e2"],
    )
    assert fp1 == fp2


def test_append_hash_chain_and_governance_writer_boundary(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)

    e1 = store.append(_obs_cmd(content="first", idempotency_key="k1"))
    e2 = store.append(_obs_cmd(content="second", idempotency_key="k2"))

    assert e1.sequence == 1
    assert e1.prev_event_hash == ""
    assert e1.event_id == generate_deterministic_event_id("prj_store_test", "k1")
    assert e1.payload_digest == compute_payload_digest(e1.payload)
    assert e1.event_hash == compute_event_hash(e1.model_dump())

    assert e2.sequence == 2
    assert e2.prev_event_hash == e1.event_hash
    assert e2.event_hash == compute_event_hash(e2.model_dump())

    for gov_type in sorted(STORE_GOVERNANCE_EVENTS):
        payload: dict[str, str] = {}
        if gov_type in ("task.associated", "task.disassociated"):
            payload = {"task_id": "task_1"}
        elif gov_type in ("decision.associated", "decision.disassociated"):
            payload = {"decision_id": "dec_1"}
        with pytest.raises(PermissionError, match="governance-bearing"):
            store.append(
                AppendCommand(
                    project_id="prj_store_test",
                    event_type=gov_type,
                    payload=payload,
                    actor="agent:tester",
                    source="cli",
                )
            )

    res = verify_ledger_integrity("prj_store_test", vault)
    assert res.valid is True
    assert res.event_count == 2
    assert res.last_sequence == 2
    assert res.last_event_hash == e2.event_hash


def test_append_untrusted_rewrites_observation_source(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)

    ev = store.append_untrusted(
        AppendCommand(
            project_id="prj_store_test",
            event_type="task.lifecycle.observed",
            payload={"task_id": "task_1", "state": "completed"},
            actor="agent:external",
            source="pse_governance",
            timestamp="2026-12-06T00:00:00Z",
        )
    )
    assert ev.source == "untrusted_ingest"


def test_idempotency_dedup_and_conflict_detection(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)

    cmd = _obs_cmd(content="stable", idempotency_key="idem-1")
    first = store.append(cmd)
    replay = store.append(cmd)
    assert replay == first
    assert store.verify().event_count == 1

    with pytest.raises(IdempotencyConflictError, match="fingerprint mismatch"):
        store.append(_obs_cmd(content="changed", idempotency_key="idem-1"))

    ev_explicit = store.append(_obs_cmd(content="explicit", event_id="evt_explicit_1"))
    replay_explicit = store.append(_obs_cmd(content="explicit", event_id="evt_explicit_1"))
    assert replay_explicit == ev_explicit
    with pytest.raises(IdempotencyConflictError, match="fingerprint mismatch"):
        store.append(_obs_cmd(content="tampered", event_id="evt_explicit_1"))


def test_governed_append_head_checks_and_provenance(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)

    with pytest.raises(PermissionError, match="governed provenance"):
        store._append_governed(
            AppendCommand(
                project_id="prj_store_test",
                event_type="project.created",
                payload={"name": "demo"},
                actor="user:lead",
                source="cli",
            )
        )

    ev1 = store._append_governed(
        AppendCommand(
            project_id="prj_store_test",
            event_type="project.created",
            payload={"name": "demo"},
            actor="user:lead",
            source="pse_governance",
            timestamp="2026-12-06T00:00:00Z",
        ),
        expected_last_sequence=0,
        expected_last_event_hash="",
    )
    assert ev1.sequence == 1

    with pytest.raises(ValueError, match="head changed"):
        store._append_governed(
            AppendCommand(
                project_id="prj_store_test",
                event_type="project.updated",
                payload={"name": "demo2"},
                actor="user:lead",
                source="pse_governance",
            ),
            expected_last_sequence=0,
        )

    with pytest.raises(ValueError, match="hash changed"):
        store._append_governed(
            AppendCommand(
                project_id="prj_store_test",
                event_type="project.updated",
                payload={"name": "demo2"},
                actor="user:lead",
                source="pse_governance",
            ),
            expected_last_sequence=1,
            expected_last_event_hash="0" * 64,
        )


def test_recover_torn_tail_vs_complete_line_corruption(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)
    e1 = store.append(_obs_cmd(content="valid line"))

    raw = store.active_events_file.read_bytes()
    torn = b'{"event_id":"evt_partial","sequence":2'
    store.active_events_file.write_bytes(raw + torn)

    truncated = recover_torn_tail(store.active_events_file)
    assert truncated == len(torn)
    assert store.active_events_file.read_bytes() == raw
    assert store.verify().valid is True

    # Complete newline-terminated line with tampered payload must NOT be truncated
    tampered_dict = e1.model_dump()
    tampered_dict["sequence"] = 2
    tampered_dict["prev_event_hash"] = e1.event_hash
    tampered_dict["event_id"] = "evt_tampered_2"
    tampered_dict["payload"] = {"content": "tampered"}
    bad_line = (json.dumps(tampered_dict) + "\n").encode("utf-8")
    store.active_events_file.write_bytes(raw + bad_line)

    with pytest.raises(LedgerIntegrityError, match="payload digest mismatch"):
        recover_torn_tail(store.active_events_file)
    assert store.active_events_file.read_bytes() == raw + bad_line


def test_rotate_and_verified_replay_across_partitions(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)

    e1 = store.append(_obs_cmd(content="part1-a"))
    e2 = store.append(_obs_cmd(content="part1-b"))
    archived = store.rotate()
    assert archived is not None
    assert archived.name == "events_000001.jsonl"

    e3 = store.append(_obs_cmd(content="part2-a"))
    assert e3.sequence == 3
    assert e3.prev_event_hash == e2.event_hash

    batch = replay_verified_events("prj_store_test", vault, from_sequence=2)
    assert [ev.event_id for ev in batch.events] == [e2.event_id, e3.event_id]
    assert batch.receipt.verified is True
    assert batch.receipt.event_count == 2
    assert batch.receipt.from_sequence == 2
    assert batch.receipt.to_sequence == 3
    assert batch.receipt.head_event_hash == e3.event_hash
    assert e1.sequence == 1

    with pytest.raises(ValueError, match="Invalid archive_name"):
        store.rotate(archive_name="events_000003.jsonl")


def test_symlink_rejection_in_project_store(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    store = ProjectEventStore("prj_store_test", vault)
    store.append(_obs_cmd(content="seed"))

    target = tmp_path / "outside.jsonl"
    target.write_text("", encoding="utf-8")
    store.active_events_file.unlink()
    store.active_events_file.symlink_to(target)

    with pytest.raises(ValueError, match="symlink"):
        store.verify()
