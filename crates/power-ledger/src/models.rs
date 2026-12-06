//! Domain models, strict schema validators, and error types for `power-ledger`.

use std::num::NonZeroU64;
use std::str::FromStr as _;
use std::sync::LazyLock;

use jiff::Timestamp;

use regex::Regex;
use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use thiserror::Error;

pub const PROJECT_SCHEMA_VERSION: &str = "power.project-event.v1";

static PROJECT_ID_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^prj_[a-z0-9][a-z0-9_-]{2,63}$").expect("valid regex"));
static EVENT_ID_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^evt_[A-Za-z0-9][A-Za-z0-9._-]{0,127}$").expect("valid regex"));
static TIMESTAMP_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|\+00:00)$")
        .expect("valid regex")
});
static HASH_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[0-9a-f]{64}$").expect("valid regex"));
static PREV_HASH_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^([0-9a-f]{64})?$").expect("valid regex"));

#[derive(Debug, Error)]
pub enum LedgerError {
    #[error("NaN and Infinity values are strictly forbidden in canonical JSON")]
    NonFiniteFloat,
    #[error("validation error: {0}")]
    Validation(String),
    #[error("permission denied: {0}")]
    PermissionDenied(String),
    #[error("idempotency conflict: {0}")]
    IdempotencyConflict(String),
    #[error("optimistic concurrency head mismatch: {0}")]
    HeadMismatch(String),
    #[error("ledger integrity verification failed: {0}")]
    Integrity(String),
    #[error("serialization error: {0}")]
    Serialization(String),
    #[error("sqlite storage error: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("io error: {0}")]
    Io(#[from] std::io::Error),
}

/// All 44 canonical `ProjectEvent` types from `contracts/ledger_event.schema.json`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, JsonSchema)]
pub enum CanonicalEventType {
    #[serde(rename = "project.created")]
    ProjectCreated,
    #[serde(rename = "project.updated")]
    ProjectUpdated,
    #[serde(rename = "project.renamed")]
    ProjectRenamed,
    #[serde(rename = "project.relocated")]
    ProjectRelocated,
    #[serde(rename = "project.phase.proposed")]
    ProjectPhaseProposed,
    #[serde(rename = "project.phase.changed")]
    ProjectPhaseChanged,
    #[serde(rename = "project.archived")]
    ProjectArchived,
    #[serde(rename = "project.reopened")]
    ProjectReopened,
    #[serde(rename = "session.started")]
    SessionStarted,
    #[serde(rename = "session.ended")]
    SessionEnded,
    #[serde(rename = "task.association.requested")]
    TaskAssociationRequested,
    #[serde(rename = "task.associated")]
    TaskAssociated,
    #[serde(rename = "task.disassociated")]
    TaskDisassociated,
    #[serde(rename = "task.association.failed")]
    TaskAssociationFailed,
    #[serde(rename = "task.lifecycle.observed")]
    TaskLifecycleObserved,
    #[serde(rename = "decision.association.requested")]
    DecisionAssociationRequested,
    #[serde(rename = "decision.associated")]
    DecisionAssociated,
    #[serde(rename = "decision.disassociated")]
    DecisionDisassociated,
    #[serde(rename = "decision.association.failed")]
    DecisionAssociationFailed,
    #[serde(rename = "decision.lifecycle.observed")]
    DecisionLifecycleObserved,
    #[serde(rename = "risk.opened")]
    RiskOpened,
    #[serde(rename = "risk.updated")]
    RiskUpdated,
    #[serde(rename = "risk.closed")]
    RiskClosed,
    #[serde(rename = "assumption.created")]
    AssumptionCreated,
    #[serde(rename = "assumption.updated")]
    AssumptionUpdated,
    #[serde(rename = "assumption.invalidated")]
    AssumptionInvalidated,
    #[serde(rename = "assumption.confirmed")]
    AssumptionConfirmed,
    #[serde(rename = "issue.opened")]
    IssueOpened,
    #[serde(rename = "issue.updated")]
    IssueUpdated,
    #[serde(rename = "issue.resolved")]
    IssueResolved,
    #[serde(rename = "issue.closed")]
    IssueClosed,
    #[serde(rename = "dependency.created")]
    DependencyCreated,
    #[serde(rename = "dependency.updated")]
    DependencyUpdated,
    #[serde(rename = "dependency.resolved")]
    DependencyResolved,
    #[serde(rename = "raci.assigned")]
    RaciAssigned,
    #[serde(rename = "raci.revoked")]
    RaciRevoked,
    #[serde(rename = "dor.evaluated")]
    DorEvaluated,
    #[serde(rename = "dod.evaluated")]
    DodEvaluated,
    #[serde(rename = "gate.overridden")]
    GateOverridden,
    #[serde(rename = "artifact.created")]
    ArtifactCreated,
    #[serde(rename = "artifact.updated")]
    ArtifactUpdated,
    #[serde(rename = "observation.recorded")]
    ObservationRecorded,
    #[serde(rename = "lesson.recorded")]
    LessonRecorded,
    #[serde(rename = "evidence.attached")]
    EvidenceAttached,
}

impl CanonicalEventType {
    /// Canonical wire string for this event type.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ProjectCreated => "project.created",
            Self::ProjectUpdated => "project.updated",
            Self::ProjectRenamed => "project.renamed",
            Self::ProjectRelocated => "project.relocated",
            Self::ProjectPhaseProposed => "project.phase.proposed",
            Self::ProjectPhaseChanged => "project.phase.changed",
            Self::ProjectArchived => "project.archived",
            Self::ProjectReopened => "project.reopened",
            Self::SessionStarted => "session.started",
            Self::SessionEnded => "session.ended",
            Self::TaskAssociationRequested => "task.association.requested",
            Self::TaskAssociated => "task.associated",
            Self::TaskDisassociated => "task.disassociated",
            Self::TaskAssociationFailed => "task.association.failed",
            Self::TaskLifecycleObserved => "task.lifecycle.observed",
            Self::DecisionAssociationRequested => "decision.association.requested",
            Self::DecisionAssociated => "decision.associated",
            Self::DecisionDisassociated => "decision.disassociated",
            Self::DecisionAssociationFailed => "decision.association.failed",
            Self::DecisionLifecycleObserved => "decision.lifecycle.observed",
            Self::RiskOpened => "risk.opened",
            Self::RiskUpdated => "risk.updated",
            Self::RiskClosed => "risk.closed",
            Self::AssumptionCreated => "assumption.created",
            Self::AssumptionUpdated => "assumption.updated",
            Self::AssumptionInvalidated => "assumption.invalidated",
            Self::AssumptionConfirmed => "assumption.confirmed",
            Self::IssueOpened => "issue.opened",
            Self::IssueUpdated => "issue.updated",
            Self::IssueResolved => "issue.resolved",
            Self::IssueClosed => "issue.closed",
            Self::DependencyCreated => "dependency.created",
            Self::DependencyUpdated => "dependency.updated",
            Self::DependencyResolved => "dependency.resolved",
            Self::RaciAssigned => "raci.assigned",
            Self::RaciRevoked => "raci.revoked",
            Self::DorEvaluated => "dor.evaluated",
            Self::DodEvaluated => "dod.evaluated",
            Self::GateOverridden => "gate.overridden",
            Self::ArtifactCreated => "artifact.created",
            Self::ArtifactUpdated => "artifact.updated",
            Self::ObservationRecorded => "observation.recorded",
            Self::LessonRecorded => "lesson.recorded",
            Self::EvidenceAttached => "evidence.attached",
        }
    }

    /// Whether this event type carries PSE governance authority (`_append_governed` only).
    #[must_use]
    pub const fn is_governance(self) -> bool {
        matches!(
            self,
            Self::ProjectCreated
                | Self::ProjectUpdated
                | Self::ProjectPhaseChanged
                | Self::ProjectReopened
                | Self::RaciAssigned
                | Self::RaciRevoked
                | Self::EvidenceAttached
                | Self::ArtifactCreated
                | Self::ArtifactUpdated
                | Self::TaskAssociated
                | Self::TaskDisassociated
                | Self::DecisionAssociated
                | Self::DecisionDisassociated
                | Self::DorEvaluated
                | Self::DodEvaluated
                | Self::GateOverridden
        )
    }

    /// Whether this event type is an observation signal (`task.lifecycle.observed` / `decision.lifecycle.observed`).
    #[must_use]
    pub const fn is_observation(self) -> bool {
        matches!(
            self,
            Self::TaskLifecycleObserved | Self::DecisionLifecycleObserved
        )
    }

    /// Whether this event type is a cross-subsystem saga event.
    #[must_use]
    pub const fn is_saga(self) -> bool {
        matches!(
            self,
            Self::TaskAssociationRequested
                | Self::TaskAssociated
                | Self::TaskDisassociated
                | Self::TaskAssociationFailed
                | Self::DecisionAssociationRequested
                | Self::DecisionAssociated
                | Self::DecisionDisassociated
                | Self::DecisionAssociationFailed
        )
    }
}

