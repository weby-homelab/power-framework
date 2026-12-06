"""Deterministic generator for immutable cross-language Phase-0 golden vectors.

Produces canonical JSON, event ledger, tamper, Phase-4 temporal authority,
and exact-byte provenance vectors in ``tests/golden/`` for Rust parity testing.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

from power_framework.core import (
    decision_models,
    decision_service,
    project_models,
    project_store,
    state_models,
    state_reducer,
    state_service,
    task_models,
    task_service,
)
from power_framework.core.canonical_json import (
    canonical_json_bytes,
    canonical_json_dumps,
    compute_command_fingerprint,
    compute_event_hash,
    compute_payload_digest,
)
from power_framework.core.project_models import (
    AppendCommand,
    LedgerIntegrityError,
    ProjectEvent,
    generate_deterministic_event_id,
)
from power_framework.core.project_store import ProjectEventStore, recover_torn_tail
from power_framework.core.provenance import capture_bytes, verify_bytes
from power_framework.core.state_models import IllegalStateTransitionError, StateEngineIntegrityError
from power_framework.core.state_service import ProjectStateService

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = REPO_ROOT / "tests" / "golden"
FIXED_NOW = datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC)


class _FrozenDateTime(datetime):
    """Deterministic UTC clock for reproducible golden vector generation."""

    @classmethod
    def now(cls, tz: Any = None) -> _FrozenDateTime:
        if tz is None:
            return cls(2026, 12, 6, 0, 0, 0, tzinfo=UTC)
        dt = FIXED_NOW.astimezone(tz)
        return cls(
            dt.year,
            dt.month,
            dt.day,
            dt.hour,
            dt.minute,
            dt.second,
            dt.microsecond,
            tzinfo=dt.tzinfo,
        )


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _build_canonical_json_vectors() -> dict[str, Any]:
    cases_input = [
        {"name": "empty_object", "value": {}},
        {"name": "primitives_and_nulls", "value": {"b": None, "a": True, "c": 42, "d": -3.5}},
        {
            "name": "nested_unicode_utf8",
            "value": {
                "z_key": [3, 2, 1],
                "абв": "Київ — тестовий вузол ⚙️",
                "nested": {"second": False, "first": "alpha"},
            },
        },
        {
            "name": "saga_payload",
            "value": {
                "project_id": "prj_golden_01",
                "task_id": "task_alpha",
                "relation": "contributes_to",
                "correlation_id": "corr_01",
                "idempotency_key": "idem_01",
                "attempt": 1,
                "max_attempts": 3,
            },
        },
        {
            "name": "float_int_and_control_char_edges",
            "value": {
                "neg_zero": -0.0,
                "one_point_zero": 1.0,
                "large_exp": 1e20,
                "small_exp": 1e-6,
                "beyond_f64_int": 9007199254740993,
                "control_chars": '\n\t"\\/\x00\x1f\x08\x0c\r',
            },
        },
    ]

    serialization_vectors = []
    for case in cases_input:
        val = case["value"]
        dump = canonical_json_dumps(val)
        raw_bytes = canonical_json_bytes(val)
        serialization_vectors.append(
            {
                "name": case["name"],
                "input": val,
                "canonical_json": dump,
                "canonical_utf8_hex": raw_bytes.hex(),
                "payload_digest_sha256": compute_payload_digest(val),
            }
        )

    fingerprint_vectors = [
        {
            "name": "unsorted_refs_with_nulls",
            "args": {
                "actor": "agent:golden",
                "event_type": "observation.recorded",
                "payload": {"content": "check", "level": 2},
                "artifact_refs": ["z.md", "a.md"],
                "evidence_refs": ["sha256:2", "sha256:1"],
                "source": "cli",
                "session_id": None,
                "correlation_id": None,
                "causation_id": None,
            },
            "expected_sha256": compute_command_fingerprint(
                actor="agent:golden",
                event_type="observation.recorded",
                payload={"content": "check", "level": 2},
                artifact_refs=["z.md", "a.md"],
                evidence_refs=["sha256:2", "sha256:1"],
                source="cli",
                session_id=None,
                correlation_id=None,
                causation_id=None,
            ),
        },
        {
            "name": "populated_tracing_ids",
            "args": {
                "actor": "user:admin",
                "event_type": "lesson.recorded",
                "payload": {"title": "Single writer", "summary": "Avoid SQLITE_BUSY"},
                "artifact_refs": [],
                "evidence_refs": [],
                "source": "mcp",
                "session_id": "sess_001",
                "correlation_id": "corr_001",
                "causation_id": "evt_000",
            },
            "expected_sha256": compute_command_fingerprint(
                actor="user:admin",
                event_type="lesson.recorded",
                payload={"title": "Single writer", "summary": "Avoid SQLITE_BUSY"},
                artifact_refs=[],
                evidence_refs=[],
                source="mcp",
                session_id="sess_001",
                correlation_id="corr_001",
                causation_id="evt_000",
            ),
        },
    ]

    deterministic_ids = [
        {
            "project_id": pid,
            "idempotency_key": key,
            "event_id": generate_deterministic_event_id(pid, key),
        }
        for pid, key in (
            ("prj_golden_01", "idem_genesis"),
            ("prj_golden_01", "idem_київ_utf8"),
            ("prj_demo_99", "corr:123:attempt:2"),
        )
    ]

    return {
        "schema": "power.golden.canonical_json.v1",
        "serialization_vectors": serialization_vectors,
        "command_fingerprint_vectors": fingerprint_vectors,
        "deterministic_event_id_vectors": deterministic_ids,
        "rejected_non_finite": ["NaN", "Infinity", "-Infinity"],
        "rejected_nested_non_finite_paths": ["nested[1].x"],
    }


def _build_valid_ledger_chains() -> dict[str, Any]:
    chains: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        # Chain 1: Minimal genesis
        v1 = root / "v1"
        v1.mkdir()
        s1 = ProjectEventStore("prj_golden_min", v1)
        s1.append(
            AppendCommand(
                project_id="prj_golden_min",
                event_type="observation.recorded",
                payload={"content": "genesis observation"},
                actor="agent:golden",
                source="cli",
                idempotency_key="golden_min_1",
                timestamp="2026-12-06T00:00:00Z",
            )
        )
        res1 = s1.verify()
        batch1 = s1.read_verified_replay(from_sequence=1)
        chains.append(
            {
                "name": "minimal_genesis",
                "project_id": "prj_golden_min",
                "files": {
                    "events.jsonl": s1.active_events_file.read_text(encoding="utf-8").splitlines()
                },
                "events": [e.model_dump() for e in batch1.events],
                "expected_verification": res1.model_dump(),
                "expected_receipt": {
                    "project_id": batch1.receipt.project_id,
                    "from_sequence": batch1.receipt.from_sequence,
                    "to_sequence": batch1.receipt.to_sequence,
                    "event_count": batch1.receipt.event_count,
                    "head_event_hash": batch1.receipt.head_event_hash,
                    "verified": batch1.receipt.verified,
                },
            }
        )

        # Chain 2: Multi-event with nulls, populated fields, Unicode, saga payload
        v2 = root / "v2"
        v2.mkdir()
        s2 = ProjectEventStore("prj_golden_multi", v2)
        cmds2 = [
            AppendCommand(
                project_id="prj_golden_multi",
                event_type="observation.recorded",
                payload={"content": "Крок 1: ініціалізація", "tags": ["rust", "parity"]},
                actor="agent:golden",
                source="cli",
                idempotency_key="multi_1",
                timestamp="2026-12-06T00:00:01Z",
            ),
            AppendCommand(
                project_id="prj_golden_multi",
                event_type="risk.opened",
                payload={
                    "title": "Null field serialization mismatch",
                    "probability": "medium",
                    "impact": "high",
                    "mitigation_plan": "Test explicit null preservation",
                },
                actor="user:architect",
                source="mcp",
                session_id="sess_golden_1",
                correlation_id="corr_golden_1",
                causation_id=generate_deterministic_event_id("prj_golden_multi", "multi_1"),
                idempotency_key="multi_2",
                artifact_refs=["contracts/ledger_event.schema.json"],
                evidence_refs=["sha256:" + "a" * 64],
                timestamp="2026-12-06T00:00:02Z",
            ),
            AppendCommand(
                project_id="prj_golden_multi",
                event_type="task.association.requested",
                payload={"project_id": "prj_golden_multi", "task_id": "task_parity_1"},
                actor="system:reconciler",
                source="reconciliation",
                correlation_id="corr_golden_1",
                idempotency_key="multi_3",
                timestamp="2026-12-06T00:00:03Z",
            ),
            AppendCommand(
                project_id="prj_golden_multi",
                event_type="lesson.recorded",
                payload={
                    "title": "Preserve None keys",
                    "summary": "Python model_dump includes null keys in event_hash",
                    "category": "architecture",
                    "applies_to": ["power-ledger"],
                    "recommendation": "Serialize Option::None as JSON null",
                },
                actor="agent:golden",
                source="cli",
                event_id="evt_golden_explicit_4",
                timestamp="2026-12-06T00:00:04Z",
            ),
        ]
        for c in cmds2:
            s2.append(c)
        res2 = s2.verify()
        batch2 = s2.read_verified_replay(from_sequence=1)
        chains.append(
            {
                "name": "multi_event_unicode_and_saga",
                "project_id": "prj_golden_multi",
                "files": {
                    "events.jsonl": s2.active_events_file.read_text(encoding="utf-8").splitlines()
                },
                "events": [e.model_dump() for e in batch2.events],
                "expected_verification": res2.model_dump(),
                "expected_receipt": {
                    "project_id": batch2.receipt.project_id,
                    "from_sequence": batch2.receipt.from_sequence,
                    "to_sequence": batch2.receipt.to_sequence,
                    "event_count": batch2.receipt.event_count,
                    "head_event_hash": batch2.receipt.head_event_hash,
                    "verified": batch2.receipt.verified,
                },
            }
        )

        # Chain 3: Rotated partition chain
        v3 = root / "v3"
        v3.mkdir()
        s3 = ProjectEventStore("prj_golden_rot", v3)
        s3.append(
            AppendCommand(
                project_id="prj_golden_rot",
                event_type="observation.recorded",
                payload={"content": "partition 1 event 1"},
                actor="agent:golden",
                source="cli",
                idempotency_key="rot_1",
                timestamp="2026-12-06T00:01:00Z",
            )
        )
        s3.append(
            AppendCommand(
                project_id="prj_golden_rot",
                event_type="observation.recorded",
                payload={"content": "partition 1 event 2"},
                actor="agent:golden",
                source="cli",
                idempotency_key="rot_2",
                timestamp="2026-12-06T00:01:01Z",
            )
        )
        archived = s3.rotate()
        assert archived is not None
        s3.append(
            AppendCommand(
                project_id="prj_golden_rot",
                event_type="observation.recorded",
                payload={"content": "partition 2 event 3"},
                actor="agent:golden",
                source="cli",
                idempotency_key="rot_3",
                timestamp="2026-12-06T00:01:02Z",
            )
        )
        res3 = s3.verify()
        batch3 = s3.read_verified_replay(from_sequence=2)
        chains.append(
            {
                "name": "rotated_partitions",
                "project_id": "prj_golden_rot",
                "files": {
                    archived.name: archived.read_text(encoding="utf-8").splitlines(),
                    "events.jsonl": s3.active_events_file.read_text(encoding="utf-8").splitlines(),
                },
                "events_from_seq_2": [e.model_dump() for e in batch3.events],
                "expected_verification": res3.model_dump(),
                "expected_receipt_from_seq_2": {
                    "project_id": batch3.receipt.project_id,
                    "from_sequence": batch3.receipt.from_sequence,
                    "to_sequence": batch3.receipt.to_sequence,
                    "event_count": batch3.receipt.event_count,
                    "head_event_hash": batch3.receipt.head_event_hash,
                    "verified": batch3.receipt.verified,
                },
            }
        )

    return {"schema": "power.golden.ledger_valid_chains.v1", "chains": chains}


def _make_raw_event(
    *,
    project_id: str = "prj_tamper",
    event_id: str,
    sequence: int,
    prev_event_hash: str,
    event_type: str = "observation.recorded",
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = payload or {"content": f"event {sequence}"}
    raw: dict[str, Any] = {
        "event_id": event_id,
        "schema_version": "power.project-event.v1",
        "project_id": project_id,
        "sequence": sequence,
        "timestamp": f"2026-12-06T00:00:0{sequence}Z",
        "actor": "agent:golden",
        "source": "cli",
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
    ProjectEvent.model_validate(raw)
    return raw


def _build_tamper_cases() -> dict[str, Any]:
    e1 = _make_raw_event(event_id="evt_tamper_1", sequence=1, prev_event_hash="")
    e2 = _make_raw_event(event_id="evt_tamper_2", sequence=2, prev_event_hash=e1["event_hash"])
    line1 = canonical_json_dumps(e1)
    line2 = canonical_json_dumps(e2)

    cases: list[dict[str, Any]] = []

    def _add_verify_case(name: str, lines: list[str], error_substring: str) -> None:
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td)
            store = ProjectEventStore("prj_tamper", vault)
            store.active_events_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = store.verify()
            assert res.valid is False, f"Expected tamper case {name} to fail verification"
            assert any(error_substring in err for err in res.errors), (
                f"{name}: expected {error_substring!r} in {res.errors}"
            )
            cases.append(
                {
                    "name": name,
                    "kind": "verify_reject",
                    "project_id": "prj_tamper",
                    "raw_content": "\n".join(lines) + "\n",
                    "expected_valid": False,
                    "expected_error_substring": error_substring,
                }
            )

    # 1. Payload tampered without updating digests
    bad_payload = dict(e2)
    bad_payload["payload"] = {"content": "tampered"}
    _add_verify_case(
        "payload_tampered", [line1, canonical_json_dumps(bad_payload)], "Payload digest mismatch"
    )

    # 2. Payload digest mismatch (payload updated, event_hash updated, payload_digest forged)
    bad_pd = dict(e2)
    bad_pd["payload_digest"] = "0" * 64
    bad_pd["event_hash"] = compute_event_hash(bad_pd)
    _add_verify_case(
        "payload_digest_mismatch", [line1, canonical_json_dumps(bad_pd)], "Payload digest mismatch"
    )

    # 3. Event hash mismatch
    bad_eh = dict(e2)
    bad_eh["event_hash"] = "f" * 64
    _add_verify_case(
        "event_hash_mismatch", [line1, canonical_json_dumps(bad_eh)], "Event hash mismatch"
    )

    # 4. Broken prev_event_hash
    bad_prev = _make_raw_event(event_id="evt_tamper_2", sequence=2, prev_event_hash="1" * 64)
    _add_verify_case(
        "prev_event_hash_broken", [line1, canonical_json_dumps(bad_prev)], "Broken prev_event_hash"
    )

    # 5. Sequence gap
    bad_seq = _make_raw_event(event_id="evt_tamper_3", sequence=3, prev_event_hash=e1["event_hash"])
    _add_verify_case("sequence_gap", [line1, canonical_json_dumps(bad_seq)], "Broken sequence")

    # 6. Duplicate event_id
    dup_id = _make_raw_event(event_id="evt_tamper_1", sequence=2, prev_event_hash=e1["event_hash"])
    _add_verify_case(
        "duplicate_event_id", [line1, canonical_json_dumps(dup_id)], "Duplicate event_id"
    )

    # 7. Project ID mismatch
    wrong_proj = _make_raw_event(
        project_id="prj_other",
        event_id="evt_tamper_2",
        sequence=2,
        prev_event_hash=e1["event_hash"],
    )
    _add_verify_case(
        "project_id_mismatch", [line1, canonical_json_dumps(wrong_proj)], "Project ID mismatch"
    )

    # 8. Unknown event_type
    bad_type = dict(e2)
    bad_type["event_type"] = "shell.exec.root"
    _add_verify_case(
        "unknown_event_type", [line1, canonical_json_dumps(bad_type)], "Schema validation error"
    )

    # 9. Malformed JSON
    _add_verify_case("malformed_json", [line1, "{not valid json"], "Malformed JSON")

    # 10. Torn tail (unterminated trailing bytes)
    torn_tail_bytes = '{"event_id":"evt_partial","sequence":2'
    raw_torn = line1 + "\n" + torn_tail_bytes
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        store = ProjectEventStore("prj_tamper", vault)
        store.active_events_file.write_bytes(raw_torn.encode("utf-8"))
        truncated = recover_torn_tail(store.active_events_file)
        assert truncated == len(torn_tail_bytes.encode("utf-8"))
        assert store.verify().valid is True
    cases.append(
        {
            "name": "torn_tail_unterminated",
            "kind": "torn_tail_recover",
            "project_id": "prj_tamper",
            "raw_content": raw_torn,
            "expected_truncated_bytes": len(torn_tail_bytes.encode("utf-8")),
            "expected_post_recovery_content": line1 + "\n",
        }
    )

    # 11. Complete line corruption must NOT truncate and must raise LedgerIntegrityError
    bad_complete = line1 + "\n" + canonical_json_dumps(bad_payload) + "\n"
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        store = ProjectEventStore("prj_tamper", vault)
        store.active_events_file.write_bytes(bad_complete.encode("utf-8"))
        raised = False
        try:
            recover_torn_tail(store.active_events_file)
        except LedgerIntegrityError:
            raised = True
        assert raised
        assert store.active_events_file.read_text(encoding="utf-8") == bad_complete
    cases.append(
        {
            "name": "complete_line_corruption",
            "kind": "recover_reject_no_truncate",
            "project_id": "prj_tamper",
            "raw_content": bad_complete,
            "expected_exception": "LedgerIntegrityError",
        }
    )

    # Keep line2 referenced so flake/unused warning never triggers
    assert line2

    return {"schema": "power.golden.ledger_tamper_cases.v1", "cases": cases}


def _snapshot_vault_files(vault: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    power_dir = vault / ".power"
    for file_path in sorted(power_dir.rglob("*")):
        if file_path.is_file() and file_path.name != ".lock":
            rel = file_path.relative_to(vault).as_posix()
            files[rel] = file_path.read_text(encoding="utf-8")
    return files


def _append_gov(
    vault: Path,
    project_id: str,
    event_type: str,
    payload: dict[str, Any],
    *,
    actor: str = "user:lead",
    evidence_refs: list[str] | None = None,
    source: str = "pse_governance",
    event_id: str | None = None,
) -> None:
    store = ProjectEventStore(project_id, vault)
    if event_id is None:
        next_seq = store.verify().last_sequence + 1
        event_id = f"evt_{project_id}_{next_seq:03d}"
    cmd = AppendCommand(
        project_id=project_id,
        event_type=event_type,
        payload=payload,
        actor=actor,
        source=source,
        evidence_refs=evidence_refs or [],
        event_id=event_id,
    )
    if source == "pse_governance":
        store._append_governed(cmd)
    else:
        store._append_unchecked(cmd)


def _build_phase4_temporal_replays() -> dict[str, Any]:
    with (
        patch.object(project_store, "datetime", _FrozenDateTime),
        patch.object(state_service, "datetime", _FrozenDateTime),
        patch.object(state_models, "datetime", _FrozenDateTime)
        if hasattr(state_models, "datetime")
        else patch.object(project_models, "datetime", _FrozenDateTime),
        patch.object(state_reducer, "datetime", _FrozenDateTime)
        if hasattr(state_reducer, "datetime")
        else patch.object(project_models, "datetime", _FrozenDateTime),
        patch.object(task_service, "datetime", _FrozenDateTime),
        patch.object(task_models, "datetime", _FrozenDateTime),
        patch.object(decision_service, "datetime", _FrozenDateTime),
        patch.object(decision_models, "datetime", _FrozenDateTime),
    ):
        scenarios: list[dict[str, Any]] = []

        # Scenario 1: Valid lifecycle DISCOVERY -> PLANNING -> EXECUTION -> MONITORING -> CLOSING
        with tempfile.TemporaryDirectory() as td:
            vault = Path(td) / "vault"
            vault.mkdir()
            pid = "prj_golden_lifecycle"
            actor = "user:lead"
            tasks = task_service.TaskService(vault)
            tasks.create_task(
                task_id="task_exec",
                title="Execute core parity",
                objective="Verify Phase 4 lifecycle",
                owner="local",
                state="working",
            )
            decisions = decision_service.DecisionService(vault, task_service=tasks)
            decisions.create_decision(
                decision_id="dec_exec",
                task_id="task_exec",
                title="Approve execution",
                requested_by="requester",
                allowed_actors=["operator"],
            )
            decisions.resolve_decision(
                "dec_exec", action="approve", actor="operator", authority="apply"
            )

            _append_gov(vault, pid, "project.created", {"name": pid, "owner": actor}, actor=actor)
            _append_gov(
                vault,
                pid,
                "evidence.attached",
                {"evidence_id": "evi_charter", "evidence_type": "charter"},
                actor=actor,
            )
            svc = ProjectStateService(vault, task_service=tasks, decision_service=decisions)
            svc.append_governance_evaluation(pid, "dor", actor=actor, event_id="evt_dor_1")
            _append_gov(
                vault,
                pid,
                "project.phase.changed",
                {"target_phase": "PLANNING", "owner": actor},
                actor=actor,
                evidence_refs=["evi_charter"],
            )
            _append_gov(
                vault, pid, "raci.assigned", {"role": "Accountable", "actor": actor}, actor=actor
            )
            _append_gov(vault, pid, "task.associated", {"task_id": "task_exec"}, actor=actor)
            _append_gov(vault, pid, "decision.associated", {"decision_id": "dec_exec"}, actor=actor)
            svc.append_governance_evaluation(
                pid, "dor", actor=actor, evidence_refs=["evi_charter"], event_id="evt_dor_2"
            )
            _append_gov(
                vault,
                pid,
                "project.phase.changed",
                {"target_phase": "EXECUTION", "approval_ref": "dec_exec"},
                actor=actor,
                evidence_refs=["evi_charter"],
            )
            _append_gov(
                vault, pid, "project.phase.changed", {"target_phase": "MONITORING"}, actor=actor
            )

            historical = svc.rebuild_historical_governance_state(pid)
            before_overlay = svc.rebuild_project_state(pid)
            before_snapshot_files = _snapshot_vault_files(vault)

            # Mutate live federated overlay: complete task_exec
            proof = vault / "proof.txt"
            proof.write_text("verified", encoding="utf-8")
            live_task = tasks.get_task("task_exec")
            assert live_task is not None
            tasks.transition_task(
                "task_exec",
                "completed",
                actor="local",
                expected_revision=live_task.revision,
                completion_postcondition="verified",
                completion_artifact_refs=["proof.txt"],
            )
            after_overlay = svc.rebuild_project_state(pid)
            after_snapshot_files = _snapshot_vault_files(vault)

            scenarios.append(
                {
                    "name": "valid_lifecycle_and_overlay_invariance",
                    "kind": "valid_replay",
                    "project_id": pid,
                    "vault_files_before_overlay": before_snapshot_files,
                    "vault_files_after_overlay": after_snapshot_files,
                    "expected_historical": {
                        "current_phase": historical.current_phase.value,
                        "phase_history_count": len(historical.phase_history),
                        "state_revision": historical.state_revision,
                    },
                    "expected_before_overlay": {
                        "current_phase": before_overlay.current_phase.value,
                        "phase_history": [p.model_dump() for p in before_overlay.phase_history],
                        "task_state": before_overlay.tasks["task_exec"].state,
                        "state_revision": before_overlay.state_revision,
                    },
                    "expected_after_overlay": {
                        "current_phase": after_overlay.current_phase.value,
                        "phase_history": [p.model_dump() for p in after_overlay.phase_history],
                        "task_state": after_overlay.tasks["task_exec"].state,
                        "state_revision": after_overlay.state_revision,
                    },
                }
            )

        # Negative temporal scenarios
        neg_specs = [
            (
                "future_task_association",
                "MISSING_CANONICAL_DOR_EVALUATION",
                "IllegalStateTransitionError",
            ),
            (
                "future_decision_association",
                "MISSING_REQUIRED_APPROVAL",
                "IllegalStateTransitionError",
            ),
            (
                "future_decision_approval",
                "MISSING_REQUIRED_APPROVAL",
                "IllegalStateTransitionError",
            ),
            ("future_raci_assignment", "raci_accountable_assigned", "IllegalStateTransitionError"),
            (
                "future_evidence_attachment",
                "EVIDENCE_REF_NOT_CANONICALLY_ATTACHED",
                "IllegalStateTransitionError",
            ),
            (
                "untrusted_dor_source",
                "Invalid historical governance evaluation",
                "AuthoritativeStateError",
            ),
        ]
        for mode, match_str, exc_name in neg_specs:
            with tempfile.TemporaryDirectory() as td:
                vault = Path(td) / "vault"
                vault.mkdir()
                pid = f"prj_{mode}"
                actor = "user:lead"
                tasks = task_service.TaskService(vault)
                decisions = decision_service.DecisionService(vault, task_service=tasks)
                svc = ProjectStateService(vault, task_service=tasks, decision_service=decisions)

                if mode == "future_evidence_attachment":
                    _append_gov(
                        vault, pid, "project.created", {"name": pid, "owner": actor}, actor=actor
                    )
                    svc.append_governance_evaluation(pid, "dor", actor=actor, event_id="evt_dor_1")
                    _append_gov(
                        vault,
                        pid,
                        "project.phase.changed",
                        {"target_phase": "PLANNING"},
                        actor=actor,
                        evidence_refs=["evi_later"],
                    )
                    _append_gov(
                        vault, pid, "evidence.attached", {"evidence_id": "evi_later"}, actor=actor
                    )
                elif mode == "untrusted_dor_source":
                    _append_gov(
                        vault, pid, "project.created", {"name": pid, "owner": actor}, actor=actor
                    )
                    _append_gov(
                        vault,
                        pid,
                        "dor.evaluated",
                        {"result": "passed", "passed": True},
                        actor=actor,
                        source="cli",
                    )
                else:
                    tasks.create_task(
                        task_id="task_x",
                        title="task_x",
                        objective="neg test",
                        owner="local",
                        state="ready",
                    )
                    decisions.create_decision(
                        decision_id="dec_x",
                        task_id="task_x",
                        title="dec_x",
                        requested_by="requester",
                        allowed_actors=["operator"],
                    )
                    if mode != "future_decision_approval":
                        decisions.resolve_decision(
                            "dec_x", action="approve", actor="operator", authority="apply"
                        )
                    _append_gov(
                        vault, pid, "project.created", {"name": pid, "owner": actor}, actor=actor
                    )
                    _append_gov(
                        vault,
                        pid,
                        "evidence.attached",
                        {"evidence_id": "evi_charter", "evidence_type": "charter"},
                        actor=actor,
                    )
                    svc.append_governance_evaluation(pid, "dor", actor=actor, event_id="evt_dor_1")
                    _append_gov(
                        vault,
                        pid,
                        "project.phase.changed",
                        {"target_phase": "PLANNING", "owner": actor},
                        actor=actor,
                        evidence_refs=["evi_charter"],
                    )
                    if mode != "future_raci_assignment":
                        _append_gov(
                            vault,
                            pid,
                            "raci.assigned",
                            {"role": "Accountable", "actor": actor},
                            actor=actor,
                        )
                    if mode != "future_task_association":
                        _append_gov(
                            vault, pid, "task.associated", {"task_id": "task_x"}, actor=actor
                        )
                    if mode != "future_decision_association":
                        _append_gov(
                            vault, pid, "decision.associated", {"decision_id": "dec_x"}, actor=actor
                        )
                    if mode != "future_task_association":
                        svc.append_governance_evaluation(
                            pid,
                            "dor",
                            actor=actor,
                            evidence_refs=["evi_charter"],
                            event_id="evt_dor_2",
                        )
                    _append_gov(
                        vault,
                        pid,
                        "project.phase.changed",
                        {"target_phase": "EXECUTION", "approval_ref": "dec_x"},
                        actor=actor,
                        evidence_refs=["evi_charter"],
                    )
                    if mode == "future_task_association":
                        _append_gov(
                            vault, pid, "task.associated", {"task_id": "task_x"}, actor=actor
                        )
                    elif mode == "future_decision_association":
                        _append_gov(
                            vault, pid, "decision.associated", {"decision_id": "dec_x"}, actor=actor
                        )
                    elif mode == "future_raci_assignment":
                        _append_gov(
                            vault,
                            pid,
                            "raci.assigned",
                            {"role": "Accountable", "actor": actor},
                            actor=actor,
                        )
                    elif mode == "future_decision_approval":
                        decisions.resolve_decision(
                            "dec_x", action="approve", actor="operator", authority="apply"
                        )

                caught: Exception | None = None
                try:
                    svc.rebuild_project_state(pid)
                except (IllegalStateTransitionError, StateEngineIntegrityError) as exc:
                    caught = exc
                assert caught is not None
                assert type(caught).__name__ == exc_name
                assert match_str in str(caught)

                scenarios.append(
                    {
                        "name": mode,
                        "kind": "negative_temporal_reject",
                        "project_id": pid,
                        "vault_files": _snapshot_vault_files(vault),
                        "expected_exception": exc_name,
                        "expected_error_substring": match_str,
                    }
                )

    return {"schema": "power.golden.phase4_temporal_replays.v1", "scenarios": scenarios}


def _build_provenance_vectors() -> dict[str, Any]:
    samples = [
        ("ascii_plain", b"exact-byte-evidence\n", "fixture://ascii/1", "text/plain"),
        ("utf8_ukrainian", "Доказ №1: цілісність OK".encode(), "fixture://utf8/1", "text/plain"),
        ("binary_bytes", bytes(range(0, 32)), "fixture://bin/1", "application/octet-stream"),
    ]
    valid_records = []
    for name, raw, identity, media_type in samples:
        rec = capture_bytes(
            raw,
            source_identity=identity,
            media_type=media_type,
            authority="publisher",
            freshness="current",
            support="supported",
            captured_at=FIXED_NOW - timedelta(hours=2),
        )
        assert verify_bytes(rec, raw) is True
        tampered = raw + b"\x00"
        assert verify_bytes(rec, tampered) is False
        valid_records.append(
            {
                "name": name,
                "content_hex": raw.hex(),
                "tampered_hex": tampered.hex(),
                "record": rec.as_dict(),
                "expected_sha256": hashlib.sha256(raw).hexdigest(),
                "expected_size_bytes": len(raw),
            }
        )

    return {
        "schema": "power.golden.provenance.v1",
        "valid_captures": valid_records,
        "invalid_record_cases": [
            {"name": "unsupported_schema", "patch": {"schema_version": "power.provenance.v2"}},
            {"name": "bad_digest_length", "patch": {"content_sha256": "abcd"}},
            {"name": "negative_size", "patch": {"size_bytes": -5}},
            {"name": "unsupported_authority", "patch": {"authority": "root"}},
        ],
    }


def _write_readme() -> None:
    readme = """# POWER Cross-Language Golden Vectors

