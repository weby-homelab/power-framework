//! 100% byte-for-byte golden parity suite against `tests/golden/*.json`.

use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

use power_ledger::canonical_json::{
    CommandFingerprintInput, canonical_json_bytes, canonical_json_dumps,
    compute_command_fingerprint, compute_event_hash, compute_payload_digest, format_python_float,
    generate_deterministic_event_id,
};
use power_ledger::models::{
    AppendCommand, CanonicalEventType, LedgerError, ProjectEvent, TrustedReplayReceipt,
    VerifiedReplayBatch,
};
use power_ledger::phase4::{
    DecisionAuthorityView, ProjectPhase, TaskAuthorityView, apply_current_overlay,
    replay_historical_governance,
};
use power_ledger::provenance::{ProvenanceRecord, capture_bytes, verify_bytes};
use power_ledger::store::{SqliteLedgerStore, recover_torn_tail, verify_jsonl_files};
use serde_json::Value;
use tempfile::TempDir;

fn golden_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("tests")
        .join("golden")
}

fn load_golden(filename: &str) -> Value {
    let raw = fs::read_to_string(golden_dir().join(filename)).expect("read golden file");
    serde_json::from_str(&raw).expect("parse golden json")
}

#[test]
fn golden_canonical_json_byte_parity() {
    let doc = load_golden("canonical_json_vectors.json");

    for vec in doc["serialization_vectors"]
        .as_array()
        .expect("serialization_vectors")
    {
        let name = vec["name"].as_str().expect("name");
        let input = &vec["input"];
        let dumped = canonical_json_dumps(input).expect("canonical_json_dumps");
        assert_eq!(
            dumped,
            vec["canonical_json"].as_str().expect("canonical_json"),
            "canonical_json mismatch for {name}"
        );
        let bytes = canonical_json_bytes(input).expect("canonical_json_bytes");
        assert_eq!(
            hex::encode(&bytes),
            vec["canonical_utf8_hex"]
                .as_str()
                .expect("canonical_utf8_hex"),
            "utf8 hex mismatch for {name}"
        );
        assert!(
            !bytes.starts_with(b"\xEF\xBB\xBF"),
            "UTF-8 BOM forbidden for {name}"
        );

        let obj = input.as_object().expect("object input");
        let digest = compute_payload_digest(obj).expect("payload digest");
        assert_eq!(
            digest,
            vec["payload_digest_sha256"]
                .as_str()
                .expect("payload_digest_sha256"),
            "payload_digest mismatch for {name}"
        );
    }

    for vec in doc["command_fingerprint_vectors"]
        .as_array()
        .expect("command_fingerprint_vectors")
    {
        let args = &vec["args"];
        let artifact_refs: Vec<String> = args["artifact_refs"]
            .as_array()
            .expect("artifact_refs")
            .iter()
            .map(|v| v.as_str().expect("str").to_owned())
            .collect();
        let evidence_refs: Vec<String> = args["evidence_refs"]
            .as_array()
            .expect("evidence_refs")
            .iter()
            .map(|v| v.as_str().expect("str").to_owned())
            .collect();
        let fp = compute_command_fingerprint(&CommandFingerprintInput {
            actor: args["actor"].as_str().expect("actor"),
            event_type: args["event_type"].as_str().expect("event_type"),
            payload: args["payload"].as_object().expect("payload"),
            artifact_refs: &artifact_refs,
            evidence_refs: &evidence_refs,
            source: args["source"].as_str(),
            session_id: args["session_id"].as_str(),
            correlation_id: args["correlation_id"].as_str(),
            causation_id: args["causation_id"].as_str(),
        })
        .expect("command fingerprint");
        assert_eq!(
            fp,
            vec["expected_sha256"].as_str().expect("expected_sha256"),
            "command fingerprint mismatch for {}",
            vec["name"]
        );
    }

    for vec in doc["deterministic_event_id_vectors"]
        .as_array()
        .expect("deterministic_event_id_vectors")
    {
        let got = generate_deterministic_event_id(
            vec["project_id"].as_str().expect("project_id"),
            vec["idempotency_key"].as_str().expect("idempotency_key"),
        );
        assert_eq!(got, vec["event_id"].as_str().expect("event_id"));
    }

    // Non-finite floats must be rejected fail-closed
    for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        assert!(matches!(
            format_python_float(bad),
            Err(LedgerError::NonFiniteFloat)
        ));
    }
}

