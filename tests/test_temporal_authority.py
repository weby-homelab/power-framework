"""Property-based tests (Hypothesis) for Phase-4 temporal authority and canonical ledger invariants."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from power_framework.core.canonical_json import canonical_json_dumps
from power_framework.core.decision_service import DecisionService
from power_framework.core.project_models import AppendCommand, LedgerIntegrityError
from power_framework.core.project_store import ProjectEventStore
from power_framework.core.state_models import (
    IllegalStateTransitionError,
    StateEngineIntegrityError,
)
from power_framework.core.state_reducer import ProjectStateReducer
from power_framework.core.state_service import ProjectStateService
from power_framework.core.task_service import TaskService

_SAFE_TOKEN = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789",
    min_size=2,
    max_size=12,
)
_JSON_LEAF = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-10_000, max_value=10_000),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.text(min_size=0, max_size=24),
)
_JSON_VALUE = st.recursive(
    _JSON_LEAF,
    lambda children: st.one_of(
        st.lists(children, max_size=4),
        st.dictionaries(st.text(min_size=1, max_size=10), children, max_size=4),
    ),
    max_leaves=12,
)


def _append_governed(
    vault: Path,
    project_id: str,
    event_type: str,
    payload: dict[str, Any],
    *,
    actor: str = "user:lead",
    evidence_refs: list[str] | None = None,
) -> None:
    store = ProjectEventStore(project_id, vault)
    store._append_governed(
        AppendCommand(
            project_id=project_id,
            event_type=event_type,
            payload=payload,
            actor=actor,
            source="pse_governance",
            evidence_refs=evidence_refs or [],
        )
    )


def _seed_planning_project(vault: Path, project_id: str, actor: str) -> None:
    _append_governed(
        vault,
        project_id,
        "project.created",
        {"name": project_id, "owner": actor},
        actor=actor,
    )
    _append_governed(
        vault,
        project_id,
        "evidence.attached",
        {"evidence_id": "evi_charter", "evidence_type": "charter"},
        actor=actor,
    )
    ProjectStateService(vault).append_governance_evaluation(project_id, "dor", actor=actor)
    _append_governed(
        vault,
        project_id,
        "project.phase.changed",
        {"target_phase": "PLANNING", "owner": actor},
        actor=actor,
        evidence_refs=["evi_charter"],
    )


@given(
    items=st.lists(
        st.tuples(st.text(min_size=1, max_size=10), _JSON_VALUE),
        min_size=1,
        max_size=8,
        unique_by=lambda pair: pair[0],
    )
)
@settings(max_examples=30, deadline=None)
def test_canonical_json_is_key_order_invariant(items: list[tuple[str, Any]]) -> None:
    forward = dict(items)
    reversed_dict = dict(reversed(items))
    assert canonical_json_dumps(forward) == canonical_json_dumps(reversed_dict)


@given(
    messages=st.lists(
        st.text(min_size=1, max_size=30),
        min_size=3,
        max_size=5,
    )
)
@settings(max_examples=20, deadline=None)
def test_event_permutation_and_payload_tampering_fail_closed(messages: list[str]) -> None:
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        project_id = "prj_prop_perm"
        store = ProjectEventStore(project_id, vault)
        store._append_governed(
            AppendCommand(
                project_id=project_id,
                event_type="project.created",
                payload={"name": project_id, "owner": "user:lead"},
                actor="user:lead",
                source="pse_governance",
            )
        )
        for msg in messages:
            store.append(
                AppendCommand(
                    project_id=project_id,
                    event_type="observation.recorded",
                    payload={"content": msg},
                    actor="agent:prop",
                    source="cli",
                )
            )

        lines = [
            ln
            for ln in store.active_events_file.read_text(encoding="utf-8").split("\n")
            if ln.strip()
        ]
        assert len(lines) >= 4
        # Swap last two events (violates sequence monotonicity and prev_event_hash)
        swapped = [*lines[:-2], lines[-1], lines[-2]]
        store.active_events_file.write_text("\n".join(swapped) + "\n", encoding="utf-8")

        assert store.verify().valid is False
        with pytest.raises((LedgerIntegrityError, StateEngineIntegrityError, ValueError)):
            ProjectStateService(vault).rebuild_project_state(project_id)

        # Restore valid order, then tamper a single payload character without updating digests
        first_obj = json.loads(lines[1])
        first_obj["payload"]["content"] = f"{first_obj['payload']['content']}!"
        tampered = [lines[0], json.dumps(first_obj), *lines[2:]]
        store.active_events_file.write_text("\n".join(tampered) + "\n", encoding="utf-8")
        assert store.verify().valid is False


@given(
    actor_slug=_SAFE_TOKEN,
    task_slug=_SAFE_TOKEN,
    decision_slug=_SAFE_TOKEN,
    mode=st.sampled_from(["late_task", "late_decision", "late_raci", "late_approval"]),
)
@settings(max_examples=20, deadline=None)
def test_retroactive_authority_never_legalizes_prior_transition(
    actor_slug: str,
    task_slug: str,
    decision_slug: str,
    mode: str,
) -> None:
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        project_id = "prj_prop_retro"
        actor = f"user:{actor_slug}"
        task_id = f"task_{task_slug}"
        dec_id = f"dec_{decision_slug}"

        tasks = TaskService(vault)
        tasks.create_task(
            task_id=task_id,
            title=task_id,
            objective="property test",
            owner="local",
            state="ready",
        )
        decisions = DecisionService(vault, task_service=tasks)
        decisions.create_decision(
            decision_id=dec_id,
            task_id=task_id,
            title=dec_id,
            requested_by="requester",
            allowed_actors=["operator"],
        )
        if mode != "late_approval":
            decisions.resolve_decision(
                dec_id,
                action="approve",
                actor="operator",
                authority="apply",
            )

        _seed_planning_project(vault, project_id, actor)
        if mode != "late_raci":
            _append_governed(
                vault,
                project_id,
                "raci.assigned",
                {"role": "Accountable", "actor": actor},
                actor=actor,
            )
        if mode != "late_task":
            _append_governed(
                vault, project_id, "task.associated", {"task_id": task_id}, actor=actor
            )
        if mode != "late_decision":
            _append_governed(
                vault, project_id, "decision.associated", {"decision_id": dec_id}, actor=actor
            )

        state_service = ProjectStateService(vault, task_service=tasks, decision_service=decisions)
        if mode == "late_task":
            with pytest.raises(ValueError, match="BLOCKED_DOR_NO_TASKS"):
                state_service.append_governance_evaluation(
                    project_id,
                    "dor",
                    actor=actor,
                    evidence_refs=["evi_charter"],
                )
        else:
            state_service.append_governance_evaluation(
                project_id,
                "dor",
                actor=actor,
                evidence_refs=["evi_charter"],
            )
        _append_governed(
            vault,
            project_id,
            "project.phase.changed",
            {"target_phase": "EXECUTION", "approval_ref": dec_id},
            actor=actor,
            evidence_refs=["evi_charter"],
        )

        # Retroactively append or approve the missing authority after the transition
        if mode == "late_task":
            _append_governed(
                vault, project_id, "task.associated", {"task_id": task_id}, actor=actor
            )
        elif mode == "late_decision":
            _append_governed(
                vault, project_id, "decision.associated", {"decision_id": dec_id}, actor=actor
            )
        elif mode == "late_raci":
            _append_governed(
                vault,
                project_id,
                "raci.assigned",
                {"role": "Accountable", "actor": actor},
                actor=actor,
            )
        else:
            decisions.resolve_decision(
                dec_id,
                action="approve",
                actor="operator",
                authority="apply",
            )

        with pytest.raises(IllegalStateTransitionError):
            ProjectStateService(
                vault, task_service=tasks, decision_service=decisions
            ).rebuild_project_state(project_id)


@given(
    task_slug=_SAFE_TOKEN,
    extra_decisions=st.lists(_SAFE_TOKEN, min_size=1, max_size=3, unique=True),
)
@settings(max_examples=15, deadline=None)
def test_federated_overlay_mutations_never_rewrite_phase_history(
    task_slug: str,
    extra_decisions: list[str],
) -> None:
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        project_id = "prj_prop_overlay"
        actor = "user:lead"
        task_id = f"task_{task_slug}"

        tasks = TaskService(vault)
        tasks.create_task(
            task_id=task_id,
            title=task_id,
            objective="overlay invariance",
            owner="local",
            state="working",
        )
        decisions = DecisionService(vault, task_service=tasks)
        decisions.create_decision(
            decision_id="dec_exec",
            task_id=task_id,
            title="dec_exec",
            requested_by="requester",
            allowed_actors=["operator"],
        )
        decisions.resolve_decision(
            "dec_exec", action="approve", actor="operator", authority="apply"
        )

        _seed_planning_project(vault, project_id, actor)
        _append_governed(
            vault, project_id, "raci.assigned", {"role": "Accountable", "actor": actor}, actor=actor
        )
        _append_governed(vault, project_id, "task.associated", {"task_id": task_id}, actor=actor)
        _append_governed(
            vault, project_id, "decision.associated", {"decision_id": "dec_exec"}, actor=actor
        )
        service = ProjectStateService(vault, task_service=tasks, decision_service=decisions)
        service.append_governance_evaluation(
            project_id, "dor", actor=actor, evidence_refs=["evi_charter"]
        )
        _append_governed(
            vault,
            project_id,
            "project.phase.changed",
            {"target_phase": "EXECUTION", "approval_ref": "dec_exec"},
            actor=actor,
            evidence_refs=["evi_charter"],
        )

        before = service.rebuild_project_state(project_id)
        snapshot = ProjectStateReducer().create_snapshot(before)

        # Mutate live federated overlay: complete task & create extra live decisions
        artifact = vault / "proof.txt"
        artifact.write_text("ok", encoding="utf-8")
        live_task = tasks.get_task(task_id)
        assert live_task is not None
        tasks.transition_task(
            task_id,
            "completed",
            actor="local",
            expected_revision=live_task.revision,
            completion_postcondition="verified",
            completion_artifact_refs=[artifact.name],
        )
        for idx, dec_slug in enumerate(extra_decisions):
            decisions.create_decision(
                decision_id=f"dec_extra_{idx}_{dec_slug}",
                task_id=task_id,
                title=dec_slug,
                requested_by="requester",
                allowed_actors=["operator"],
            )

        rebuilt = service.rebuild_project_state(project_id)
        restored = service.restore_snapshot_authoritative(snapshot)

        assert rebuilt.current_phase == before.current_phase
        assert rebuilt.phase_history == before.phase_history
        assert restored.current_phase == before.current_phase
        assert restored.phase_history == before.phase_history
        assert restored.tasks[task_id].state == "completed"
