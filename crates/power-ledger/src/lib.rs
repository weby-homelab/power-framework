//! Cryptographic append-only ledger and Phase-4 temporal authority core.
#![forbid(unsafe_code)]

pub mod canonical_json;
pub mod models;
pub mod phase4;
pub mod provenance;
pub mod store;

pub use canonical_json::{
    CommandFingerprintInput, canonical_json_bytes, canonical_json_dumps,
    compute_command_fingerprint, compute_event_hash, compute_payload_digest,
    generate_deterministic_event_id, sha256_hex,
};
pub use models::{
    AppendCommand, CanonicalEventType, LedgerError, LedgerVerificationResult, ProjectEvent,
    TrustedReplayReceipt, VerifiedReplayBatch,
};
pub use phase4::{
    DecisionAuthorityView, HistoricalGovernanceEvaluation, Phase4Error, PhaseTransitionRecord,
    ProjectPhase, ProjectState, TaskAuthorityView, apply_current_overlay,
    replay_historical_governance,
};
pub use provenance::{
    Authority, Contradiction, Freshness, PROVENANCE_SCHEMA_VERSION, ProvenanceError,
    ProvenanceRecord, ReviewState, Support, capture_bytes, verify_bytes,
};
pub use store::{SqliteLedgerStore, recover_torn_tail, verify_jsonl_files};

#[cfg(test)]
mod tests {
    use std::num::NonZeroU64;

    use serde_json::{Map, Value, json};

    use crate::{CanonicalEventType, ProjectEvent};

    #[test]
    fn sample_event_validates_against_contract_schema() {
        let schema_str = include_str!("../../../contracts/ledger_event.schema.json");
        let schema_json: Value = serde_json::from_str(schema_str).expect("valid schema");
        let validator = jsonschema::validator_for(&schema_json).expect("compile schema");

        let mut payload = Map::new();
        payload.insert("content".to_owned(), json!("ok"));
        let event = ProjectEvent {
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

        let mut bad_seq = instance.clone();
        bad_seq["sequence"] = json!(0);
        assert!(serde_json::from_value::<ProjectEvent>(bad_seq).is_err());

        let mut bad_type = instance.clone();
        bad_type["event_type"] = json!("shell.exec");
        assert!(serde_json::from_value::<ProjectEvent>(bad_type).is_err());

        let mut bad_payload = instance;
        bad_payload["payload"] = json!(["not", "an", "object"]);
        assert!(serde_json::from_value::<ProjectEvent>(bad_payload).is_err());
    }
}