fn verify_one_valid_chain(idx: usize, chain: &Value, tmp_root: &std::path::Path) {
    let project_id = chain["project_id"].as_str().expect("project_id");
    let chain_dir = tmp_root.join(format!("chain_{idx}"));
    fs::create_dir_all(&chain_dir).expect("mkdir");

    let files_map = chain["files"].as_object().expect("files");
    let mut ordered_names: Vec<&String> = files_map.keys().collect();
    ordered_names.sort_by_key(|name| {
        if name.as_str() == "events.jsonl" {
            (1_u8, name.as_str())
        } else {
            (0_u8, name.as_str())
        }
    });

    let mut file_paths = Vec::new();
    for name in ordered_names {
        let path = chain_dir.join(name);
        let lines: Vec<&str> = files_map[name]
            .as_array()
            .expect("lines")
            .iter()
            .map(|v| v.as_str().expect("line"))
            .collect();
        fs::write(&path, format!("{}\n", lines.join("\n"))).expect("write jsonl");
        file_paths.push(path);
    }

    let refs: Vec<&std::path::Path> = file_paths.iter().map(PathBuf::as_path).collect();
    let jsonl_res = verify_jsonl_files(project_id, &refs);
    let expected_ver: Value = chain["expected_verification"].clone();
    assert_eq!(
        serde_json::to_value(&jsonl_res).expect("ser"),
        expected_ver,
        "JSONL verification mismatch on chain {idx}"
    );

    let db_path = tmp_root.join(format!("ledger_{idx}.db"));
    let mut store = SqliteLedgerStore::open(&db_path).expect("open sqlite ledger");
    let (mode, sync, fk) = store.pragma_status().expect("pragmas");
    assert_eq!(mode.to_ascii_lowercase(), "wal");
    assert_eq!(sync, 2);
    assert_eq!(fk, 1);

    let imported = store
        .import_jsonl_files(project_id, &refs, true)
        .expect("import jsonl into sqlite");
    assert!(imported >= 1);

    let sqlite_res = store.verify(project_id);
    assert_eq!(
        serde_json::to_value(&sqlite_res).expect("ser"),
        expected_ver,
        "SQLite verification mismatch on chain {idx}"
    );

    let from_seq = if chain.get("events").is_some() { 1 } else { 2 };
    let batch = store
        .read_verified_replay(project_id, from_seq)
        .expect("read_verified_replay");
    assert!(
        store
            .verify_replay_batch_against_ledger(&batch)
            .expect("verify batch")
    );

    for ev in &batch.events {
        assert_eq!(
            ev.payload_digest,
            compute_payload_digest(&ev.payload).expect("pd")
        );
        assert_eq!(ev.event_hash, compute_event_hash(ev).expect("eh"));
    }

    let expected_key = if from_seq == 1 {
        "expected_receipt"
    } else {
        "expected_receipt_from_seq_2"
    };
    assert_receipt_and_forged_rejection(&store, &batch, &chain[expected_key]);
}