pub fn validate_project_id(project_id: &str) -> Result<(), LedgerError> {
    if project_id.contains("..") || project_id.contains('/') || project_id.contains('\\') {
        return Err(LedgerError::Validation(format!(
            "Path traversal characters forbidden in project_id: {project_id}"
        )));
    }
    if !PROJECT_ID_RE.is_match(project_id) {
        return Err(LedgerError::Validation(format!(
            "Invalid project_id format: {project_id}"
        )));
    }
    Ok(())
}

pub fn validate_event_id(event_id: &str) -> Result<(), LedgerError> {
    if !EVENT_ID_RE.is_match(event_id) {
        return Err(LedgerError::Validation(format!(
            "Invalid event_id format: {event_id}"
        )));
    }
    Ok(())
}

pub fn validate_timestamp(ts: &str) -> Result<(), LedgerError> {
    if !TIMESTAMP_RE.is_match(ts) || Timestamp::from_str(ts).is_err() {
        return Err(LedgerError::Validation(format!(
            "Invalid UTC timestamp format: {ts}"
        )));
    }
    Ok(())
}

/// Canonical append-only ledger event (`power.project-event.v1`).
///
/// Nullable fields intentionally omit `skip_serializing_if` so explicit JSON
/// `null` keys match Python `ProjectEvent.model_dump()` byte-for-byte.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ProjectEvent {
    pub event_id: String,
    pub schema_version: String,
    pub project_id: String,
    pub sequence: NonZeroU64,
    pub timestamp: String,
    pub actor: String,
    pub source: String,
    pub session_id: Option<String>,
    pub event_type: CanonicalEventType,
    pub payload: Map<String, Value>,
    pub payload_digest: String,
    pub prev_event_hash: String,
    pub event_hash: String,
    pub artifact_refs: Vec<String>,
    pub evidence_refs: Vec<String>,
    pub correlation_id: Option<String>,
    pub causation_id: Option<String>,
    pub idempotency_key: Option<String>,
}

