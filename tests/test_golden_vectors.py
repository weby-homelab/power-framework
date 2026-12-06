"""Verification suite asserting 100% parity against immutable tests/golden/ vectors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from power_framework.core.canonical_json import (
    canonical_json_bytes,
    canonical_json_dumps,
    compute_command_fingerprint,
    compute_event_hash,
    compute_payload_digest,
)
from power_framework.core.project_models import (
    LedgerIntegrityError,
    generate_deterministic_event_id,
)
from power_framework.core.project_store import ProjectEventStore, recover_torn_tail
from power_framework.core.provenance import ProvenanceError, ProvenanceRecord, verify_bytes
from power_framework.core.state_models import IllegalStateTransitionError, StateEngineIntegrityError
from power_framework.core.state_service import ProjectStateService

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"


def _load_golden(filename: str) -> dict[str, Any]:
    path = GOLDEN_DIR / filename
    return json.loads(path.read_text(encoding="utf-8"))


def test_golden_canonical_json_vectors() -> None:
    doc = _load_golden("canonical_json_vectors.json")
    for vec in doc["serialization_vectors"]:
        value = vec["input"]
        assert canonical_json_dumps(value) == vec["canonical_json"]
        assert canonical_json_bytes(value).hex() == vec["canonical_utf8_hex"]
        assert compute_payload_digest(value) == vec["payload_digest_sha256"]

    for vec in doc["command_fingerprint_vectors"]:
        args = vec["args"]
        assert compute_command_fingerprint(**args) == vec["expected_sha256"]

    for vec in doc["deterministic_event_id_vectors"]:
        assert (
            generate_deterministic_event_id(vec["project_id"], vec["idempotency_key"])
            == vec["event_id"]
        )

    for marker in doc["rejected_non_finite"]:
        non_finite = float(marker)
        with pytest.raises(ValueError, match="NaN and Infinity"):
            canonical_json_dumps({"value": non_finite})
        with pytest.raises(ValueError, match="NaN and Infinity"):
            canonical_json_dumps({"nested": [1, {"x": non_finite}]})


def test_golden_valid_ledger_chains(tmp_path: Path) -> None:
    doc = _load_golden("ledger_valid_chains.json")
    for idx, chain in enumerate(doc["chains"]):
        vault = tmp_path / f"chain_{idx}"
        vault.mkdir()
        project_id = chain["project_id"]
        store = ProjectEventStore(project_id, vault)
        for filename, lines in chain["files"].items():
            target = store.project_dir / filename
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")

        res = store.verify()
        assert res.model_dump() == chain["expected_verification"]

        if "events" in chain:
            batch = store.read_verified_replay(from_sequence=1)
            assert [e.model_dump() for e in batch.events] == chain["events"]
            for ev in batch.events:
                assert ev.payload_digest == compute_payload_digest(ev.payload)
                assert ev.event_hash == compute_event_hash(ev.model_dump())
            exp_r = chain["expected_receipt"]
            assert batch.receipt.project_id == exp_r["project_id"]
            assert batch.receipt.from_sequence == exp_r["from_sequence"]
            assert batch.receipt.to_sequence == exp_r["to_sequence"]
            assert batch.receipt.event_count == exp_r["event_count"]
            assert batch.receipt.head_event_hash == exp_r["head_event_hash"]
            assert batch.receipt.verified == exp_r["verified"]

        if "events_from_seq_2" in chain:
            batch2 = store.read_verified_replay(from_sequence=2)
            assert [e.model_dump() for e in batch2.events] == chain["events_from_seq_2"]
            exp_r2 = chain["expected_receipt_from_seq_2"]
            assert batch2.receipt.event_count == exp_r2["event_count"]
            assert batch2.receipt.head_event_hash == exp_r2["head_event_hash"]


def test_golden_ledger_tamper_cases(tmp_path: Path) -> None:
    doc = _load_golden("ledger_tamper_cases.json")
    for idx, case in enumerate(doc["cases"]):
        vault = tmp_path / f"tamper_{idx}"
        vault.mkdir()
        store = ProjectEventStore(case["project_id"], vault)
        store.active_events_file.write_bytes(case["raw_content"].encode("utf-8"))

        kind = case["kind"]
        if kind == "verify_reject":
            res = store.verify()
            assert res.valid is case["expected_valid"]
            assert any(case["expected_error_substring"] in err for err in res.errors)
        elif kind == "torn_tail_recover":
            truncated = recover_torn_tail(store.active_events_file)
            assert truncated == case["expected_truncated_bytes"]
            assert (
                store.active_events_file.read_text(encoding="utf-8")
                == case["expected_post_recovery_content"]
            )
            assert store.verify().valid is True
        elif kind == "recover_reject_no_truncate":
            with pytest.raises(LedgerIntegrityError):
                recover_torn_tail(store.active_events_file)
            assert store.active_events_file.read_text(encoding="utf-8") == case["raw_content"]
        else:
            pytest.fail(f"Unknown golden tamper case kind: {kind}")


def _materialize_vault_files(vault: Path, files: dict[str, str]) -> None:
    for rel_path, content in files.items():
        target = vault / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def test_golden_phase4_temporal_replays(tmp_path: Path) -> None:
    doc = _load_golden("phase4_temporal_replays.json")
    for idx, scenario in enumerate(doc["scenarios"]):
        if scenario["kind"] == "valid_replay":
            vault_before = tmp_path / f"p4_before_{idx}"
            vault_before.mkdir()
            _materialize_vault_files(vault_before, scenario["vault_files_before_overlay"])
            svc_before = ProjectStateService(vault_before)
            pid = scenario["project_id"]

            hist = svc_before.rebuild_historical_governance_state(pid)
            assert hist.current_phase.value == scenario["expected_historical"]["current_phase"]
            assert len(hist.phase_history) == scenario["expected_historical"]["phase_history_count"]
            assert hist.state_revision == scenario["expected_historical"]["state_revision"]

            before = svc_before.rebuild_project_state(pid)
            assert (
                before.current_phase.value == scenario["expected_before_overlay"]["current_phase"]
            )
            assert [p.model_dump() for p in before.phase_history] == scenario[
                "expected_before_overlay"
            ]["phase_history"]
            assert (
                before.tasks["task_exec"].state == scenario["expected_before_overlay"]["task_state"]
            )

            vault_after = tmp_path / f"p4_after_{idx}"
            vault_after.mkdir()
            _materialize_vault_files(vault_after, scenario["vault_files_after_overlay"])
            svc_after = ProjectStateService(vault_after)
            after = svc_after.rebuild_project_state(pid)
            assert after.current_phase.value == scenario["expected_after_overlay"]["current_phase"]
            assert [p.model_dump() for p in after.phase_history] == scenario[
                "expected_after_overlay"
            ]["phase_history"]
            assert (
                after.tasks["task_exec"].state == scenario["expected_after_overlay"]["task_state"]
            )
        elif scenario["kind"] == "negative_temporal_reject":
            vault_neg = tmp_path / f"p4_neg_{idx}"
            vault_neg.mkdir()
            _materialize_vault_files(vault_neg, scenario["vault_files"])
            svc_neg = ProjectStateService(vault_neg)
            with pytest.raises(
                (IllegalStateTransitionError, StateEngineIntegrityError)
            ) as exc_info:
                svc_neg.rebuild_project_state(scenario["project_id"])
            assert type(exc_info.value).__name__ == scenario["expected_exception"]
            assert scenario["expected_error_substring"] in str(exc_info.value)
        else:
            pytest.fail(f"Unknown scenario kind: {scenario['kind']}")


def test_golden_provenance_vectors() -> None:
    doc = _load_golden("provenance_vectors.json")
    for vec in doc["valid_captures"]:
        raw = bytes.fromhex(vec["content_hex"])
        tampered = bytes.fromhex(vec["tampered_hex"])
        record = ProvenanceRecord.from_dict(vec["record"])
        assert record.content_sha256 == vec["expected_sha256"]
        assert record.size_bytes == vec["expected_size_bytes"]
        assert verify_bytes(record, raw) is True
        assert verify_bytes(record, tampered) is False

    base_record = doc["valid_captures"][0]["record"]
    for bad in doc["invalid_record_cases"]:
        mutated = {**base_record, **bad["patch"]}
        with pytest.raises(ProvenanceError):
            ProvenanceRecord.from_dict(mutated)