fn assert_receipt_and_forged_rejection(
    store: &SqliteLedgerStore,
    batch: &VerifiedReplayBatch,
    exp_r: &Value,
) {
    assert_eq!(
        batch.receipt.project_id,
        exp_r["project_id"].as_str().expect("p")
    );
    assert_eq!(
        batch.receipt.from_sequence,
        exp_r["from_sequence"].as_u64().expect("fs")
    );
    assert_eq!(
        batch.receipt.to_sequence,
        exp_r["to_sequence"].as_u64().expect("ts")
    );
    assert_eq!(
        batch.receipt.event_count,
        exp_r["event_count"].as_u64().expect("ec")
    );
    assert_eq!(
        batch.receipt.head_event_hash,
        exp_r["head_event_hash"].as_str().expect("hh")
    );
    assert_eq!(
        batch.receipt.verified,
        exp_r["verified"].as_bool().expect("v")
    );

    let mut forged = batch.clone();
    forged.receipt = TrustedReplayReceipt {
        head_event_hash: "0".repeat(64),
        ..batch.receipt.clone()
    };
    assert!(
        !store
            .verify_replay_batch_against_ledger(&forged)
            .expect("forged check")
    );

    let mut spoofed_path = batch.clone();
    "/tmp/spoofed_other.db".clone_into(&mut spoofed_path.receipt.ledger_path);
    assert!(
        !store
            .verify_replay_batch_against_ledger(&spoofed_path)
            .expect("spoofed path check")
    );

    let empty_store = SqliteLedgerStore::open_in_memory().expect("empty mem");
    assert!(
        !empty_store
            .verify_replay_batch_against_ledger(batch)
            .expect("empty check")
    );
    let _: VerifiedReplayBatch = forged;
}

#[test]
fn sqlite_wal_receipt_negative_zero_tamper_rejected() {
    let mut store = SqliteLedgerStore::open_in_memory().expect("mem");
    let mut payload = serde_json::Map::new();
    payload.insert("score".to_owned(), serde_json::json!(0.0_f64));
    let cmd = AppendCommand {
        project_id: "prj_negzero".to_owned(),
        event_type: CanonicalEventType::ObservationRecorded,
        payload,
        actor: "agent:test".to_owned(),
        source: "test".to_owned(),
        session_id: None,
        artifact_refs: Vec::new(),
        evidence_refs: Vec::new(),
        correlation_id: None,
        causation_id: None,
        idempotency_key: None,
        event_id: None,
        timestamp: Some("2026-12-06T00:00:00Z".to_owned()),
    };
    store.append(cmd).expect("append");
    let mut batch = store
        .read_verified_replay("prj_negzero", 1)
        .expect("verified replay");
    assert!(
        store
            .verify_replay_batch_against_ledger(&batch)
            .expect("valid")
    );
    batch.events[0]
        .payload
        .insert("score".to_owned(), serde_json::json!(-0.0_f64));
    assert!(
        !store
            .verify_replay_batch_against_ledger(&batch)
            .expect("negzero tamper check")
    );
}

#[test]
fn golden_valid_ledger_chains_and_sqlite_wal_parity() {
    let doc = load_golden("ledger_valid_chains.json");
    let tmp = TempDir::new().expect("tempdir");

    for (idx, chain) in doc["chains"].as_array().expect("chains").iter().enumerate() {
        verify_one_valid_chain(idx, chain, tmp.path());
    }
}

#[test]
fn golden_ledger_tamper_cases_parity() {
    let doc = load_golden("ledger_tamper_cases.json");
    let tmp = TempDir::new().expect("tempdir");

    for (idx, case) in doc["cases"].as_array().expect("cases").iter().enumerate() {
        let name = case["name"].as_str().expect("name");
        let kind = case["kind"].as_str().expect("kind");
        let project_id = case["project_id"].as_str().expect("project_id");
        let raw_content = case["raw_content"].as_str().expect("raw_content");
        let file_path = tmp.path().join(format!("tamper_{idx}_events.jsonl"));
        fs::write(&file_path, raw_content.as_bytes()).expect("write tamper file");

        match kind {
            "verify_reject" => {
                let res = verify_jsonl_files(project_id, &[file_path.as_path()]);
                assert_eq!(
                    res.valid,
                    case["expected_valid"].as_bool().expect("expected_valid"),
                    "tamper case {name}"
                );
                let needle = case["expected_error_substring"]
                    .as_str()
                    .expect("expected_error_substring");
                assert!(
                    res.errors.iter().any(|e| e.contains(needle)),
                    "tamper case {name}: expected {needle:?} in {:?}",
                    res.errors
                );
            }
            "torn_tail_recover" => {
                let truncated = recover_torn_tail(&file_path).expect("recover torn tail");
                assert_eq!(
                    u64::try_from(truncated).expect("usize->u64"),
                    case["expected_truncated_bytes"]
                        .as_u64()
                        .expect("expected_truncated_bytes"),
                    "torn tail bytes mismatch for {name}"
                );
                let post = fs::read_to_string(&file_path).expect("read post");
                assert_eq!(
                    post,
                    case["expected_post_recovery_content"]
                        .as_str()
                        .expect("expected_post_recovery_content"),
                    "post recovery content mismatch for {name}"
                );
                assert!(verify_jsonl_files(project_id, &[file_path.as_path()]).valid);
            }
            "recover_reject_no_truncate" => {
                let err = recover_torn_tail(&file_path).expect_err("must reject corruption");
                assert!(
                    matches!(err, LedgerError::Integrity(_)),
                    "case {name}: {err}"
                );
                let unchanged = fs::read_to_string(&file_path).expect("read unchanged");
                assert_eq!(
                    unchanged, raw_content,
                    "file must remain unmodified for {name}"
                );
            }
            other => panic!("unknown tamper kind {other}"),
        }
    }
}

