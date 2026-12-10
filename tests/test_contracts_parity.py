"""Cross-language contract schema parity tests for Phase 1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from power_knowledge.contracts import (
    BrokerAuditEvent,
    BrokerCapabilityProfile,
    BrokerExecRequest,
    BrokerExecResult,
    KnowledgeHealthParams,
    KnowledgeQueryParams,
    KnowledgeRpcError,
    KnowledgeRpcRequest,
    KnowledgeRpcResponse,
    LedgerEventContract,
)
from power_knowledge.vault_ops import audit_vault, plan_or_apply_heal
from pydantic import ValidationError

from power_framework.core.parser import validate_metadata
from power_framework.core.project_models import PROJECT_EVENT_TYPES

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = REPO_ROOT / "contracts"


@pytest.mark.parametrize("filename", ["note.md", "_index.md"])
@pytest.mark.parametrize(
    ("tags_line", "valid"),
    [
        ("", True),
        ("tags: []\n", True),
        ('tags: ["  ", framework]\n', True),
        ("tags: framework\n", False),
        ("tags: [42]\n", False),
        ("tags: null\n", False),
    ],
)
def test_native_and_transition_auditors_agree_on_okf_tag_shape(
    tmp_path: Path, filename: str, tags_line: str, valid: bool
) -> None:
    text = (
        "---\n"
        "type: System Guide\n"
        "title: Shared OKF fixture\n"
        "description: Minimal OKF metadata for both runtimes\n"
        "timestamp: 2026-12-10T00:00:00Z\n"
        f"{tags_line}"
        "---\n\nFixture body.\n"
    )
    (tmp_path / filename).write_text(text, encoding="utf-8")
    report = audit_vault(tmp_path)

    assert (validate_metadata(text) is not None) is valid
    assert {issue["kind"] for issue in report["issues"]} == (
        set() if valid else {"okf_invalid_tags"}
    )
    assert plan_or_apply_heal(tmp_path)["planned_count"] == 0


def _load_schema(name: str) -> dict[str, Any]:
    return json.loads((CONTRACTS_DIR / name).read_text(encoding="utf-8"))


def test_all_contract_schemas_are_valid_draft_2020_12() -> None:
    expected = {
        "ledger_event.schema.json",
        "broker_exec.schema.json",
        "knowledge_rpc.schema.json",
    }
    assert {p.name for p in CONTRACTS_DIR.glob("*.schema.json")} >= expected
    for name in expected:
        schema = _load_schema(name)
        jsonschema.Draft202012Validator.check_schema(schema)


def test_ledger_event_schema_matches_44_canonical_event_types_and_rejects_gaps() -> None:
    schema = _load_schema("ledger_event.schema.json")
    enum_types = set(schema["properties"]["event_type"]["enum"])
    assert enum_types == PROJECT_EVENT_TYPES
    assert len(enum_types) == 44

    valid_payload = {
        "event_id": "evt_contract_01",
        "schema_version": "power.project-event.v1",
        "project_id": "prj_contract",
        "sequence": 1,
        "timestamp": "2026-12-06T00:00:00Z",
        "actor": "agent:test",
        "source": "cli",
        "session_id": None,
        "event_type": "observation.recorded",
        "payload": {"content": "ok"},
        "payload_digest": "a" * 64,
        "prev_event_hash": "",
        "event_hash": "b" * 64,
        "artifact_refs": [],
        "evidence_refs": [],
        "correlation_id": None,
        "causation_id": None,
        "idempotency_key": None,
    }
    model = LedgerEventContract.model_validate(valid_payload)
    jsonschema.validate(instance=model.model_dump(), schema=schema)

    # Missing required nullable key must fail both schema and Pydantic
    missing_key = dict(valid_payload)
    del missing_key["session_id"]
    with pytest.raises(ValidationError):
        LedgerEventContract.model_validate(missing_key)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=missing_key, schema=schema)

    # Ref > 512 chars must fail both
    too_long_ref = {**valid_payload, "artifact_refs": ["x" * 513]}
    with pytest.raises(ValidationError):
        LedgerEventContract.model_validate(too_long_ref)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=too_long_ref, schema=schema)

    # Unknown event type must fail both
    bad_type = {**valid_payload, "event_type": "unknown.type"}
    with pytest.raises(ValidationError):
        LedgerEventContract.model_validate(bad_type)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad_type, schema=schema)


def test_broker_exec_contract_models_validate_and_reject_invalid() -> None:
    root_schema = _load_schema("broker_exec.schema.json")
    root_validator = jsonschema.Draft202012Validator(root_schema)

    with pytest.raises(jsonschema.ValidationError):
        root_validator.validate({})

    profile = BrokerCapabilityProfile(
        profile_id="readonly",
        allowed_commands=["/usr/bin/git"],
        allowed_read_roots=["/srv/vault"],
        allowed_write_roots=[],
        network_policy="deny",
        allowed_hosts=[],
        max_timeout_ms=5000,
        max_memory_bytes=67_108_864,
        max_pids=16,
    )
    root_validator.validate(profile.model_dump())

    req = BrokerExecRequest(
        request_id="req_1",
        actor="agent:test",
        capability_profile="readonly",
        command="/usr/bin/git",
        args=["status"],
        working_dir="/srv/vault",
        timeout_ms=5000,
        max_memory_bytes=67_108_864,
        max_pids=16,
        network_policy="deny",
        allowed_hosts=[],
        trace_id="0123456789abcdef0123456789abcdef",
    )
    root_validator.validate(req.model_dump())

    # Empty host string or missing args must be rejected
    with pytest.raises(ValidationError):
        BrokerExecRequest.model_validate({**req.model_dump(), "allowed_hosts": [""]})
    missing_args = req.model_dump()
    del missing_args["args"]
    with pytest.raises(ValidationError):
        BrokerExecRequest.model_validate(missing_args)

    res = BrokerExecResult(
        request_id="req_1",
        decision="allow",
        denial_reason=None,
        exit_code=0,
        timed_out=False,
        stdout_redacted="",
        stderr_redacted="",
        redactions_count=0,
        provenance_sha256="c" * 64,
        sandbox_backend="landlock+systemd-run",
        trace_id="0123456789abcdef0123456789abcdef",
    )
    root_validator.validate(res.model_dump())

    audit = BrokerAuditEvent(
        request_id="req_1",
        actor="agent:test",
        capability_profile="readonly",
        command="/usr/bin/git",
        decision="allow",
        denial_reason=None,
        exit_code=0,
        provenance_sha256="c" * 64,
        trace_id="0123456789abcdef0123456789abcdef",
        timestamp="2026-12-06T00:00:00Z",
    )
    root_validator.validate(audit.model_dump())


def test_knowledge_rpc_contract_models_validate_and_reject_mismatches() -> None:
    root_schema = _load_schema("knowledge_rpc.schema.json")
    root_validator = jsonschema.Draft202012Validator(root_schema)

    with pytest.raises(jsonschema.ValidationError):
        root_validator.validate({})

    req = KnowledgeRpcRequest(
        jsonrpc="2.0",
        id=1,
        method="knowledge.query",
        trace_id="0123456789abcdef0123456789abcdef",
        params=KnowledgeQueryParams(
            vault_root="/srv/vault",
            query="rust ledger",
            mode="lexical",
            limit=10,
            rerank=False,
        ),
    )
    root_validator.validate(req.model_dump())

    # Mismatched method + params must fail both Pydantic and JSON Schema
    mismatched = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "knowledge.query",
        "trace_id": "0123456789abcdef0123456789abcdef",
        "params": KnowledgeHealthParams(vault_root=None).model_dump(),
    }
    with pytest.raises(ValidationError):
        KnowledgeRpcRequest.model_validate(mismatched)
    with pytest.raises(jsonschema.ValidationError):
        root_validator.validate(mismatched)

    resp_ok = KnowledgeRpcResponse(
        id=1,
        trace_id="0123456789abcdef0123456789abcdef",
        result={"hits": []},
        error=None,
    )
    root_validator.validate(resp_ok.model_dump())

    resp_err = KnowledgeRpcResponse(
        id="req-2",
        trace_id="0123456789abcdef0123456789abcdef",
        result=None,
        error=KnowledgeRpcError(code=-32602, message="invalid", data=None),
    )
    root_validator.validate(resp_err.model_dump())

    # Both result and error non-null (or both null) must fail both
    for invalid_resp in (
        {
            "jsonrpc": "2.0",
            "id": 1,
            "trace_id": "0123456789abcdef0123456789abcdef",
            "result": {"hits": []},
            "error": {"code": -1, "message": "err", "data": None},
        },
        {
            "jsonrpc": "2.0",
            "id": 1,
            "trace_id": "0123456789abcdef0123456789abcdef",
            "result": None,
            "error": None,
        },
    ):
        with pytest.raises(ValidationError):
            KnowledgeRpcResponse.model_validate(invalid_resp)
        with pytest.raises(jsonschema.ValidationError):
            root_validator.validate(invalid_resp)
