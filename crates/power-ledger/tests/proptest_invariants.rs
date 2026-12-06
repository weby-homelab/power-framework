//! Property-based (`proptest`) invariants for `power-ledger`.

use std::num::NonZeroU64;

use power_ledger::canonical_json::{
    canonical_json_dumps, compute_event_hash, compute_payload_digest,
};
use power_ledger::models::{AppendCommand, CanonicalEventType, ProjectEvent};
use power_ledger::phase4::{
    DecisionAuthorityView, HistoricalGovernanceEvaluation, ProjectPhase, TaskAuthorityView,
    apply_current_overlay, replay_historical_governance,
};
use power_ledger::store::SqliteLedgerStore;
use proptest::prelude::*;
use serde_json::{Map, Value, json};

fn arb_json_leaf() -> impl Strategy<Value = Value> {
    prop_oneof![
        Just(Value::Null),
        any::<bool>().prop_map(Value::Bool),
        (-10_000_i64..=10_000_i64).prop_map(Value::from),
        "[a-zA-Z0-9_ Київ🚀]{0,20}".prop_map(Value::String),
    ]
}

fn arb_json_value() -> impl Strategy<Value = Value> {
    arb_json_leaf().prop_recursive(3, 16, 4, |inner| {
        prop_oneof![
            prop::collection::vec(inner.clone(), 0..4).prop_map(Value::Array),
            prop::collection::btree_map("[a-z0-9_]{1,8}", inner, 0..4).prop_map(|m| {
                let mut map = Map::new();
                for (k, v) in m {
                    map.insert(k, v);
                }
                Value::Object(map)
            }),
        ]
    })
}

fn obs_cmd(project_id: &str, content: &str, actor: &str) -> AppendCommand {
    let mut payload = Map::new();
    payload.insert("content".to_owned(), Value::String(content.to_owned()));
    AppendCommand {
        project_id: project_id.to_owned(),
        event_type: CanonicalEventType::ObservationRecorded,
        payload,
        actor: actor.to_owned(),
        source: "cli".to_owned(),
        session_id: None,
        artifact_refs: Vec::new(),
        evidence_refs: Vec::new(),
        correlation_id: None,
        causation_id: None,
        idempotency_key: None,
        event_id: None,
        timestamp: Some("2026-12-06T00:00:00Z".to_owned()),
    }
}

fn gov_event(
    store: &mut SqliteLedgerStore,
    project_id: &str,
    event_type: CanonicalEventType,
    payload: Map<String, Value>,
    actor: &str,
    evidence_refs: Vec<String>,
    event_id: Option<String>,
) -> ProjectEvent {
    store
        .append_governed(
            AppendCommand {
                project_id: project_id.to_owned(),
                event_type,
                payload,
                actor: actor.to_owned(),
                source: "pse_governance".to_owned(),
                session_id: None,
                artifact_refs: Vec::new(),
                evidence_refs,
                correlation_id: None,
                causation_id: None,
                idempotency_key: None,
                event_id,
                timestamp: Some("2026-12-06T00:00:00Z".to_owned()),
            },
            None,
            None,
        )
        .expect("append_governed")
}

struct DorEvalSpec<'a> {
    event_id: &'a str,
    from: ProjectPhase,
    to: ProjectPhase,
    task_views: Vec<TaskAuthorityView>,
    decision_views: Vec<DecisionAuthorityView>,
    approved_decision_ids: Vec<String>,
    required_evidence_refs: Vec<String>,
    accountable_actor: Option<String>,
}