fn parse_events_from_vault_files(
    vault_files: &serde_json::Map<String, Value>,
) -> Vec<ProjectEvent> {
    let mut events = Vec::new();
    for (rel, content_val) in vault_files {
        if rel.ends_with("/events.jsonl") {
            let content = content_val.as_str().expect("jsonl content");
            for line in content.split('\n') {
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                let ev: ProjectEvent = serde_json::from_str(trimmed).expect("parse ProjectEvent");
                events.push(ev);
            }
        }
    }
    events
}

fn extract_live_task_views(vault_files: &serde_json::Map<String, Value>) -> Vec<TaskAuthorityView> {
    let mut views = Vec::new();
    for (rel, content_val) in vault_files {
        if rel.starts_with(".power/tasks/")
            && std::path::Path::new(rel)
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("json"))
            && !rel.contains("/decisions/")
            && !rel.contains("/receipts/")
            && !rel.contains("index")
        {
            let task: Value =
                serde_json::from_str(content_val.as_str().expect("task json")).expect("parse task");
            if let (Some(task_id), Some(state), Some(revision)) = (
                task.get("task_id").and_then(Value::as_str),
                task.get("state").and_then(Value::as_str),
                task.get("revision").and_then(Value::as_u64),
            ) {
                let dependencies: Vec<String> = task
                    .get("dependencies")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(ToOwned::to_owned))
                            .collect()
                    })
                    .unwrap_or_default();
                let open_gates: Vec<String> = task
                    .get("open_gates")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(ToOwned::to_owned))
                            .collect()
                    })
                    .unwrap_or_default();
                let receipt_ids: Vec<String> = task
                    .get("receipt_ids")
                    .and_then(Value::as_array)
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(ToOwned::to_owned))
                            .collect()
                    })
                    .unwrap_or_default();
                let mut view = TaskAuthorityView {
                    task_id: task_id.to_owned(),
                    state: state.to_owned(),
                    revision,
                    digest: String::new(),
                    source_identity: "TaskStore:v2".to_owned(),
                    dependencies,
                    open_gates,
                    receipt_ids,
                };
                view.digest = view.compute_digest().expect("digest");
                views.push(view);
            }
        }
    }
    views
}

fn extract_live_decision_views(
    vault_files: &serde_json::Map<String, Value>,
) -> Vec<DecisionAuthorityView> {
    let mut views = Vec::new();
    for (rel, content_val) in vault_files {
        if rel.starts_with(".power/tasks/decisions/")
            && std::path::Path::new(rel)
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("json"))
            && !rel.contains("/receipts/")
        {
            let dec: Value =
                serde_json::from_str(content_val.as_str().expect("dec json")).expect("parse dec");
            if let (Some(decision_id), Some(status)) = (
                dec.get("decision_id").and_then(Value::as_str),
                dec.get("status").and_then(Value::as_str),
            ) {
                let mut view = DecisionAuthorityView {
                    decision_id: decision_id.to_owned(),
                    status: status.to_owned(),
                    task_id: dec
                        .get("task_id")
                        .and_then(Value::as_str)
                        .map(ToOwned::to_owned),
                    task_revision: dec
                        .get("task_revision")
                        .and_then(Value::as_u64)
                        .unwrap_or(1),
                    revision: 1,
                    digest: String::new(),
                    source_identity: "DecisionService:v1".to_owned(),
                    receipt_id: dec
                        .get("receipt_id")
                        .and_then(Value::as_str)
                        .map(ToOwned::to_owned),
                };
                view.digest = view.compute_digest().expect("digest");
                views.push(view);
            }
        }
    }
    views
}

