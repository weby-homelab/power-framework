"""Strict Pydantic v2 DTOs mirroring `contracts/*.schema.json`."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ID_PATTERN = r"^prj_[a-z0-9][a-z0-9_-]{2,63}$"
EVENT_ID_PATTERN = r"^evt_[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
TIMESTAMP_PATTERN = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)$"
)
HASH_PATTERN = r"^[0-9a-f]{64}$"
PREV_HASH_PATTERN = r"^([0-9a-f]{64})?$"
TRACE_ID_PATTERN = r"^[0-9a-f]{32}$"

RefStr = Annotated[str, Field(max_length=512)]
NonEmptyStr = Annotated[str, Field(min_length=1)]

SearchMode = Literal["lexical", "hybrid"]
NetworkPolicy = Literal["deny", "allowlist"]
BrokerDecision = Literal["allow", "deny"]
SandboxBackend = Literal[
    "landlock+systemd-run",
    "landlock+bwrap",
    "landlock+rlimit",
    "policy-denied",
]
KnowledgeRpcMethod = Literal[
    "knowledge.query",
    "knowledge.sync",
    "knowledge.audit",
    "knowledge.heal_plan",
    "knowledge.health",
]
CanonicalEventType = Literal[
    "project.created",
    "project.updated",
    "project.renamed",
    "project.relocated",
    "project.phase.proposed",
    "project.phase.changed",
    "project.archived",
    "project.reopened",
    "session.started",
    "session.ended",
    "task.association.requested",
    "task.associated",
    "task.disassociated",
    "task.association.failed",
    "task.lifecycle.observed",
    "decision.association.requested",
    "decision.associated",
    "decision.disassociated",
    "decision.association.failed",
    "decision.lifecycle.observed",
    "risk.opened",
    "risk.updated",
    "risk.closed",
    "assumption.created",
    "assumption.updated",
    "assumption.invalidated",
    "assumption.confirmed",
    "issue.opened",
    "issue.updated",
    "issue.resolved",
    "issue.closed",
    "dependency.created",
    "dependency.updated",
    "dependency.resolved",
    "raci.assigned",
    "raci.revoked",
    "dor.evaluated",
    "dod.evaluated",
    "gate.overridden",
    "artifact.created",
    "artifact.updated",
    "observation.recorded",
    "lesson.recorded",
    "evidence.attached",
]


class LedgerEventContract(BaseModel):
    """Contract model matching `contracts/ledger_event.schema.json`."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., pattern=EVENT_ID_PATTERN, max_length=132)
    schema_version: Literal["power.project-event.v1"] = "power.project-event.v1"
    project_id: str = Field(..., pattern=PROJECT_ID_PATTERN, max_length=68)
    sequence: int = Field(..., ge=1)
    timestamp: str = Field(..., pattern=TIMESTAMP_PATTERN)
    actor: str = Field(..., min_length=1, max_length=128)
    source: str = Field(..., min_length=1, max_length=64)
    session_id: str | None = Field(..., max_length=128)
    event_type: CanonicalEventType
    payload: dict[str, Any]
    payload_digest: str = Field(..., pattern=HASH_PATTERN)
    prev_event_hash: str = Field(..., pattern=PREV_HASH_PATTERN)
    event_hash: str = Field(..., pattern=HASH_PATTERN)
    artifact_refs: list[RefStr]
    evidence_refs: list[RefStr]
    correlation_id: str | None = Field(..., max_length=128)
    causation_id: str | None = Field(..., max_length=128)
    idempotency_key: str | None = Field(..., max_length=128)


class BrokerCapabilityProfile(BaseModel):
    """Contract model matching `contracts/broker_exec.schema.json#/$defs/BrokerCapabilityProfile`."""

    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field(..., min_length=1, max_length=64)
    allowed_commands: list[NonEmptyStr]
    allowed_read_roots: list[NonEmptyStr]
    allowed_write_roots: list[NonEmptyStr]
    network_policy: NetworkPolicy
    allowed_hosts: list[NonEmptyStr]
    max_timeout_ms: int = Field(..., ge=100, le=600_000)
    max_memory_bytes: int = Field(..., ge=1_048_576)
    max_pids: int = Field(..., ge=1, le=4096)


