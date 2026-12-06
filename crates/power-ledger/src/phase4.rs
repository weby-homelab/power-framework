//! Phase-4 temporal authority replay and live federated overlay projection.
//!
//! Enforces strict separation between:
//! 1. Historical governance replay (from canonical sequence-bound ledger events only).
//! 2. Live federated overlay (`TaskStore` / `DecisionService` projections applied *after*
//!    historical replay without ever rewriting `phase_history` or prior transition legality).

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use thiserror::Error;

use crate::canonical_json::{
    canonical_json_bytes, compute_event_hash, compute_payload_digest, sha256_hex,
};
use crate::models::{CanonicalEventType, ProjectEvent};

pub const STATE_SCHEMA_VERSION: &str = "power.project-state.v1";
pub const GOVERNANCE_RULES_VERSION: &str = "1.0.0";
pub const RULES_DIGEST: &str = "35e6b3c6af6744870ab0cb8555b29816d0d10442b0aff71dab4acc13265a9a2b";

#[derive(Debug, Error)]
pub enum Phase4Error {
    #[error("Illegal phase transition: {0}")]
    IllegalTransition(String),
    #[error("State engine integrity error: {0}")]
    Integrity(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum ProjectPhase {
    Discovery,
    Planning,
    Execution,
    Monitoring,
    Closing,
    Closed,
}

impl ProjectPhase {
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Discovery => "DISCOVERY",
            Self::Planning => "PLANNING",
            Self::Execution => "EXECUTION",
            Self::Monitoring => "MONITORING",
            Self::Closing => "CLOSING",
            Self::Closed => "CLOSED",
        }
    }