#[test]
fn golden_phase4_temporal_replays_parity() {
    let doc = load_golden("phase4_temporal_replays.json");

    for scenario in doc["scenarios"].as_array().expect("scenarios") {
        let name = scenario["name"].as_str().expect("name");
        let kind = scenario["kind"].as_str().expect("kind");
        let project_id = scenario["project_id"].as_str().expect("project_id");

        match kind {
            "valid_replay" => {
                let files_before = scenario["vault_files_before_overlay"]
                    .as_object()
                    .expect("files before");
                let events = parse_events_from_vault_files(files_before);
                let historical = replay_historical_governance(project_id, &events)
                    .expect("valid historical replay");
                assert_eq!(
                    historical.current_phase.as_str(),
                    scenario["expected_historical"]["current_phase"]
                        .as_str()
                        .expect("phase")
                );
                assert_eq!(
                    u64::try_from(historical.phase_history.len()).expect("len"),
                    scenario["expected_historical"]["phase_history_count"]
                        .as_u64()
                        .expect("count")
                );

                let live_tasks_before = extract_live_task_views(files_before);
                let live_decs_before = extract_live_decision_views(files_before);
                let composed_before =
                    apply_current_overlay(&historical, &live_tasks_before, &live_decs_before)
                        .expect("overlay before");
                assert_eq!(
                    composed_before.tasks["task_exec"].state,
                    scenario["expected_before_overlay"]["task_state"]
                        .as_str()
                        .expect("ts")
                );

                let files_after = scenario["vault_files_after_overlay"]
                    .as_object()
                    .expect("files after");
                let live_tasks_after = extract_live_task_views(files_after);
                let live_decs_after = extract_live_decision_views(files_after);
                let composed_after =
                    apply_current_overlay(&historical, &live_tasks_after, &live_decs_after)
                        .expect("overlay after");

                assert_eq!(composed_after.current_phase, ProjectPhase::Monitoring);
                assert_eq!(
                    composed_after.phase_history, composed_before.phase_history,
                    "phase_history must remain immutable under live overlay updates ({name})"
                );
                assert_eq!(
                    composed_after.tasks["task_exec"].state,
                    scenario["expected_after_overlay"]["task_state"]
                        .as_str()
                        .expect("ts after")
                );
            }
            "negative_temporal_reject" => {
                let files = scenario["vault_files"].as_object().expect("vault_files");
                let events = parse_events_from_vault_files(files);
                let err = replay_historical_governance(project_id, &events)
                    .expect_err("negative temporal scenario must fail closed");
                let msg = err.to_string();
                let needle = scenario["expected_error_substring"]
                    .as_str()
                    .expect("expected_error_substring");
                assert!(
                    msg.contains(needle),
                    "scenario {name}: expected {needle:?} in {msg:?}"
                );
            }
            other => panic!("unknown phase4 scenario kind {other}"),
        }
    }
}