These immutable fixtures define the byte-exact parity contract between the
Python Phase-2/3/4 reference implementation and the Rust `power-ledger` crate.

## Canonical Serialization Rules (`POWER Canonical JSON v1`)
- UTF-8 without BOM
- Lexicographically sorted dictionary keys (`sort_keys=True`)
- Compact separators `(",", ":")` with no extra whitespace
- `ensure_ascii=False` (raw UTF-8 characters preserved, never `\\uXXXX` escaped)
- Explicit `null` fields preserved in `ProjectEvent` (`session_id`, `correlation_id`,
  `causation_id`, `idempotency_key` MUST NOT be skipped with `skip_serializing_if`)
- Non-finite floats (`NaN`, `+Infinity`, `-Infinity`) rejected fail-closed

## Regeneration
Run from repository root:
```bash
.venv/bin/python scripts/generate_golden_vectors.py
```
"""
    (GOLDEN_DIR / "README.md").write_text(readme, encoding="utf-8")


def main() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(GOLDEN_DIR / "canonical_json_vectors.json", _build_canonical_json_vectors())
    _write_json(GOLDEN_DIR / "ledger_valid_chains.json", _build_valid_ledger_chains())
    _write_json(GOLDEN_DIR / "ledger_tamper_cases.json", _build_tamper_cases())
    _write_json(GOLDEN_DIR / "phase4_temporal_replays.json", _build_phase4_temporal_replays())
    _write_json(GOLDEN_DIR / "provenance_vectors.json", _build_provenance_vectors())
    _write_readme()
    print(f"Generated golden vectors in {GOLDEN_DIR}")


if __name__ == "__main__":
    main()