    pub fn parse(raw: &str) -> Result<Self, Phase4Error> {
        match raw.trim().to_ascii_uppercase().as_str() {
            "DISCOVERY" => Ok(Self::Discovery),
            "PLANNING" => Ok(Self::Planning),
            "EXECUTION" => Ok(Self::Execution),
            "MONITORING" => Ok(Self::Monitoring),
            "CLOSING" => Ok(Self::Closing),
            "CLOSED" => Ok(Self::Closed),
            _ => Err(Phase4Error::IllegalTransition(format!(
                "Unknown project phase '{raw}'"
            ))),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseTransitionRecord {
    pub from_phase: ProjectPhase,
    pub to_phase: ProjectPhase,
    pub name: String,
    pub timestamp: String,
    pub actor: String,
    pub event_id: String,
    pub is_rollback: bool,
    pub reason: Option<String>,
    pub gate: Option<String>,
    pub evidence_refs: Vec<String>,
    pub approval_refs: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TaskAuthorityView {
    pub task_id: String,
    pub state: String,
    pub revision: u64,
    pub digest: String,
    pub source_identity: String,
    #[serde(default)]
    pub dependencies: Vec<String>,
    #[serde(default)]
    pub open_gates: Vec<String>,
    #[serde(default)]
    pub receipt_ids: Vec<String>,
}

impl TaskAuthorityView {
    pub fn compute_digest(&self) -> Result<String, Phase4Error> {
        let mut deps = self.dependencies.clone();
        deps.sort();
        let mut gates = self.open_gates.clone();
        gates.sort();
        let mut receipts = self.receipt_ids.clone();
        receipts.sort();

        let mut map = Map::new();
        map.insert(
            "dependencies".to_owned(),
            Value::Array(deps.into_iter().map(Value::String).collect()),
        );
        map.insert(
            "open_gates".to_owned(),
            Value::Array(gates.into_iter().map(Value::String).collect()),
        );
        map.insert(
            "receipt_ids".to_owned(),
            Value::Array(receipts.into_iter().map(Value::String).collect()),
        );
        map.insert("revision".to_owned(), Value::from(self.revision));
        map.insert("state".to_owned(), Value::String(self.state.clone()));
        map.insert("task_id".to_owned(), Value::String(self.task_id.clone()));

        let bytes = canonical_json_bytes(&Value::Object(map))
            .map_err(|e| Phase4Error::Integrity(e.to_string()))?;
        Ok(sha256_hex(&bytes))
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DecisionAuthorityView {
    pub decision_id: String,
    pub status: String,
    #[serde(default)]
    pub task_id: Option<String>,
    #[serde(default = "default_one")]
    pub task_revision: u64,
    #[serde(default = "default_one")]
    pub revision: u64,
    pub digest: String,
    pub source_identity: String,
    #[serde(default)]
    pub receipt_id: Option<String>,
}

const fn default_one() -> u64 {
    1
}

impl DecisionAuthorityView {
    pub fn compute_digest(&self) -> Result<String, Phase4Error> {
        let mut map = Map::new();
        map.insert(
            "decision_id".to_owned(),
            Value::String(self.decision_id.clone()),
        );
        map.insert(
            "receipt_id".to_owned(),
            Value::String(self.receipt_id.clone().unwrap_or_default()),
        );
        map.insert("revision".to_owned(), Value::from(self.revision));
        map.insert("status".to_owned(), Value::String(self.status.clone()));
        map.insert(
            "task_id".to_owned(),
            Value::String(self.task_id.clone().unwrap_or_default()),
        );
        map.insert("task_revision".to_owned(), Value::from(self.task_revision));

        let bytes = canonical_json_bytes(&Value::Object(map))
            .map_err(|e| Phase4Error::Integrity(e.to_string()))?;
        Ok(sha256_hex(&bytes))
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HistoricalGovernanceEvaluation {
    pub evaluation_type: String,
    pub result: String,
    pub evaluated_from_phase: ProjectPhase,
    pub evaluated_phase: ProjectPhase,
    pub evaluation_event_id: String,
    #[serde(default)]
    pub task_views: Vec<TaskAuthorityView>,
    #[serde(default)]
    pub decision_views: Vec<DecisionAuthorityView>,
    #[serde(default)]
    pub approved_decision_ids: Vec<String>,
    #[serde(default)]
    pub verified_task_receipts: Vec<String>,
    #[serde(default)]
    pub required_evidence_refs: Vec<String>,
    #[serde(default)]
    pub accountable_actor: Option<String>,
    pub rules_version: String,
    pub rules_digest: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProjectState {
    pub project_id: String,
    pub current_phase: ProjectPhase,
    pub owner: Option<String>,
    pub phase_history: Vec<PhaseTransitionRecord>,
    pub raci: BTreeMap<String, BTreeSet<String>>,
    pub attached_evidence: BTreeSet<String>,
    pub evidence_kinds: BTreeMap<String, String>,
    pub overridden_gates: BTreeSet<String>,
    pub tasks: BTreeMap<String, TaskAuthorityView>,
    pub decisions: BTreeMap<String, DecisionAuthorityView>,
    pub historical_gate_evaluations: BTreeMap<String, u64>,
    pub historical_gate_origins: BTreeMap<String, String>,
    pub historical_approved_decisions: BTreeMap<String, u64>,
    pub historical_task_receipts: BTreeMap<String, u64>,
    pub historical_evaluations: Vec<String>,
    pub last_event_sequence: u64,
    pub last_event_hash: String,
    pub state_revision: String,
}

impl ProjectState {
    #[must_use]
    pub fn new(project_id: &str) -> Self {
        Self {
            project_id: project_id.to_owned(),
            current_phase: ProjectPhase::Discovery,
            owner: None,
            phase_history: Vec::new(),
            raci: BTreeMap::new(),
            attached_evidence: BTreeSet::new(),
            evidence_kinds: BTreeMap::new(),
            overridden_gates: BTreeSet::new(),
            tasks: BTreeMap::new(),
            decisions: BTreeMap::new(),
            historical_gate_evaluations: BTreeMap::new(),
            historical_gate_origins: BTreeMap::new(),
            historical_approved_decisions: BTreeMap::new(),
            historical_task_receipts: BTreeMap::new(),
            historical_evaluations: Vec::new(),
            last_event_sequence: 0,
            last_event_hash: String::new(),
            state_revision: "0".repeat(64),
        }
    }

    pub fn recompute_revision(&mut self) -> Result<(), Phase4Error> {
        let mut val =
            serde_json::to_value(&*self).map_err(|e| Phase4Error::Integrity(e.to_string()))?;
        if let Value::Object(ref mut map) = val {
            map.remove("state_revision");
        }
        let bytes =
            canonical_json_bytes(&val).map_err(|e| Phase4Error::Integrity(e.to_string()))?;
        self.state_revision = sha256_hex(&bytes);
        Ok(())
    }
}

#[derive(Clone, Copy)]
struct TransitionSpec {
    name: &'static str,
    preconditions: &'static [&'static str],
    required_gate: Option<&'static str>,
    approval_required: bool,
    evidence_required: bool,
    is_rollback: bool,
}

const fn spec(
    name: &'static str,
    preconditions: &'static [&'static str],
    required_gate: Option<&'static str>,
    approval_required: bool,
    evidence_required: bool,
    is_rollback: bool,
) -> TransitionSpec {
    TransitionSpec {
        name,
        preconditions,
        required_gate,
        approval_required,
        evidence_required,
        is_rollback,
    }
}

const LEGAL_TRANSITIONS: &[(ProjectPhase, ProjectPhase, TransitionSpec)] = {
    use ProjectPhase::{Closed, Closing, Discovery, Execution, Monitoring, Planning};
    &[
        (
            Discovery,
            Planning,
            spec(
                "advance_to_planning",
                &["charter_present", "owner_assigned"],
                Some("dor_discovery_to_planning"),
                false,
                true,
                false,
            ),
        ),
        (
            Discovery,
            Closed,
            spec(
                "cancel_during_discovery",
                &["cancellation_reason_provided"],
                None,
                true,
                true,
                false,
            ),
        ),
        (
            Planning,
            Execution,
            spec(
                "start_execution",
                &[
                    "dor_passed_or_overridden",
                    "raci_accountable_assigned",
                    "initial_tasks_registered",
                ],
                Some("dor_planning_to_execution"),
                true,
                true,
                false,
            ),
        ),
        (
            Planning,
            Discovery,
            spec(
                "revert_to_discovery",
                &["reversion_justification_recorded"],
                None,
                true,
                true,
                true,
            ),
        ),
        (
            Planning,
            Closed,
            spec(
                "cancel_during_planning",
                &["cancellation_reason_provided"],
                None,
                true,
                true,
                false,
            ),
        ),
        (
            Execution,
            Monitoring,
            spec("enter_monitoring", &[], None, false, false, false),
        ),
        (
            Execution,
            Planning,
            spec(
                "replanning_from_execution",
                &["replanning_justification_recorded"],
                None,
                true,
                true,
                true,
            ),
        ),
        (
            Execution,
            Closing,
            spec(
                "begin_closing",
                &["all_tasks_terminal", "no_blocking_issues"],
                Some("dod_execution_to_closing"),
                false,
                true,
                false,
            ),
        ),
        (
            Execution,
            Closed,
            spec(
                "abort_execution",
                &["termination_reason_recorded"],
                None,
                true,
                true,
                false,
            ),
        ),
        (
            Monitoring,
            Execution,
            spec("resume_active_execution", &[], None, false, false, false),
        ),
        (
            Monitoring,
            Planning,
            spec(
                "replanning_from_monitoring",
                &["replanning_justification_recorded"],
                None,
                true,
                true,
                true,
            ),
        ),
        (
            Monitoring,
            Closing,
            spec(
                "conclude_from_monitoring",
                &["all_tasks_terminal", "no_blocking_issues"],
                Some("dod_execution_to_closing"),
                false,
                true,
                false,
            ),
        ),
        (
            Monitoring,
            Closed,
            spec(
                "terminate_from_monitoring",
                &["termination_reason_recorded"],
                None,
                true,
                true,
                false,
            ),
        ),
        (
            Closing,
            Execution,
            spec(
                "reject_closing_to_execution",
                &["closing_failure_reason_recorded"],
                None,
                false,
                true,
                true,
            ),
        ),
        (
            Closing,
            Closed,
            spec(
                "finalize_close",
                &[
                    "dod_passed_or_overridden",
                    "all_tasks_terminal",
                    "all_decisions_resolved",
                    "all_issues_resolved_or_waived",
                ],
                Some("dod_final_closing"),
                true,
                true,
                false,
            ),
        ),
        (
            Closed,
            Planning,
            spec(
                "reopen_to_planning",
                &["reopen_justification_recorded", "accountable_approval"],
                None,
                true,
                true,
                true,
            ),
        ),
        (
            Closed,
            Execution,
            spec(
                "reopen_to_execution",
                &["reopen_justification_recorded", "accountable_approval"],
                None,
                true,
                true,
                true,
            ),
        ),
    ]
};

fn lookup_transition(from: ProjectPhase, to: ProjectPhase) -> Option<TransitionSpec> {
    LEGAL_TRANSITIONS
        .iter()
        .find(|&&(f, t, _)| f == from && t == to)
        .map(|&(_, _, s)| s)
}

fn canonical_raci_role(raw: &str) -> String {
    match raw.trim().to_ascii_lowercase().as_str() {
        "r" | "responsible" => "Responsible".to_owned(),
        "a" | "accountable" => "Accountable".to_owned(),
        "c" | "consulted" => "Consulted".to_owned(),
        "i" | "informed" => "Informed".to_owned(),
        _ => raw.trim().to_owned(),
    }
}

fn accountable_actors(raci: &BTreeMap<String, BTreeSet<String>>) -> Vec<String> {
    raci.get("Accountable")
        .map(|s| s.iter().cloned().collect())
        .unwrap_or_default()
}

/// Reconstruct historical Phase-4 governance state exclusively from canonical ledger events.
pub fn replay_historical_governance(
    project_id: &str,
    events: &[ProjectEvent],
) -> Result<ProjectState, Phase4Error> {
    let mut state = ProjectState::new(project_id);

    for event in events {
        verify_event_for_replay(&state, event)?;
        apply_historical_event(&mut state, event)?;
        state.last_event_sequence = event.sequence.get();
        state.last_event_hash.clone_from(&event.event_hash);
    }

    state.recompute_revision()?;
    Ok(state)
}

fn verify_event_for_replay(state: &ProjectState, event: &ProjectEvent) -> Result<(), Phase4Error> {
    if event.project_id != state.project_id {
        return Err(Phase4Error::Integrity(format!(
            "Cross-project event {} for '{}'",
            event.event_id, event.project_id
        )));
    }
    if state.last_event_sequence > 0 {
        let expected_seq = state.last_event_sequence + 1;
        if event.sequence.get() != expected_seq {
            return Err(Phase4Error::Integrity(format!(
                "Event sequence gap or reorder: expected {expected_seq}, got {}",
                event.sequence
            )));
        }
        if event.prev_event_hash != state.last_event_hash {
            return Err(Phase4Error::Integrity(format!(
                "Broken hash chain at sequence {}",
                event.sequence
            )));
        }
    } else if event.sequence.get() != 1 {
        return Err(Phase4Error::Integrity(format!(
            "Initial event sequence must be 1, got {}",
            event.sequence
        )));
    }
    let expected_pd = compute_payload_digest(&event.payload)
        .map_err(|e| Phase4Error::Integrity(e.to_string()))?;
    if expected_pd != event.payload_digest {
        return Err(Phase4Error::Integrity(format!(
            "Payload digest mismatch on event {}",
            event.event_id
        )));
    }
    let expected_eh =
        compute_event_hash(event).map_err(|e| Phase4Error::Integrity(e.to_string()))?;
    if expected_eh != event.event_hash {
        return Err(Phase4Error::Integrity(format!(
            "Event hash mismatch on event {}",
            event.event_id
        )));
    }
    if matches!(
        event.event_type,
        CanonicalEventType::DorEvaluated | CanonicalEventType::DodEvaluated
    ) {
        serde_json::from_value::<HistoricalGovernanceEvaluation>(Value::Object(
            event.payload.clone(),
        ))
        .map_err(|e| {
            Phase4Error::Integrity(format!(
                "Invalid historical governance evaluation on {}: {e}",
                event.event_id
            ))
        })?;
    }
    if event.event_type.is_governance() && event.source != "pse_governance" {
        return Err(Phase4Error::Integrity(format!(
            "Governance-bearing event requires trusted PSE provenance: {}",
            event.event_id
        )));
    }
    if event.event_type.is_governance() && is_untrusted_governance_event(event) {
        return Err(Phase4Error::Integrity(format!(
            "Untrusted governance-bearing event rejected: {}",
            event.event_id
        )));
    }
    Ok(())
}

fn is_untrusted_governance_event(event: &ProjectEvent) -> bool {
    let actor = event.actor.trim().to_ascii_lowercase();
    if matches!(
        actor.as_str(),
        "model" | "llm" | "ai_agent_unverified" | "agent:model"
    ) {
        return true;
    }
    if let Some(status) = event
        .payload
        .get("verification_status")
        .and_then(Value::as_str)
        && matches!(status, "proposed" | "unverified" | "quarantined")
    {
        return true;
    }
    event
        .payload
        .get("source_type")
        .and_then(Value::as_str)
        .is_some_and(|st| st == "agent_inference")
}

fn apply_historical_event(
    state: &mut ProjectState,
    event: &ProjectEvent,
) -> Result<(), Phase4Error> {
    let payload = &event.payload;
    match event.event_type {
        CanonicalEventType::ProjectCreated => {
            state.current_phase = ProjectPhase::Discovery;
            update_owner(state, payload);
        }
        CanonicalEventType::ProjectUpdated => update_owner(state, payload),
        CanonicalEventType::RaciAssigned => handle_raci_assigned(state, payload),
        CanonicalEventType::RaciRevoked => handle_raci_revoked(state, payload),
        CanonicalEventType::EvidenceAttached
        | CanonicalEventType::ArtifactCreated
        | CanonicalEventType::ArtifactUpdated => handle_evidence_attached(state, event),
        CanonicalEventType::GateOverridden => handle_gate_overridden(state, event),
        CanonicalEventType::TaskAssociated => handle_task_associated(state, event)?,
        CanonicalEventType::TaskDisassociated => {
            if let Some(tid) = payload.get("task_id").and_then(Value::as_str) {
                state.tasks.remove(tid);
            }
        }
        CanonicalEventType::DecisionAssociated => handle_decision_associated(state, event)?,
        CanonicalEventType::DecisionDisassociated => {
            if let Some(did) = payload.get("decision_id").and_then(Value::as_str) {
                state.decisions.remove(did);
                state.historical_approved_decisions.remove(did);
            }
        }
        CanonicalEventType::DorEvaluated | CanonicalEventType::DodEvaluated => {
            apply_historical_evaluation(state, event)?;
        }
        CanonicalEventType::ProjectPhaseChanged | CanonicalEventType::ProjectReopened => {
            apply_phase_transition(state, event)?;
        }
        _ => {}
    }
    Ok(())
}

fn update_owner(state: &mut ProjectState, payload: &Map<String, Value>) {
    if let Some(owner) = payload
        .get("owner")
        .or_else(|| payload.get("owner_id"))
        .and_then(Value::as_str)
    {
        let trimmed = owner.trim();
        if !trimmed.is_empty() {
            state.owner = Some(trimmed.to_owned());
        }
    }
}

fn handle_raci_assigned(state: &mut ProjectState, payload: &Map<String, Value>) {
    let role = payload
        .get("role")
        .and_then(Value::as_str)
        .map(canonical_raci_role)
        .unwrap_or_default();
    let actor = payload
        .get("actor")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_owned();
    if !role.is_empty() && !actor.is_empty() {
        state.raci.entry(role).or_default().insert(actor);
    }
}

fn handle_raci_revoked(state: &mut ProjectState, payload: &Map<String, Value>) {
    let role = payload
        .get("role")
        .and_then(Value::as_str)
        .map(canonical_raci_role)
        .unwrap_or_default();
    if role.is_empty() {
        return;
    }
    let actor = payload
        .get("actor")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim();
    if actor.is_empty() {
        state.raci.remove(&role);
    } else if let Some(set) = state.raci.get_mut(&role) {
        set.remove(actor);
        if set.is_empty() {
            state.raci.remove(&role);
        }
    }
}

fn handle_gate_overridden(state: &mut ProjectState, event: &ProjectEvent) {
    let payload = &event.payload;
    if let Some(gate_name) = payload
        .get("gate")
        .or_else(|| payload.get("gate_name"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|g| !g.is_empty())
    {
        state.overridden_gates.insert(gate_name.to_owned());
    }
}

fn handle_evidence_attached(state: &mut ProjectState, event: &ProjectEvent) {
    let payload = &event.payload;
    let eid = payload
        .get("evidence_id")
        .or_else(|| payload.get("ref"))
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_owned();
    if !eid.is_empty() {
        state.attached_evidence.insert(eid.clone());
        if let Some(kind) = payload.get("evidence_type").and_then(Value::as_str) {
            state
                .evidence_kinds
                .insert(eid, kind.trim().to_ascii_lowercase());
        }
    }
    for ref_item in &event.evidence_refs {
        let r = ref_item.trim();
        if !r.is_empty() {
            state.attached_evidence.insert(r.to_owned());
        }
    }
}

fn handle_task_associated(
    state: &mut ProjectState,
    event: &ProjectEvent,
) -> Result<(), Phase4Error> {
    if let Some(tid) = event.payload.get("task_id").and_then(Value::as_str)
        && !state.tasks.contains_key(tid)
    {
        let mut view = TaskAuthorityView {
            task_id: tid.to_owned(),
            state: "backlog".to_owned(),
            revision: 1,
            digest: String::new(),
            source_identity: event.event_id.clone(),
            dependencies: Vec::new(),
            open_gates: Vec::new(),
            receipt_ids: Vec::new(),
        };
        view.digest = view.compute_digest()?;
        state.tasks.insert(tid.to_owned(), view);
    }
    Ok(())
}

fn handle_decision_associated(
    state: &mut ProjectState,
    event: &ProjectEvent,
) -> Result<(), Phase4Error> {
    if let Some(did) = event.payload.get("decision_id").and_then(Value::as_str)
        && !state.decisions.contains_key(did)
    {
        let mut view = DecisionAuthorityView {
            decision_id: did.to_owned(),
            status: "pending".to_owned(),
            task_id: None,
            task_revision: 1,
            revision: 1,
            digest: String::new(),
            source_identity: event.event_id.clone(),
            receipt_id: None,
        };
        view.digest = view.compute_digest()?;
        state.decisions.insert(did.to_owned(), view);
    }
    Ok(())
}

fn parse_and_verify_eval_header(
    state: &ProjectState,
    event: &ProjectEvent,
) -> Result<HistoricalGovernanceEvaluation, Phase4Error> {
    if event.source != "pse_governance" {
        return Err(Phase4Error::Integrity(format!(
            "Historical governance evaluation {} has an untrusted source",
            event.event_id
        )));
    }
    let eval: HistoricalGovernanceEvaluation =
        serde_json::from_value(Value::Object(event.payload.clone())).map_err(|e| {
            Phase4Error::Integrity(format!(
                "Invalid historical governance evaluation on {}: {e}",
                event.event_id
            ))
        })?;
    let expected_type = if event.event_type == CanonicalEventType::DorEvaluated {
        "dor"
    } else {
        "dod"
    };
    if eval.evaluation_type != expected_type || eval.evaluation_event_id != event.event_id {
        return Err(Phase4Error::Integrity(format!(
            "Evaluation binding mismatch on {}",
            event.event_id
        )));
    }
    if eval.rules_version != GOVERNANCE_RULES_VERSION || eval.rules_digest != RULES_DIGEST {
        return Err(Phase4Error::Integrity(format!(
            "Historical governance rules binding mismatch on {}",
            event.event_id
        )));
    }
    if eval.evaluated_from_phase != state.current_phase {
        return Err(Phase4Error::Integrity(format!(
            "Historical evaluation {} bound to wrong source phase",
            event.event_id
        )));
    }
    if eval
        .required_evidence_refs
        .iter()
        .any(|r| !state.attached_evidence.contains(r))
    {
        return Err(Phase4Error::Integrity(format!(
            "Historical evaluation {} references unattached evidence",
            event.event_id
        )));
    }
    if let Some(ref acc) = eval.accountable_actor
        && accountable_actors(&state.raci) != [acc.clone()]
    {
        return Err(Phase4Error::Integrity(format!(
            "Historical evaluation {} has invalid Accountable binding",
            event.event_id
        )));
    }
    Ok(eval)
}

fn apply_historical_evaluation(
    state: &mut ProjectState,
    event: &ProjectEvent,
) -> Result<(), Phase4Error> {
    let eval = parse_and_verify_eval_header(state, event)?;

    for tv in &eval.task_views {
        if !state.tasks.contains_key(&tv.task_id) {
            return Err(Phase4Error::Integrity(format!(
                "Historical evaluation {} references unassociated task '{}'",
                event.event_id, tv.task_id
            )));
        }
        if tv.compute_digest()? != tv.digest {
            return Err(Phase4Error::Integrity(format!(
                "Historical task evaluation digest mismatch for '{}'",
                tv.task_id
            )));
        }
        state.tasks.insert(tv.task_id.clone(), tv.clone());
    }

    for dv in &eval.decision_views {
        if !state.decisions.contains_key(&dv.decision_id) {
            return Err(Phase4Error::Integrity(format!(
                "Historical evaluation {} references unassociated decision '{}'",
                event.event_id, dv.decision_id
            )));
        }
        if dv.compute_digest()? != dv.digest {
            return Err(Phase4Error::Integrity(format!(
                "Historical decision evaluation digest mismatch for '{}'",
                dv.decision_id
            )));
        }
        state.decisions.insert(dv.decision_id.clone(), dv.clone());
    }

    if eval.result == "passed" {
        if matches!(
            eval.evaluated_phase,
            ProjectPhase::Execution | ProjectPhase::Closing | ProjectPhase::Closed
        ) && eval.task_views.is_empty()
        {
            return Err(Phase4Error::Integrity(format!(
                "Historical evaluation {} lacks canonical task views",
                event.event_id
            )));
        }
        state.historical_gate_evaluations.insert(
            eval.evaluated_phase.as_str().to_owned(),
            event.sequence.get(),
        );
        state.historical_gate_origins.insert(
            eval.evaluated_phase.as_str().to_owned(),
            eval.evaluated_from_phase.as_str().to_owned(),
        );
        for did in &eval.approved_decision_ids {
            if state
                .decisions
                .get(did)
                .is_none_or(|d| d.status != "approved")
            {
                return Err(Phase4Error::Integrity(format!(
                    "Historical approval binding invalid for '{did}'"
                )));
            }
            state
                .historical_approved_decisions
                .insert(did.clone(), event.sequence.get());
        }
        let known_receipts: BTreeSet<&str> = eval
            .task_views
            .iter()
            .flat_map(|t| t.receipt_ids.iter().map(String::as_str))
            .collect();
        for rid in &eval.verified_task_receipts {
            if !known_receipts.contains(rid.as_str()) {
                return Err(Phase4Error::Integrity(format!(
                    "Historical completion receipt binding invalid on {}",
                    event.event_id
                )));
            }
            state
                .historical_task_receipts
                .insert(rid.clone(), event.sequence.get());
        }
    }
    state.historical_evaluations.push(event.event_id.clone());
    Ok(())
}

fn collect_evidence_and_approvals(event: &ProjectEvent) -> (Vec<String>, Vec<String>) {
    let payload = &event.payload;
    let mut evidence_list: Vec<String> = event.evidence_refs.clone();
    if evidence_list.is_empty()
        && let Some(arr) = payload.get("evidence_refs").and_then(Value::as_array)
    {
        evidence_list.extend(arr.iter().filter_map(Value::as_str).map(ToOwned::to_owned));
    }
    if evidence_list.is_empty()
        && let Some(single) = payload.get("evidence_ref").and_then(Value::as_str)
    {
        evidence_list.push(single.to_owned());
    }

    let mut approval_refs = Vec::new();
    if let Some(single) = payload.get("approval_ref").and_then(Value::as_str)
        && !single.trim().is_empty()
    {
        approval_refs.push(single.trim().to_owned());
    }
    if let Some(arr) = payload.get("approval_refs").and_then(Value::as_array) {
        for s in arr.iter().filter_map(Value::as_str) {
            if !s.trim().is_empty() {
                approval_refs.push(s.trim().to_owned());
            }
        }
    }
    (evidence_list, approval_refs)
}

fn evaluate_precondition(
    pre: &str,
    state: &ProjectState,
    payload: &Map<String, Value>,
    acc_actors: &[String],
) -> bool {
    match pre {
        "charter_present" => state.attached_evidence.iter().any(|r| {
            r.to_ascii_lowercase().contains("charter")
                || state.evidence_kinds.get(r).is_some_and(|k| k == "charter")
        }),
        "owner_assigned" => state.owner.as_deref().is_some_and(|o| !o.trim().is_empty()),
        "dor_passed_or_overridden" => {
            state.overridden_gates.contains("dor_planning_to_execution") || !state.tasks.is_empty()
        }
        "raci_accountable_assigned" | "accountable_approval" => acc_actors.len() == 1,
        "initial_tasks_registered" => !state.tasks.is_empty(),
        "all_tasks_terminal" => {
            !state.tasks.is_empty()
                && state.tasks.values().all(|t| {
                    matches!(
                        t.state.as_str(),
                        "completed" | "failed" | "canceled" | "rejected"
                    )
                })
        }
        "all_decisions_resolved" => state.decisions.values().all(|d| d.status != "pending"),
        "dod_passed_or_overridden" => {
            state.overridden_gates.contains("dod_execution_to_closing")
                || state.overridden_gates.contains("dod_final_closing")
                || state.historical_gate_evaluations.contains_key("CLOSING")
                || state.historical_gate_evaluations.contains_key("CLOSED")
        }
        "no_blocking_issues" | "all_issues_resolved_or_waived" => true,
        "cancellation_reason_provided"
        | "termination_reason_recorded"
        | "reversion_justification_recorded"
        | "replanning_justification_recorded"
        | "reopen_justification_recorded"
        | "closing_failure_reason_recorded" => [
            "reason",
            "justification",
            "reopen_justification",
            "replanning_justification",
            "closing_failure_reason",
            "cancellation_reason",
            "termination_reason",
            "reversion_justification",
        ]
        .iter()
        .filter_map(|k| payload.get(*k).and_then(Value::as_str))
        .any(|s| !s.trim().is_empty()),
        _ => false,
    }
}

fn validate_transition_requirements(
    state: &ProjectState,
    event: &ProjectEvent,
    to_phase: ProjectPhase,
    spec: TransitionSpec,
) -> Result<(Vec<String>, Vec<String>), Phase4Error> {
    let payload = &event.payload;
    if let Some(req_gate) = spec.required_gate {
        let req_eval = if req_gate.contains("dor") {
            "DOR"
        } else {
            "DOD"
        };
        let eval_seq = state.historical_gate_evaluations.get(to_phase.as_str());
        let eval_orig = state.historical_gate_origins.get(to_phase.as_str());
        if eval_seq != Some(&state.last_event_sequence)
            || eval_orig.map(String::as_str) != Some(state.current_phase.as_str())
        {
            return Err(Phase4Error::IllegalTransition(format!(
                "Illegal phase transition from {} to {} rejected by governance engine: MISSING_CANONICAL_{req_eval}_EVALUATION",
                state.current_phase.as_str(),
                to_phase.as_str()
            )));
        }
    }

    let acc_actors = accountable_actors(&state.raci);
    if acc_actors.len() > 1 {
        return Err(Phase4Error::IllegalTransition(
            "RACI_ACCOUNTABLE_CARDINALITY_VIOLATION".to_owned(),
        ));
    }

    let (mut evidence_list, mut approval_refs) = collect_evidence_and_approvals(event);
    if spec.is_rollback
        && [
            "reason",
            "justification",
            "reopen_justification",
            "replanning_justification",
            "closing_failure_reason",
        ]
        .iter()
        .filter_map(|k| payload.get(*k).and_then(Value::as_str))
        .all(|s| s.trim().is_empty())
    {
        return Err(Phase4Error::IllegalTransition(
            "MISSING_TRANSITION_REASON".to_owned(),
        ));
    }

    if spec.evidence_required {
        if evidence_list.is_empty() {
            return Err(Phase4Error::IllegalTransition(
                "MISSING_REQUIRED_EVIDENCE".to_owned(),
            ));
        }
        if evidence_list
            .iter()
            .any(|r| !state.attached_evidence.contains(r))
        {
            return Err(Phase4Error::IllegalTransition(
                "EVIDENCE_REF_NOT_CANONICALLY_ATTACHED".to_owned(),
            ));
        }
    }

    if spec.approval_required {
        let has_dec_approval = approval_refs
            .iter()
            .any(|r| state.historical_approved_decisions.contains_key(r));
        let has_acc_approval = spec.preconditions.contains(&"accountable_approval")
            && payload
                .get("accountable_approval")
                .or_else(|| payload.get("approved_by"))
                .and_then(Value::as_str)
                .is_some_and(|claimed| acc_actors.first().is_some_and(|acc| claimed.trim() == acc));
        if !has_dec_approval && !has_acc_approval {
            return Err(Phase4Error::IllegalTransition(
                "MISSING_REQUIRED_APPROVAL".to_owned(),
            ));
        }
    }

    for &pre in spec.preconditions {
        if !evaluate_precondition(pre, state, payload, &acc_actors) {
            return Err(Phase4Error::IllegalTransition(format!(
                "PRECONDITION_FAILED:{pre}"
            )));
        }
    }

    evidence_list.sort();
    approval_refs.sort();
    Ok((evidence_list, approval_refs))
}

fn apply_phase_transition(
    state: &mut ProjectState,
    event: &ProjectEvent,
) -> Result<(), Phase4Error> {
    let payload = &event.payload;
    let raw_to = payload
        .get("target_phase")
        .or_else(|| payload.get("to_phase"))
        .or_else(|| payload.get("phase"))
        .and_then(Value::as_str)
        .ok_or_else(|| {
            Phase4Error::IllegalTransition(format!(
                "Missing target phase in transition event {}",
                event.event_id
            ))
        })?;
    let to_phase = ProjectPhase::parse(raw_to)?;
    if state.current_phase == ProjectPhase::Closed
        && event.event_type != CanonicalEventType::ProjectReopened
    {
        return Err(Phase4Error::IllegalTransition(
            "CLOSED_PROJECT_REQUIRES_EXPLICIT_REOPEN".to_owned(),
        ));
    }
    let spec = lookup_transition(state.current_phase, to_phase).ok_or_else(|| {
        Phase4Error::IllegalTransition(format!(
            "Illegal phase transition from {} to {}: ILLEGAL_LIFECYCLE_TRANSITION",
            state.current_phase.as_str(),
            to_phase.as_str()
        ))
    })?;

    let (evidence_list, approval_refs) =
        validate_transition_requirements(state, event, to_phase, spec)?;

    let reason = [
        "reason",
        "justification",
        "reopen_justification",
        "replanning_justification",
        "closing_failure_reason",
    ]
    .iter()
    .filter_map(|k| payload.get(*k).and_then(Value::as_str))
    .map(ToOwned::to_owned)
    .next();

    state.phase_history.push(PhaseTransitionRecord {
        from_phase: state.current_phase,
        to_phase,
        name: spec.name.to_owned(),
        timestamp: event.timestamp.clone(),
        actor: event.actor.clone(),
        event_id: event.event_id.clone(),
        is_rollback: spec.is_rollback,
        reason,
        gate: spec.required_gate.map(ToOwned::to_owned),
        evidence_refs: evidence_list,
        approval_refs,
    });
    state.current_phase = to_phase;

    if spec.required_gate.is_some() {
        state.historical_gate_evaluations.remove(to_phase.as_str());
        state.historical_gate_origins.remove(to_phase.as_str());
    }
    Ok(())
}

/// Apply live federated `TaskStore` and `DecisionService` overlay projections *after*
/// historical replay. Never rewrites `phase_history` or `current_phase`.
pub fn apply_current_overlay(
    historical: &ProjectState,
    live_tasks: &[TaskAuthorityView],
    live_decisions: &[DecisionAuthorityView],
) -> Result<ProjectState, Phase4Error> {
    let mut composed = historical.clone();
    for t in live_tasks {
        if t.compute_digest()? != t.digest {
            return Err(Phase4Error::Integrity(format!(
                "Live TaskAuthorityView digest mismatch for '{}'",
                t.task_id
            )));
        }
        composed.tasks.insert(t.task_id.clone(), t.clone());
    }
    for d in live_decisions {
        if d.compute_digest()? != d.digest {
            return Err(Phase4Error::Integrity(format!(
                "Live DecisionAuthorityView digest mismatch for '{}'",
                d.decision_id
            )));
        }
        composed.decisions.insert(d.decision_id.clone(), d.clone());
    }
    composed.recompute_revision()?;
    Ok(composed)
}