fn dor_eval_payload(spec: DorEvalSpec<'_>) -> Map<String, Value> {
    let eval = HistoricalGovernanceEvaluation {
        evaluation_type: "dor".to_owned(),
        result: "passed".to_owned(),
        evaluated_from_phase: spec.from,
        evaluated_phase: spec.to,
        evaluation_event_id: spec.event_id.to_owned(),
        task_views: spec.task_views,
        decision_views: spec.decision_views,
        approved_decision_ids: spec.approved_decision_ids,
        verified_task_receipts: Vec::new(),
        required_evidence_refs: spec.required_evidence_refs,
        accountable_actor: spec.accountable_actor,
        rules_version: "1.0.0".to_owned(),
        rules_digest: power_ledger::phase4::RULES_DIGEST.to_owned(),
    };
    serde_json::to_value(&eval)
        .expect("to_value")
        .as_object()
        .expect("object")
        .clone()
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum MissingAuthority {
    None,
    Raci,
    Task,
    Decision,
    DecisionApproval,
}

fn append_task_association(
    store: &mut SqliteLedgerStore,
    project_id: &str,
    actor: &str,
    task_id: &str,
) -> TaskAuthorityView {
    let mut p_task = Map::new();
    p_task.insert("task_id".to_owned(), json!(task_id));
    let ev = gov_event(
        store,
        project_id,
        CanonicalEventType::TaskAssociated,
        p_task,
        actor,
        Vec::new(),
        None,
    );
    let mut tv = TaskAuthorityView {
        task_id: task_id.to_owned(),
        state: "working".to_owned(),
        revision: 1,
        digest: String::new(),
        source_identity: ev.event_id,
        dependencies: Vec::new(),
        open_gates: Vec::new(),
        receipt_ids: Vec::new(),
    };
    tv.digest = tv.compute_digest().expect("tv digest");
    tv
}

fn append_decision_association(
    store: &mut SqliteLedgerStore,
    project_id: &str,
    actor: &str,
    task_id: &str,
    dec_id: &str,
    approved: bool,
) -> DecisionAuthorityView {
    let mut p_dec = Map::new();
    p_dec.insert("decision_id".to_owned(), json!(dec_id));
    let ev = gov_event(
        store,
        project_id,
        CanonicalEventType::DecisionAssociated,
        p_dec,
        actor,
        Vec::new(),
        None,
    );
    let mut dv = DecisionAuthorityView {
        decision_id: dec_id.to_owned(),
        status: if approved {
            "approved".to_owned()
        } else {
            "pending".to_owned()
        },
        task_id: Some(task_id.to_owned()),
        task_revision: 1,
        revision: 1,
        digest: String::new(),
        source_identity: ev.event_id,
        receipt_id: None,
    };
    dv.digest = dv.compute_digest().expect("dv digest");
    dv
}

fn seed_planning_phase(store: &mut SqliteLedgerStore, project_id: &str, actor: &str) {
    let mut p_created = Map::new();
    p_created.insert("name".to_owned(), json!(project_id));
    p_created.insert("owner".to_owned(), json!(actor));
    gov_event(
        store,
        project_id,
        CanonicalEventType::ProjectCreated,
        p_created,
        actor,
        Vec::new(),
        None,
    );

    let mut p_evi = Map::new();
    p_evi.insert("evidence_id".to_owned(), json!("evi_charter"));
    p_evi.insert("evidence_type".to_owned(), json!("charter"));
    gov_event(
        store,
        project_id,
        CanonicalEventType::EvidenceAttached,
        p_evi,
        actor,
        Vec::new(),
        None,
    );

    let dor1_id = "evt_dor_1";
    let dor1 = dor_eval_payload(DorEvalSpec {
        event_id: dor1_id,
        from: ProjectPhase::Discovery,
        to: ProjectPhase::Planning,
        task_views: Vec::new(),
        decision_views: Vec::new(),
        approved_decision_ids: Vec::new(),
        required_evidence_refs: Vec::new(),
        accountable_actor: None,
    });
    gov_event(
        store,
        project_id,
        CanonicalEventType::DorEvaluated,
        dor1,
        actor,
        Vec::new(),
        Some(dor1_id.to_owned()),
    );

    let mut p_plan = Map::new();
    p_plan.insert("target_phase".to_owned(), json!("PLANNING"));
    p_plan.insert("owner".to_owned(), json!(actor));
    gov_event(
        store,
        project_id,
        CanonicalEventType::ProjectPhaseChanged,
        p_plan,
        actor,
        vec!["evi_charter".to_owned()],
        None,
    );
}

fn build_ready_execution_chain(
    project_id: &str,
    actor: &str,
    task_id: &str,
    dec_id: &str,
    missing: MissingAuthority,
) -> Vec<ProjectEvent> {
    let mut store = SqliteLedgerStore::open_in_memory().expect("mem");
    seed_planning_phase(&mut store, project_id, actor);

    let include_raci = missing != MissingAuthority::Raci;
    if include_raci {
        let mut p_raci = Map::new();
        p_raci.insert("role".to_owned(), json!("Accountable"));
        p_raci.insert("actor".to_owned(), json!(actor));
        gov_event(
            &mut store,
            project_id,
            CanonicalEventType::RaciAssigned,
            p_raci,
            actor,
            Vec::new(),
            None,
        );
    }

    let task_views = if missing == MissingAuthority::Task {
        Vec::new()
    } else {
        vec![append_task_association(
            &mut store, project_id, actor, task_id,
        )]
    };

    let mut dec_views = Vec::new();
    let mut approved_ids = Vec::new();
    if missing != MissingAuthority::Decision {
        let approved = missing != MissingAuthority::DecisionApproval;
        dec_views.push(append_decision_association(
            &mut store, project_id, actor, task_id, dec_id, approved,
        ));
        if approved {
            approved_ids.push(dec_id.to_owned());
        }
    }

    let dor2_id = "evt_dor_2";
    let dor2 = dor_eval_payload(DorEvalSpec {
        event_id: dor2_id,
        from: ProjectPhase::Planning,
        to: ProjectPhase::Execution,
        task_views,
        decision_views: dec_views,
        approved_decision_ids: approved_ids,
        required_evidence_refs: vec!["evi_charter".to_owned()],
        accountable_actor: include_raci.then(|| actor.to_owned()),
    });
    gov_event(
        &mut store,
        project_id,
        CanonicalEventType::DorEvaluated,
        dor2,
        actor,
        vec!["evi_charter".to_owned()],
        Some(dor2_id.to_owned()),
    );

    let mut p_exec = Map::new();
    p_exec.insert("target_phase".to_owned(), json!("EXECUTION"));
    p_exec.insert("approval_ref".to_owned(), json!(dec_id));
    gov_event(
        &mut store,
        project_id,
        CanonicalEventType::ProjectPhaseChanged,
        p_exec,
        actor,
        vec!["evi_charter".to_owned()],
        None,
    );

    store.replay(project_id, 1).expect("replay")
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(32))]

    #[test]
    fn canonical_json_is_key_order_invariant(
        pairs in prop::collection::vec(("[a-z0-9_]{1,8}", arb_json_value()), 1..8)
    ) {
        let dedup: std::collections::BTreeMap<String, Value> = pairs.into_iter().collect();
        let fwd: Map<String, Value> = dedup.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
        let rev: Map<String, Value> = dedup
            .iter()
            .rev()
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect();
        let d1 = canonical_json_dumps(&Value::Object(fwd)).expect("dump1");
        let d2 = canonical_json_dumps(&Value::Object(rev)).expect("dump2");
        prop_assert_eq!(d1, d2);
    }

    #[test]
    fn event_permutation_and_payload_tamper_always_fail_closed(
        messages in prop::collection::vec("[a-zA-Z0-9 ]{1,24}", 3..6),
        tamper_suffix in "[a-z0-9]{1,8}"
    ) {
        let project_id = "prj_prop_chain";
        let mut store = SqliteLedgerStore::open_in_memory().expect("mem");
        for m in &messages {
            store.append(obs_cmd(project_id, m, "agent:prop")).expect("append");
        }
        let mut events = store.replay(project_id, 1).expect("replay");
        prop_assert!(replay_historical_governance(project_id, &events).is_ok());

        let len = events.len();
        events.swap(len - 2, len - 1);
        prop_assert!(replay_historical_governance(project_id, &events).is_err());

        events.swap(len - 2, len - 1);
        events[0].payload.insert("content".to_owned(), Value::String(tamper_suffix));
        prop_assert!(replay_historical_governance(project_id, &events).is_err());
    }

    #[test]
    fn retroactive_authority_never_legalizes_prior_transition(
        slug in "[a-z0-9]{2,8}",
        mode in 0_u8..4_u8,
    ) {
        let project_id = "prj_prop_retro";
        let actor = format!("user:{slug}");
        let task_id = format!("task_{slug}");
        let dec_id = format!("dec_{slug}");

        let missing = match mode {
            0 => MissingAuthority::Raci,
            1 => MissingAuthority::Task,
            2 => MissingAuthority::Decision,
            _ => MissingAuthority::DecisionApproval,
        };
        let mut events = build_ready_execution_chain(
            project_id,
            &actor,
            &task_id,
            &dec_id,
            missing,
        );

        let last = events.last().expect("last").clone();
        let next_seq = NonZeroU64::new(last.sequence.get() + 1).expect("nz");
        let (ev_type, mut payload) = match mode {
            0 => {
                let mut m = Map::new();
                m.insert("role".to_owned(), json!("Accountable"));
                m.insert("actor".to_owned(), json!(actor));
                (CanonicalEventType::RaciAssigned, m)
            }
            1 => {
                let mut m = Map::new();
                m.insert("task_id".to_owned(), json!(task_id));
                (CanonicalEventType::TaskAssociated, m)
            }
            _ => {
                let mut m = Map::new();
                m.insert("decision_id".to_owned(), json!(dec_id));
                (CanonicalEventType::DecisionAssociated, m)
            }
        };
        let pd = compute_payload_digest(&payload).expect("pd");
        let mut retro = ProjectEvent {
            event_id: "evt_retro_late".to_owned(),
            schema_version: "power.project-event.v1".to_owned(),
            project_id: project_id.to_owned(),
            sequence: next_seq,
            timestamp: "2026-12-06T00:01:00Z".to_owned(),
            actor: actor.clone(),
            source: "pse_governance".to_owned(),
            session_id: None,
            event_type: ev_type,
            payload: std::mem::take(&mut payload),
            payload_digest: pd,
            prev_event_hash: last.event_hash,
            event_hash: String::new(),
            artifact_refs: Vec::new(),
            evidence_refs: Vec::new(),
            correlation_id: None,
            causation_id: None,
            idempotency_key: None,
        };
        retro.event_hash = compute_event_hash(&retro).expect("eh");
        events.push(retro);

        prop_assert!(replay_historical_governance(project_id, &events).is_err());
    }

    #[test]
    fn live_overlay_mutations_never_rewrite_phase_history(
        slug in "[a-z0-9]{2,8}",
        new_task_state in prop_oneof![Just("completed"), Just("blocked"), Just("working")],
        extra_revision in 2_u64..20_u64,
    ) {
        let project_id = "prj_prop_overlay";
        let actor = format!("user:{slug}");
        let task_id = format!("task_{slug}");
        let dec_id = format!("dec_{slug}");

        let events = build_ready_execution_chain(
            project_id,
            &actor,
            &task_id,
            &dec_id,
            MissingAuthority::None,
        );
        let historical = replay_historical_governance(project_id, &events).expect("valid replay");

        let mut live_task = TaskAuthorityView {
            task_id: task_id.clone(),
            state: new_task_state.to_owned(),
            revision: extra_revision,
            digest: String::new(),
            source_identity: "TaskStore:v2".to_owned(),
            dependencies: Vec::new(),
            open_gates: Vec::new(),
            receipt_ids: vec!["rcpt_1".to_owned()],
        };
        live_task.digest = live_task.compute_digest().expect("digest");

        let composed = apply_current_overlay(&historical, &[live_task], &[]).expect("overlay");
        prop_assert_eq!(composed.current_phase, historical.current_phase);
        prop_assert_eq!(composed.phase_history, historical.phase_history);
        prop_assert_eq!(&composed.tasks[&task_id].state, new_task_state);
    }
}