impl ProjectEvent {
    /// Validate schema field bounds and regex patterns fail-closed.
    pub fn validate_schema(&self) -> Result<(), LedgerError> {
        validate_event_id(&self.event_id)?;
        if self.schema_version != PROJECT_SCHEMA_VERSION {
            return Err(LedgerError::Validation(format!(
                "Invalid schema_version: {}",
                self.schema_version
            )));
        }
        validate_project_id(&self.project_id)?;
        validate_timestamp(&self.timestamp)?;
        if self.actor.is_empty() || self.actor.len() > 128 {
            return Err(LedgerError::Validation("invalid actor length".to_owned()));
        }
        if self.source.is_empty() || self.source.len() > 64 {
            return Err(LedgerError::Validation("invalid source length".to_owned()));
        }
        if !HASH_RE.is_match(&self.payload_digest) {
            return Err(LedgerError::Validation(
                "invalid payload_digest hex".to_owned(),
            ));
        }
        if !PREV_HASH_RE.is_match(&self.prev_event_hash) {
            return Err(LedgerError::Validation(
                "invalid prev_event_hash hex".to_owned(),
            ));
        }
        if !HASH_RE.is_match(&self.event_hash) {
            return Err(LedgerError::Validation("invalid event_hash hex".to_owned()));
        }
        for r in self.artifact_refs.iter().chain(self.evidence_refs.iter()) {
            if r.len() > 512 {
                return Err(LedgerError::Validation(
                    "artifact/evidence ref exceeds 512 chars".to_owned(),
                ));
            }
        }
        Ok(())
    }
}

/// Client command to append a new event (`sequence` and hashes assigned by store).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AppendCommand {
    pub project_id: String,
    pub event_type: CanonicalEventType,
    pub payload: Map<String, Value>,
    pub actor: String,
    pub source: String,
    pub session_id: Option<String>,
    pub artifact_refs: Vec<String>,
    pub evidence_refs: Vec<String>,
    pub correlation_id: Option<String>,
    pub causation_id: Option<String>,
    pub idempotency_key: Option<String>,
    pub event_id: Option<String>,
    pub timestamp: Option<String>,
}

impl AppendCommand {
    pub fn validate_and_normalize(&mut self) -> Result<(), LedgerError> {
        validate_project_id(&self.project_id)?;
        if self.actor.is_empty() || self.actor.len() > 128 {
            return Err(LedgerError::Validation("invalid actor length".to_owned()));
        }
        if self.source.is_empty() || self.source.len() > 64 {
            return Err(LedgerError::Validation("invalid source length".to_owned()));
        }
        if let Some(ref eid) = self.event_id {
            validate_event_id(eid)?;
        }
        if let Some(ref ts) = self.timestamp {
            validate_timestamp(ts)?;
        }
        for r in self.artifact_refs.iter().chain(self.evidence_refs.iter()) {
            if r.len() > 512 {
                return Err(LedgerError::Validation(
                    "artifact/evidence ref exceeds 512 chars".to_owned(),
                ));
            }
        }
        normalize_saga_payload(
            self.event_type,
            &self.project_id,
            self.correlation_id.as_deref(),
            self.idempotency_key.as_deref(),
            &mut self.payload,
        )?;
        Ok(())
    }
}