class BrokerExecRequest(BaseModel):
    """Contract model matching `contracts/broker_exec.schema.json#/$defs/BrokerExecRequest`."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=128)
    actor: str = Field(..., min_length=1, max_length=128)
    capability_profile: str = Field(..., min_length=1, max_length=64)
    command: str = Field(..., min_length=1, max_length=512)
    args: list[str]
    working_dir: str = Field(..., min_length=1)
    timeout_ms: int = Field(..., ge=100, le=600_000)
    max_memory_bytes: int = Field(..., ge=1_048_576)
    max_pids: int = Field(..., ge=1, le=4096)
    network_policy: NetworkPolicy
    allowed_hosts: list[NonEmptyStr]
    trace_id: str = Field(..., pattern=TRACE_ID_PATTERN)


class BrokerExecResult(BaseModel):
    """Contract model matching `contracts/broker_exec.schema.json#/$defs/BrokerExecResult`."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=128)
    decision: BrokerDecision
    denial_reason: str | None
    exit_code: int | None
    timed_out: bool
    stdout_redacted: str
    stderr_redacted: str
    redactions_count: int = Field(..., ge=0)
    provenance_sha256: str = Field(..., pattern=HASH_PATTERN)
    sandbox_backend: SandboxBackend
    trace_id: str = Field(..., pattern=TRACE_ID_PATTERN)


class BrokerAuditEvent(BaseModel):
    """Contract model matching `contracts/broker_exec.schema.json#/$defs/BrokerAuditEvent`."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=128)
    actor: str = Field(..., min_length=1, max_length=128)
    capability_profile: str = Field(..., min_length=1, max_length=64)
    command: str = Field(..., min_length=1)
    decision: BrokerDecision
    denial_reason: str | None
    exit_code: int | None
    provenance_sha256: str = Field(..., pattern=HASH_PATTERN)
    trace_id: str = Field(..., pattern=TRACE_ID_PATTERN)
    timestamp: str = Field(..., pattern=TIMESTAMP_PATTERN)


class KnowledgeQueryParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vault_root: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1, max_length=2048)
    mode: SearchMode
    limit: int = Field(..., ge=1, le=100)
    rerank: bool


class KnowledgeSyncParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vault_root: str = Field(..., min_length=1)
    full_rebuild: bool
    with_embeddings: bool


class KnowledgeAuditParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vault_root: str = Field(..., min_length=1)
    include_rot: bool


class KnowledgeHealPlanParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vault_root: str = Field(..., min_length=1)
    apply: bool


class KnowledgeHealthParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    vault_root: str | None


KnowledgeRpcParams = (
    KnowledgeQueryParams
    | KnowledgeSyncParams
    | KnowledgeAuditParams
    | KnowledgeHealPlanParams
    | KnowledgeHealthParams
)

_METHOD_PARAM_TYPES: dict[str, type[BaseModel]] = {
    "knowledge.query": KnowledgeQueryParams,
    "knowledge.sync": KnowledgeSyncParams,
    "knowledge.audit": KnowledgeAuditParams,
    "knowledge.heal_plan": KnowledgeHealPlanParams,
    "knowledge.health": KnowledgeHealthParams,
}


class KnowledgeRpcRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    jsonrpc: Literal["2.0"]
    id: str | int
    method: KnowledgeRpcMethod
    trace_id: str = Field(..., pattern=TRACE_ID_PATTERN)
    params: KnowledgeRpcParams

    @model_validator(mode="after")
    def validate_method_params_pairing(self) -> KnowledgeRpcRequest:
        expected_cls = _METHOD_PARAM_TYPES[self.method]
        if not isinstance(self.params, expected_cls):
            raise ValueError(
                f"Method '{self.method}' requires params of type {expected_cls.__name__}"
            )
        return self


class KnowledgeRpcError(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    code: int
    message: str = Field(..., min_length=1)
    data: dict[str, Any] | None


class KnowledgeRpcResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    jsonrpc: Literal["2.0"] = "2.0"
    id: str | int
    trace_id: str = Field(..., pattern=TRACE_ID_PATTERN)
    result: dict[str, Any] | None
    error: KnowledgeRpcError | None

    @model_validator(mode="after")
    def validate_exclusive_result_or_error(self) -> KnowledgeRpcResponse:
        if (self.result is None) == (self.error is None):
            raise ValueError("KnowledgeRpcResponse requires exactly one of 'result' or 'error'")
        return self