#[test]
fn golden_provenance_vectors_parity() {
    let doc = load_golden("provenance_vectors.json");

    for vec in doc["valid_captures"].as_array().expect("valid_captures") {
        let raw = hex::decode(vec["content_hex"].as_str().expect("content_hex")).expect("hex");
        let tampered =
            hex::decode(vec["tampered_hex"].as_str().expect("tampered_hex")).expect("hex");
        let rec = ProvenanceRecord::from_json_value(&vec["record"]).expect("valid provenance");
        assert_eq!(
            rec.content_sha256,
            vec["expected_sha256"].as_str().expect("sha256")
        );
        assert_eq!(
            rec.size_bytes,
            vec["expected_size_bytes"].as_u64().expect("size")
        );
        assert!(verify_bytes(&rec, &raw));
        assert!(!verify_bytes(&rec, &tampered));
        if !raw.is_empty() {
            let mut same_len = raw.clone();
            same_len[0] ^= 0x01;
            assert!(
                !verify_bytes(&rec, &same_len),
                "same-length 1-bit flip must fail SHA-256 verification"
            );
        }
        let captured = capture_bytes(
            &raw,
            &rec.source_identity,
            &rec.media_type,
            rec.authority,
            rec.freshness,
            rec.support,
            &rec.captured_at,
        )
        .expect("capture_bytes");
        assert_eq!(captured.content_sha256, rec.content_sha256);
        assert_eq!(captured.size_bytes, rec.size_bytes);
    }

    let base_obj = doc["valid_captures"][0]["record"]
        .as_object()
        .expect("base record")
        .clone();
    for bad in doc["invalid_record_cases"]
        .as_array()
        .expect("invalid_record_cases")
    {
        let mut mutated: BTreeMap<String, Value> = base_obj
            .iter()
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect();
        for (k, v) in bad["patch"].as_object().expect("patch") {
            mutated.insert(k.clone(), v.clone());
        }
        let val = serde_json::to_value(&mutated).expect("to_value");
        assert!(
            ProvenanceRecord::from_json_value(&val).is_err(),
            "invalid provenance case {} must be rejected",
            bad["name"]
        );
    }
}

#[test]
fn import_batch_rejects_prev_event_hash_gap_even_with_valid_event_hash() {
    let mut store = SqliteLedgerStore::open_in_memory().expect("mem");
    let mut payload = serde_json::Map::new();
    payload.insert("note".to_owned(), serde_json::json!("genesis"));
    let ev1 = store
        .append(AppendCommand {
            project_id: "prj_hash_gap".to_owned(),
            event_type: CanonicalEventType::ObservationRecorded,
            payload,
            actor: "agent:test".to_owned(),
            source: "test".to_owned(),
            session_id: None,
            artifact_refs: Vec::new(),
            evidence_refs: Vec::new(),
            correlation_id: None,
            causation_id: None,
            idempotency_key: None,
            event_id: None,
            timestamp: Some("2026-12-29T00:00:00Z".to_owned()),
        })
        .expect("append ev1");

    let mut payload2 = serde_json::Map::new();
    payload2.insert("note".to_owned(), serde_json::json!("bad_prev_hash"));
    let payload_digest2 = compute_payload_digest(&payload2).expect("digest2");
    let mut ev2 = ProjectEvent {
        event_id: "evt_hash_gap_02".to_owned(),
        schema_version: ev1.schema_version,
        project_id: "prj_hash_gap".to_owned(),
        sequence: std::num::NonZeroU64::new(2).expect("seq 2"),
        timestamp: "2026-12-29T00:01:00Z".to_owned(),
        actor: "agent:test".to_owned(),
        source: "test".to_owned(),
        session_id: None,
        event_type: CanonicalEventType::ObservationRecorded,
        payload: payload2,
        payload_digest: payload_digest2,
        prev_event_hash: "0".repeat(64),
        event_hash: String::new(),
        artifact_refs: Vec::new(),
        evidence_refs: Vec::new(),
        correlation_id: None,
        causation_id: None,
        idempotency_key: None,
    };
    ev2.event_hash = compute_event_hash(&ev2).expect("hash ev2");

    let err = store
        .import_batch("prj_hash_gap", &[ev2], false)
        .expect_err("prev_event_hash gap must be rejected");
    assert!(
        matches!(&err, LedgerError::Validation(msg) if msg.contains("Import hash gap")),
        "expected Validation('Import hash gap'), got {err:?}"
    );
    let replayed = store.replay("prj_hash_gap", 1).expect("replay");
    assert_eq!(replayed.len(), 1);
    assert!(store.verify("prj_hash_gap").valid);
}
