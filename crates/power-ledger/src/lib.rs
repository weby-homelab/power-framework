//! Cryptographic append-only ledger and Phase-4 temporal authority core.

use std::num::NonZeroU64;

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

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

/// Canonical append-only ledger event (`power.project-event.v1`).
///
/// Nullable fields intentionally omit `skip_serializing_if` so explicit JSON
/// `null` keys match Python `ProjectEvent.model_dump()` byte-for-byte.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct ProjectEventContract {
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

#[cfg(test)]
mod tests {
    use super::{CanonicalEventType, ProjectEventContract};
    use serde_json::{Map, Value, json};
    use std::num::NonZeroU64;

    #[test]
    fn sample_event_validates_against_contract_schema() {
        let schema_str = include_str!("../../../contracts/ledger_event.schema.json");
        let schema_json: Value = serde_json::from_str(schema_str).expect("valid schema");
        let validator = jsonschema::validator_for(&schema_json).expect("compile schema");

        let mut payload = Map::new();
        payload.insert("content".to_owned(), json!("ok"));
        let event = ProjectEventContract {
            event_id: "evt_phase1_001".to_owned(),
            schema_version: "power.project-event.v1".to_owned(),
            project_id: "prj_phase1".to_owned(),
            sequence: NonZeroU64::new(1).expect("non-zero"),
            timestamp: "2026-12-06T00:00:00Z".to_owned(),
            actor: "agent:test".to_owned(),
            source: "cli".to_owned(),
            session_id: None,
            event_type: CanonicalEventType::ObservationRecorded,
            payload,
            payload_digest: "a".repeat(64),
            prev_event_hash: String::new(),
            event_hash: "b".repeat(64),
            artifact_refs: Vec::new(),
            evidence_refs: Vec::new(),
            correlation_id: None,
            causation_id: None,
            idempotency_key: None,
        };
        let instance = serde_json::to_value(&event).expect("serialize");
        assert!(validator.is_valid(&instance));

        // Reject sequence=0, unknown event_type, and non-object payload at Rust deserialize boundary
        let mut bad_seq = instance.clone();
        bad_seq["sequence"] = json!(0);
        assert!(serde_json::from_value::<ProjectEventContract>(bad_seq).is_err());

        let mut bad_type = instance.clone();
        bad_type["event_type"] = json!("shell.exec");
        assert!(serde_json::from_value::<ProjectEventContract>(bad_type).is_err());

        let mut bad_payload = instance;
        bad_payload["payload"] = json!(["not", "an", "object"]);
        assert!(serde_json::from_value::<ProjectEventContract>(bad_payload).is_err());
    }
}