fn normalize_saga_payload(
    event_type: CanonicalEventType,
    project_id: &str,
    correlation_id: Option<&str>,
    idempotency_key: Option<&str>,
    payload: &mut Map<String, Value>,
) -> Result<(), LedgerError> {
    if !matches!(
        event_type,
        CanonicalEventType::TaskAssociationRequested
            | CanonicalEventType::TaskAssociated
            | CanonicalEventType::TaskAssociationFailed
            | CanonicalEventType::DecisionAssociationRequested
            | CanonicalEventType::DecisionAssociated
            | CanonicalEventType::DecisionAssociationFailed
    ) {
        return Ok(());
    }
    if payload.is_empty() {
        return Err(LedgerError::Validation(format!(
            "Saga event '{}' requires non-empty payload",
            event_type.as_str()
        )));
    }
    payload
        .entry("project_id".to_owned())
        .or_insert_with(|| Value::String(project_id.to_owned()));
    if let Some(cid) = correlation_id {
        payload
            .entry("correlation_id".to_owned())
            .or_insert_with(|| Value::String(cid.to_owned()));
    } else {
        payload
            .entry("correlation_id".to_owned())
            .or_insert(Value::Null);
    }
    if let Some(ik) = idempotency_key {
        payload
            .entry("idempotency_key".to_owned())
            .or_insert_with(|| Value::String(ik.to_owned()));
    } else {
        payload
            .entry("idempotency_key".to_owned())
            .or_insert(Value::Null);
    }

    let is_task = matches!(
        event_type,
        CanonicalEventType::TaskAssociationRequested
            | CanonicalEventType::TaskAssociated
            | CanonicalEventType::TaskAssociationFailed
    );
    if is_task {
        let tid = payload
            .get("task_id")
            .and_then(Value::as_str)
            .ok_or_else(|| LedgerError::Validation("saga payload missing task_id".to_owned()))?;
        if tid.is_empty() || tid.len() > 128 {
            return Err(LedgerError::Validation("invalid task_id".to_owned()));
        }
        payload
            .entry("relation".to_owned())
            .or_insert_with(|| Value::String("contributes_to".to_owned()));
    } else {
        let did = payload
            .get("decision_id")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                LedgerError::Validation("saga payload missing decision_id".to_owned())
            })?;
        if did.is_empty() || did.len() > 128 {
            return Err(LedgerError::Validation("invalid decision_id".to_owned()));
        }
        payload
            .entry("relation".to_owned())
            .or_insert_with(|| Value::String("governs".to_owned()));
    }

    if matches!(
        event_type,
        CanonicalEventType::TaskAssociationRequested
            | CanonicalEventType::DecisionAssociationRequested
    ) {
        payload
            .entry("attempt".to_owned())
            .or_insert_with(|| Value::from(1));
        payload
            .entry("max_attempts".to_owned())
            .or_insert_with(|| Value::from(3));
    }
    if matches!(
        event_type,
        CanonicalEventType::TaskAssociationFailed | CanonicalEventType::DecisionAssociationFailed
    ) {
        let reason = payload
            .get("reason")
            .and_then(Value::as_str)
            .ok_or_else(|| {
                LedgerError::Validation("saga failed payload missing reason".to_owned())
            })?;
        if reason.is_empty() || reason.len() > 512 {
            return Err(LedgerError::Validation("invalid failure reason".to_owned()));
        }
    }
    Ok(())
}

/// Cryptographic and schema verification outcome for a project stream.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LedgerVerificationResult {
    pub valid: bool,
    pub event_count: u64,
    pub last_sequence: u64,
    pub last_event_hash: String,
    pub errors: Vec<String>,
}

/// Audit record for a replay verified against the canonical ledger.
///
/// NOTE: `TrustedReplayReceipt` is audit evidence only, never a bearer credential.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TrustedReplayReceipt {
    pub project_id: String,
    pub ledger_path: String,
    pub from_sequence: u64,
    pub to_sequence: u64,
    pub event_count: u64,
    pub head_event_hash: String,
    pub verified: bool,
    pub replayed_at: String,
}

/// Verified replay batch returned by the canonical store.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VerifiedReplayBatch {
    pub receipt: TrustedReplayReceipt,
    pub events: Vec<ProjectEvent>,
}
