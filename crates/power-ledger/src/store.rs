//! SQLite WAL canonical event store and JSONL compatibility/migration engine.

use std::collections::HashSet;
use std::fs::{self, File, OpenOptions};
use std::io::{Read as _, Write as _};
use std::num::NonZeroU64;
use std::path::Path;

use jiff::Timestamp;
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};

use crate::canonical_json::{
    CommandFingerprintInput, canonical_json_dumps, compute_command_fingerprint, compute_event_hash,
    compute_payload_digest, generate_deterministic_event_id, sha256_hex,
};
use crate::models::{
    AppendCommand, LedgerError, LedgerVerificationResult, PROJECT_SCHEMA_VERSION, ProjectEvent,
    TrustedReplayReceipt, VerifiedReplayBatch, validate_project_id,
};

/// Canonical SQLite WAL event store (single-writer owned by `powerd`).
pub struct SqliteLedgerStore {
    conn: Connection,
    ledger_path: String,
}

impl SqliteLedgerStore {
    /// Open or create a durable SQLite WAL ledger (`synchronous = FULL`, `foreign_keys = ON`).
    pub fn open(path: &Path) -> Result<Self, LedgerError> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        let conn = Connection::open(path)?;
        let store = Self {
            conn,
            ledger_path: path.to_string_lossy().into_owned(),
        };
        store.init_pragmas_and_schema()?;
        let (journal_mode, synchronous, _) = store.pragma_status()?;
        if !journal_mode.eq_ignore_ascii_case("wal") {
            return Err(LedgerError::Integrity(format!(
                "SQLite file ledger must use WAL journal mode, got '{journal_mode}'"
            )));
        }
        if synchronous < 2 {
            return Err(LedgerError::Integrity(format!(
                "SQLite file ledger requires synchronous >= FULL (2), got {synchronous}"
            )));
        }
        Ok(store)
    }

    /// Open an isolated in-memory SQLite ledger for deterministic tests.
    pub fn open_in_memory() -> Result<Self, LedgerError> {
        let conn = Connection::open_in_memory()?;
        let store = Self {
            conn,
            ledger_path: ":memory:".to_owned(),
        };
        store.init_pragmas_and_schema()?;
        Ok(store)
    }

    fn init_pragmas_and_schema(&self) -> Result<(), LedgerError> {
        self.conn.execute_batch(
            "PRAGMA journal_mode = WAL;
             PRAGMA synchronous = FULL;
             PRAGMA foreign_keys = ON;
             PRAGMA busy_timeout = 5000;",
        )?;
        self.conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS events (
                project_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                event_id TEXT NOT NULL UNIQUE,
                event_json TEXT NOT NULL,
                payload_digest TEXT NOT NULL,
                prev_event_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL,
                idempotency_key TEXT,
                command_fingerprint TEXT NOT NULL,
                PRIMARY KEY (project_id, sequence)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_events_idem
                ON events (project_id, idempotency_key)
                WHERE idempotency_key IS NOT NULL;",
        )?;
        Ok(())
    }

    /// Query active SQLite pragmas (`journal_mode`, `synchronous`, `foreign_keys`).
    pub fn pragma_status(&self) -> Result<(String, i64, i64), LedgerError> {
        let journal_mode: String = self
            .conn
            .query_row("PRAGMA journal_mode;", [], |row| row.get(0))?;
        let synchronous: i64 = self
            .conn
            .query_row("PRAGMA synchronous;", [], |row| row.get(0))?;
        let foreign_keys: i64 = self
            .conn
            .query_row("PRAGMA foreign_keys;", [], |row| row.get(0))?;
        Ok((journal_mode, synchronous, foreign_keys))
    }

    /// Public writer: rejects governance-bearing events (`_append_governed` only).
    pub fn append(&mut self, mut cmd: AppendCommand) -> Result<ProjectEvent, LedgerError> {
        cmd.validate_and_normalize()?;
        if cmd.event_type.is_governance()
            || (cmd.source == "pse_governance" && cmd.event_type.is_observation())
        {
            return Err(LedgerError::PermissionDenied(
                "Public writer rejects governance-bearing event".to_owned(),
            ));
        }
        self.append_unchecked(cmd, None, None)
    }

    /// Persist untrusted observations while rewriting observation `source` to `untrusted_ingest`.
    pub fn append_untrusted(
        &mut self,
        mut cmd: AppendCommand,
    ) -> Result<ProjectEvent, LedgerError> {
        cmd.validate_and_normalize()?;
        if cmd.event_type.is_governance() {
            return Err(LedgerError::PermissionDenied(
                "Public writer rejects governance-bearing event".to_owned(),
            ));
        }
        if cmd.event_type.is_observation() {
            "untrusted_ingest".clone_into(&mut cmd.source);
        }
        self.append_unchecked(cmd, None, None)
    }

    /// Trusted PSE governance writer with optimistic head check.
    pub fn append_governed(
        &mut self,
        mut cmd: AppendCommand,
        expected_last_sequence: Option<u64>,
        expected_last_event_hash: Option<&str>,
    ) -> Result<ProjectEvent, LedgerError> {
        cmd.validate_and_normalize()?;
        if cmd.source != "pse_governance"
            || (!cmd.event_type.is_governance() && !cmd.event_type.is_observation())
        {
            return Err(LedgerError::PermissionDenied(
                "Trusted PSE writer requires governed provenance".to_owned(),
            ));
        }
        self.append_unchecked(cmd, expected_last_sequence, expected_last_event_hash)
    }

    fn find_idempotent_match_on_conn(
        conn: &Connection,
        project_id: &str,
        column: &str,
        key: &str,
        cmd_fingerprint: &str,
    ) -> Result<Option<ProjectEvent>, LedgerError> {
        let sql = format!(
            "SELECT event_json, command_fingerprint FROM events WHERE project_id = ?1 AND {column} = ?2"
        );
        let existing: Option<(String, String)> = conn
            .query_row(&sql, params![project_id, key], |row| {
                Ok((row.get(0)?, row.get(1)?))
            })
            .optional()?;
        let Some((ev_json, ev_fp)) = existing else {
            return Ok(None);
        };
        if ev_fp != cmd_fingerprint {
            return Err(LedgerError::IdempotencyConflict(format!(
                "Idempotency conflict for {column} '{key}': command fingerprint mismatch"
            )));
        }
        let ev: ProjectEvent =
            serde_json::from_str(&ev_json).map_err(|e| LedgerError::Integrity(e.to_string()))?;
        Ok(Some(ev))
    }

    fn append_unchecked(
        &mut self,
        cmd: AppendCommand,
        expected_last_sequence: Option<u64>,
        expected_last_event_hash: Option<&str>,
    ) -> Result<ProjectEvent, LedgerError> {
        let project_id = cmd.project_id.clone();
        let cmd_fingerprint = compute_command_fingerprint(&CommandFingerprintInput {
            actor: &cmd.actor,
            event_type: cmd.event_type.as_str(),
            payload: &cmd.payload,
            artifact_refs: &cmd.artifact_refs,
            evidence_refs: &cmd.evidence_refs,
            source: Some(cmd.source.as_str()),
            session_id: cmd.session_id.as_deref(),
            correlation_id: cmd.correlation_id.as_deref(),
            causation_id: cmd.causation_id.as_deref(),
        })?;

        let tx = self
            .conn
            .transaction_with_behavior(TransactionBehavior::Immediate)?;

        let verify_res = verify_on_conn(&tx, &project_id);
        if !verify_res.valid {
            return Err(LedgerError::Integrity(format!(
                "Ledger integrity verification failed for project {project_id}: {}",
                verify_res.errors.join("; ")
            )));
        }
        if let Some(exp_seq) = expected_last_sequence
            && verify_res.last_sequence != exp_seq
        {
            return Err(LedgerError::HeadMismatch(
                "Canonical ledger head changed before governed append".to_owned(),
            ));
        }
        if let Some(exp_hash) = expected_last_event_hash
            && verify_res.last_event_hash != exp_hash
        {
            return Err(LedgerError::HeadMismatch(
                "Canonical ledger hash changed before governed append".to_owned(),
            ));
        }

        if let Some(ref idem_key) = cmd.idempotency_key
            && let Some(ev) = Self::find_idempotent_match_on_conn(
                &tx,
                &project_id,
                "idempotency_key",
                idem_key,
                &cmd_fingerprint,
            )?
        {
            return Ok(ev);
        }
        if let Some(ref explicit_id) = cmd.event_id
            && let Some(ev) = Self::find_idempotent_match_on_conn(
                &tx,
                &project_id,
                "event_id",
                explicit_id,
                &cmd_fingerprint,
            )?
        {
            return Ok(ev);
        }

        let event = build_sealed_event(cmd, &verify_res)?;
        let ev_val =
            serde_json::to_value(&event).map_err(|e| LedgerError::Serialization(e.to_string()))?;
        let ev_json = canonical_json_dumps(&ev_val)?;

        insert_event_row(&tx, &event, &ev_json, &cmd_fingerprint)?;
        tx.commit()?;
        Ok(event)
    }

    /// Fail-closed transactional batch import verifying hashes, sequence, and project match.
    pub fn import_batch(
        &mut self,
        project_id: &str,
        events: &[ProjectEvent],
        allow_governance: bool,
    ) -> Result<usize, LedgerError> {
        validate_project_id(project_id)?;
        if events.is_empty() {
            return Ok(0);
        }

        let tx = self
            .conn
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        let verify_res = verify_on_conn(&tx, project_id);
        if !verify_res.valid {
            return Err(LedgerError::Integrity(format!(
                "Existing ledger invalid before import: {}",
                verify_res.errors.join("; ")
            )));
        }
        let existing_events = replay_on_conn(&tx, project_id, 1)?;
        let mut seen_ids: HashSet<String> =
            existing_events.iter().map(|e| e.event_id.clone()).collect();
        let mut seen_idem: HashSet<String> = existing_events
            .iter()
            .filter_map(|e| e.idempotency_key.clone())
            .collect();
        let mut expected_prev_hash = if verify_res.last_sequence == 0 {
            String::new()
        } else {
            verify_res.last_event_hash
        };

        let mut sorted = events.to_vec();
        sorted.sort_by_key(|e| e.sequence.get());

        let mut prepared = Vec::with_capacity(sorted.len());
        for (expected_seq, ev) in (verify_res.last_sequence + 1..).zip(sorted) {
            if let Some(ref idem) = ev.idempotency_key
                && !seen_idem.insert(idem.clone())
            {
                return Err(LedgerError::IdempotencyConflict(format!(
                    "Duplicate idempotency_key in import: '{idem}'"
                )));
            }
            let (ev_json, fp) = validate_import_candidate(
                project_id,
                &ev,
                expected_seq,
                &expected_prev_hash,
                &mut seen_ids,
                allow_governance,
            )?;
            expected_prev_hash.clone_from(&ev.event_hash);
            prepared.push((ev, ev_json, fp));
        }

        for (ev, ev_json, fp) in &prepared {
            insert_event_row(&tx, ev, ev_json, fp)?;
        }
        tx.commit()?;
        Ok(prepared.len())
    }

    /// Import one or more JSONL files (rotated + active) into SQLite atomically.
    pub fn import_jsonl_files(
        &mut self,
        project_id: &str,
        files: &[&Path],
        allow_governance: bool,
    ) -> Result<usize, LedgerError> {
        let mut parsed = Vec::new();
        for path in files {
            let content = fs::read_to_string(path)?;
            for line in content.split('\n') {
                let raw = line.trim();
                if raw.is_empty() {
                    continue;
                }
                let ev: ProjectEvent = serde_json::from_str(raw)
                    .map_err(|e| LedgerError::Integrity(format!("Malformed JSONL event: {e}")))?;
                parsed.push(ev);
            }
        }
        self.import_batch(project_id, &parsed, allow_governance)
    }

    /// Verify the full cryptographic hash chain and schema compliance in SQLite.
    #[must_use]
    pub fn verify(&self, project_id: &str) -> LedgerVerificationResult {
        if let Err(e) = validate_project_id(project_id) {
            return LedgerVerificationResult {
                valid: false,
                event_count: 0,
                last_sequence: 0,
                last_event_hash: String::new(),
                errors: vec![e.to_string()],
            };
        }

        verify_on_conn(&self.conn, project_id)
    }

    /// Deterministically replay events starting from `from_sequence`.
    pub fn replay(
        &self,
        project_id: &str,
        from_sequence: u64,
    ) -> Result<Vec<ProjectEvent>, LedgerError> {
        replay_on_conn(&self.conn, project_id, from_sequence)
    }

    /// Read and cryptographically verify events within a single SQLite snapshot transaction.
    pub fn read_verified_replay(
        &self,
        project_id: &str,
        from_sequence: u64,
    ) -> Result<VerifiedReplayBatch, LedgerError> {
        let tx = self.conn.unchecked_transaction()?;
        let res = verify_on_conn(&tx, project_id);
        if !res.valid {
            return Err(LedgerError::Integrity(format!(
                "Ledger verification failed: {}",
                res.errors.join("; ")
            )));
        }
        let events = replay_on_conn(&tx, project_id, from_sequence)?;
        tx.finish()?;
        let head_event_hash = events
            .last()
            .map_or_else(String::new, |e| e.event_hash.clone());
        let to_sequence = events
            .last()
            .map_or(from_sequence, |e| e.sequence.get())
            .max(from_sequence);
        let receipt = TrustedReplayReceipt {
            project_id: project_id.to_owned(),
            ledger_path: self.ledger_path.clone(),
            from_sequence,
            to_sequence,
            event_count: u64::try_from(events.len()).unwrap_or(u64::MAX),
            head_event_hash,
            verified: true,
            replayed_at: Timestamp::now().to_string(),
        };
        Ok(VerifiedReplayBatch { receipt, events })
    }

    /// Fail-closed verification that a caller-supplied `VerifiedReplayBatch` matches the canonical ledger.
    ///
    /// `TrustedReplayReceipt` is audit metadata only, never a bearer credential.
    pub fn verify_replay_batch_against_ledger(
        &self,
        batch: &VerifiedReplayBatch,
    ) -> Result<bool, LedgerError> {
        if !batch.receipt.verified || batch.events.is_empty() {
            return Ok(false);
        }
        let project_id = &batch.receipt.project_id;
        if validate_project_id(project_id).is_err() {
            return Ok(false);
        }
        if batch.receipt.ledger_path != self.ledger_path {
            return Ok(false);
        }
        if batch.events.iter().any(|e| e.project_id != *project_id) {
            return Ok(false);
        }
        let expected_count = u64::try_from(batch.events.len()).unwrap_or(u64::MAX);
        if batch.receipt.event_count != expected_count {
            return Ok(false);
        }
        let (Some(first), Some(last)) = (batch.events.first(), batch.events.last()) else {
            return Ok(false);
        };
        if first.sequence.get() != batch.receipt.from_sequence
            || last.sequence.get() != batch.receipt.to_sequence
            || last.event_hash != batch.receipt.head_event_hash
        {
            return Ok(false);
        }

        let canonical = self.read_verified_replay(project_id, batch.receipt.from_sequence)?;
        if canonical.receipt.project_id != batch.receipt.project_id
            || canonical.receipt.ledger_path != batch.receipt.ledger_path
            || canonical.receipt.from_sequence != batch.receipt.from_sequence
            || canonical.receipt.to_sequence != batch.receipt.to_sequence
            || canonical.receipt.event_count != batch.receipt.event_count
            || canonical.receipt.head_event_hash != batch.receipt.head_event_hash
            || !canonical.receipt.verified
            || canonical.events.len() != batch.events.len()
        {
            return Ok(false);
        }

        for (canon_ev, cand_ev) in canonical.events.iter().zip(&batch.events) {
            let canon_val = serde_json::to_value(canon_ev)
                .map_err(|e| LedgerError::Serialization(e.to_string()))?;
            let cand_val = serde_json::to_value(cand_ev)
                .map_err(|e| LedgerError::Serialization(e.to_string()))?;
            if canonical_json_dumps(&canon_val)? != canonical_json_dumps(&cand_val)? {
                return Ok(false);
            }
        }
        Ok(true)
    }
}

struct SqlEventRow {
    seq: i64,
    event_id: String,
    event_json: String,
    payload_digest: String,
    prev_event_hash: String,
    event_hash: String,
    idempotency_key: Option<String>,
}

fn verify_on_conn(conn: &Connection, project_id: &str) -> LedgerVerificationResult {
    let mut stmt = match conn.prepare(
        "SELECT sequence, event_id, event_json, payload_digest,
                prev_event_hash, event_hash, idempotency_key
         FROM events WHERE project_id = ?1 ORDER BY sequence ASC",
    ) {
        Ok(s) => s,
        Err(e) => {
            return LedgerVerificationResult {
                valid: false,
                event_count: 0,
                last_sequence: 0,
                last_event_hash: String::new(),
                errors: vec![e.to_string()],
            };
        }
    };

    let rows = match stmt.query_map(params![project_id], |row| {
        Ok(SqlEventRow {
            seq: row.get(0)?,
            event_id: row.get(1)?,
            event_json: row.get(2)?,
            payload_digest: row.get(3)?,
            prev_event_hash: row.get(4)?,
            event_hash: row.get(5)?,
            idempotency_key: row.get(6)?,
        })
    }) {
        Ok(r) => r,
        Err(e) => {
            return LedgerVerificationResult {
                valid: false,
                event_count: 0,
                last_sequence: 0,
                last_event_hash: String::new(),
                errors: vec![e.to_string()],
            };
        }
    };

    let mut lines = Vec::new();
    let mut col_rows = Vec::new();
    for row_res in rows {
        match row_res {
            Ok(r) => {
                lines.push(("sqlite".to_owned(), r.event_json.clone()));
                col_rows.push(r);
            }
            Err(e) => {
                return LedgerVerificationResult {
                    valid: false,
                    event_count: 0,
                    last_sequence: 0,
                    last_event_hash: String::new(),
                    errors: vec![e.to_string()],
                };
            }
        }
    }
    let mut res = verify_serialized_records(project_id, &lines);
    for (idx, row) in col_rows.iter().enumerate() {
        if let Ok(ev) = serde_json::from_str::<ProjectEvent>(&row.event_json)
            && (i64::try_from(ev.sequence.get()).ok() != Some(row.seq)
                || ev.event_id != row.event_id
                || ev.payload_digest != row.payload_digest
                || ev.prev_event_hash != row.prev_event_hash
                || ev.event_hash != row.event_hash
                || ev.idempotency_key != row.idempotency_key)
        {
            res.valid = false;
            res.errors.push(format!(
                "sqlite:{}: SQL index column mismatch with canonical event envelope",
                idx + 1
            ));
        }
    }
    res
}

fn replay_on_conn(
    conn: &Connection,
    project_id: &str,
    from_sequence: u64,
) -> Result<Vec<ProjectEvent>, LedgerError> {
    validate_project_id(project_id)?;
    let mut stmt = conn.prepare(
        "SELECT event_json FROM events
         WHERE project_id = ?1 AND sequence >= ?2
         ORDER BY sequence ASC",
    )?;
    let min_seq = i64::try_from(from_sequence).unwrap_or(i64::MAX);
    let rows = stmt.query_map(params![project_id, min_seq], |row| row.get::<_, String>(0))?;
    let mut events = Vec::new();
    for row_res in rows {
        let json_str = row_res?;
        let ev: ProjectEvent =
            serde_json::from_str(&json_str).map_err(|e| LedgerError::Integrity(e.to_string()))?;
        events.push(ev);
    }
    Ok(events)
}

fn build_sealed_event(
    cmd: AppendCommand,
    verify_res: &LedgerVerificationResult,
) -> Result<ProjectEvent, LedgerError> {
    let new_seq_u64 = verify_res.last_sequence + 1;
    let new_seq = NonZeroU64::new(new_seq_u64)
        .ok_or_else(|| LedgerError::Integrity("sequence overflow".to_owned()))?;
    let prev_event_hash = if new_seq_u64 == 1 {
        String::new()
    } else {
        verify_res.last_event_hash.clone()
    };
    let timestamp = cmd
        .timestamp
        .unwrap_or_else(|| Timestamp::now().to_string());
    let event_id = match (cmd.event_id, cmd.idempotency_key.as_deref()) {
        (Some(eid), _) => eid,
        (None, Some(ik)) => generate_deterministic_event_id(&cmd.project_id, ik),
        (None, None) => {
            let raw_seed = format!("{}:{new_seq_u64}:{timestamp}:{}", cmd.project_id, cmd.actor);
            let suffix = &sha256_hex(raw_seed.as_bytes())[..12];
            format!("evt_{}_{new_seq_u64}_{suffix}", cmd.project_id)
        }
    };
    let payload_digest = compute_payload_digest(&cmd.payload)?;
    let mut event = ProjectEvent {
        event_id,
        schema_version: PROJECT_SCHEMA_VERSION.to_owned(),
        project_id: cmd.project_id,
        sequence: new_seq,
        timestamp,
        actor: cmd.actor,
        source: cmd.source,
        session_id: cmd.session_id,
        event_type: cmd.event_type,
        payload: cmd.payload,
        payload_digest,
        prev_event_hash,
        event_hash: String::new(),
        artifact_refs: cmd.artifact_refs,
        evidence_refs: cmd.evidence_refs,
        correlation_id: cmd.correlation_id,
        causation_id: cmd.causation_id,
        idempotency_key: cmd.idempotency_key,
    };
    event.event_hash = compute_event_hash(&event)?;
    event.validate_schema()?;
    Ok(event)
}

fn validate_import_candidate(
    project_id: &str,
    ev: &ProjectEvent,
    expected_seq: u64,
    expected_prev_hash: &str,
    seen_ids: &mut HashSet<String>,
    allow_governance: bool,
) -> Result<(String, String), LedgerError> {
    ev.validate_schema()?;
    if !allow_governance && ev.event_type.is_governance() {
        return Err(LedgerError::PermissionDenied(format!(
            "Generic import rejects governance-bearing event '{}'",
            ev.event_type.as_str()
        )));
    }
    if ev.project_id != project_id {
        return Err(LedgerError::Validation(format!(
            "Import project_id mismatch: expected '{project_id}', got '{}'",
            ev.project_id
        )));
    }
    if !seen_ids.insert(ev.event_id.clone()) {
        return Err(LedgerError::Validation(format!(
            "Duplicate event_id in import: '{}'",
            ev.event_id
        )));
    }
    if ev.sequence.get() != expected_seq {
        return Err(LedgerError::Validation(format!(
            "Import sequence gap: expected {expected_seq}, got {}",
            ev.sequence
        )));
    }
    if ev.prev_event_hash != expected_prev_hash {
        return Err(LedgerError::Validation(format!(
            "Import hash gap: expected '{expected_prev_hash}', got '{}'",
            ev.prev_event_hash
        )));
    }
    if ev.payload_digest != compute_payload_digest(&ev.payload)? {
        return Err(LedgerError::Integrity(format!(
            "Payload digest mismatch in imported event {}",
            ev.event_id
        )));
    }
    if ev.event_hash != compute_event_hash(ev)? {
        return Err(LedgerError::Integrity(format!(
            "Event hash mismatch in imported event {}",
            ev.event_id
        )));
    }
    let ev_val = serde_json::to_value(ev).map_err(|e| LedgerError::Serialization(e.to_string()))?;
    let ev_json = canonical_json_dumps(&ev_val)?;
    let fp = compute_command_fingerprint(&CommandFingerprintInput {
        actor: &ev.actor,
        event_type: ev.event_type.as_str(),
        payload: &ev.payload,
        artifact_refs: &ev.artifact_refs,
        evidence_refs: &ev.evidence_refs,
        source: Some(ev.source.as_str()),
        session_id: ev.session_id.as_deref(),
        correlation_id: ev.correlation_id.as_deref(),
        causation_id: ev.causation_id.as_deref(),
    })?;
    Ok((ev_json, fp))
}

fn insert_event_row(
    tx: &rusqlite::Transaction<'_>,
    ev: &ProjectEvent,
    ev_json: &str,
    fp: &str,
) -> Result<(), LedgerError> {
    tx.execute(
        "INSERT INTO events (
            project_id, sequence, event_id, event_json, payload_digest,
            prev_event_hash, event_hash, idempotency_key, command_fingerprint
         ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
        params![
            &ev.project_id,
            i64::try_from(ev.sequence.get()).unwrap_or(i64::MAX),
            &ev.event_id,
            ev_json,
            &ev.payload_digest,
            &ev.prev_event_hash,
            &ev.event_hash,
            &ev.idempotency_key,
            fp,
        ],
    )?;
    Ok(())
}

/// Verify an ordered list of JSONL files (`events_000001.jsonl`, ..., `events.jsonl`).
#[must_use]
pub fn verify_jsonl_files(project_id: &str, files: &[&Path]) -> LedgerVerificationResult {
    if let Err(e) = validate_project_id(project_id) {
        return LedgerVerificationResult {
            valid: false,
            event_count: 0,
            last_sequence: 0,
            last_event_hash: String::new(),
            errors: vec![e.to_string()],
        };
    }

    let mut records = Vec::new();
    for path in files {
        let name = path.file_name().map_or_else(
            || "events.jsonl".to_owned(),
            |s| s.to_string_lossy().into_owned(),
        );
        match fs::read_to_string(path) {
            Ok(content) => {
                for line in content.split('\n') {
                    let raw = line.trim();
                    if raw.is_empty() {
                        continue;
                    }
                    records.push((name.clone(), raw.to_owned()));
                }
            }
            Err(e) => {
                return LedgerVerificationResult {
                    valid: false,
                    event_count: 0,
                    last_sequence: 0,
                    last_event_hash: String::new(),
                    errors: vec![format!("{name}: Unable to read event file: {e}")],
                };
            }
        }
    }
    verify_serialized_records(project_id, &records)
}

fn verify_serialized_records(
    project_id: &str,
    records: &[(String, String)],
) -> LedgerVerificationResult {
    let mut errors = Vec::new();
    let mut event_count: u64 = 0;
    let mut expected_sequence: u64 = 1;
    let mut expected_prev_hash = String::new();
    let mut seen_event_ids = HashSet::new();
    let mut last_event_hash = String::new();
    let mut last_sequence: u64 = 0;

    for (idx, (source_name, raw)) in records.iter().enumerate() {
        let line_num = idx + 1;
        event_count += 1;

        let Ok(data) = serde_json::from_str::<serde_json::Value>(raw) else {
            errors.push(format!("{source_name}:{line_num}: Malformed JSON"));
            continue;
        };
        let Ok(event) = serde_json::from_value::<ProjectEvent>(data) else {
            errors.push(format!("{source_name}:{line_num}: Schema validation error"));
            continue;
        };
        if let Err(e) = event.validate_schema() {
            errors.push(format!(
                "{source_name}:{line_num}: Schema validation error: {e}"
            ));
            continue;
        }
        if event.project_id != project_id {
            errors.push(format!(
                "{source_name}:{line_num}: Project ID mismatch: expected '{project_id}', got '{}'",
                event.project_id
            ));
        }
        if !seen_event_ids.insert(event.event_id.clone()) {
            errors.push(format!(
                "{source_name}:{line_num}: Duplicate event_id '{}'",
                event.event_id
            ));
        }
        if event.sequence.get() != expected_sequence {
            errors.push(format!(
                "{source_name}:{line_num}: Broken sequence: expected {expected_sequence}, got {}",
                event.sequence
            ));
        }
        if event.prev_event_hash != expected_prev_hash {
            errors.push(format!(
                "{source_name}:{line_num}: Broken prev_event_hash: expected '{expected_prev_hash}', got '{}'",
                event.prev_event_hash
            ));
        }
        if let Ok(expected_pd) = compute_payload_digest(&event.payload)
            && event.payload_digest != expected_pd
        {
            errors.push(format!(
                "{source_name}:{line_num}: Payload digest mismatch for {}: expected '{expected_pd}', got '{}'",
                event.event_id, event.payload_digest
            ));
        }
        if let Ok(expected_eh) = compute_event_hash(&event)
            && event.event_hash != expected_eh
        {
            errors.push(format!(
                "{source_name}:{line_num}: Event hash mismatch for {}: expected '{expected_eh}', got '{}'",
                event.event_id, event.event_hash
            ));
        }

        expected_sequence = event.sequence.get() + 1;
        expected_prev_hash.clone_from(&event.event_hash);
        last_sequence = event.sequence.get();
        last_event_hash = event.event_hash;
    }

    LedgerVerificationResult {
        valid: errors.is_empty(),
        event_count,
        last_sequence,
        last_event_hash,
        errors,
    }
}

fn rewrite_clean_prefix(file_path: &Path, clean_bytes: &[u8]) -> Result<(), LedgerError> {
    use std::sync::atomic::{AtomicU64, Ordering};
    static TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

    let parent = file_path.parent().unwrap_or_else(|| Path::new("."));
    let seq = TMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_path = parent.join(format!(".power_recover_{}_{seq}.tmp", std::process::id()));
    let write_res = (|| -> Result<(), LedgerError> {
        let mut f_out = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&tmp_path)?;
        if !clean_bytes.is_empty() {
            f_out.write_all(clean_bytes)?;
        }
        f_out.flush()?;
        f_out.sync_all()?;
        Ok(())
    })();
    if let Err(err) = write_res {
        let _ = fs::remove_file(&tmp_path);
        return Err(err);
    }
    if fs::symlink_metadata(file_path)?.file_type().is_symlink() {
        let _ = fs::remove_file(&tmp_path);
        return Err(LedgerError::Validation(format!(
            "Ledger file became a symlink during recovery: {}",
            file_path.display()
        )));
    }
    if let Err(err) = fs::rename(&tmp_path, file_path) {
        let _ = fs::remove_file(&tmp_path);
        return Err(err.into());
    }
    Ok(())
}

/// Detect and truncate incomplete trailing bytes without `\n` at EOF.
///
/// If the file ends with `\n`, every record line is complete; any corruption
/// returns `LedgerError::Integrity` WITHOUT modifying the file.
pub fn recover_torn_tail(file_path: &Path) -> Result<usize, LedgerError> {
    if !file_path.exists() {
        return Ok(0);
    }
    let meta = fs::symlink_metadata(file_path)?;
    if meta.file_type().is_symlink() {
        return Err(LedgerError::Validation(format!(
            "Ledger file must not be a symlink: {}",
            file_path.display()
        )));
    }
    if meta.len() == 0 {
        return Ok(0);
    }

    let mut content = Vec::new();
    File::open(file_path)?.read_to_end(&mut content)?;
    if content.is_empty() {
        return Ok(0);
    }

    if !content.ends_with(b"\n") {
        let valid_len = content
            .iter()
            .rposition(|&b| b == b'\n')
            .map_or(0, |idx| idx + 1);
        rewrite_clean_prefix(file_path, &content[..valid_len])?;
        return Ok(content.len() - valid_len);
    }

    let text = String::from_utf8_lossy(&content);
    let lines: Vec<&str> = text
        .split('\n')
        .filter(|ln| !ln.trim().is_empty())
        .collect();
    if lines.is_empty() {
        return Ok(0);
    }

    let last_line = lines[lines.len() - 1].trim();
    let event: ProjectEvent = serde_json::from_str(last_line).map_err(|e| {
        LedgerError::Integrity(format!(
            "Corruption detected in complete record (malformed JSON/schema): {e}"
        ))
    })?;
    event.validate_schema().map_err(|e| {
        LedgerError::Integrity(format!(
            "Corruption detected in complete record (schema violation): {e}"
        ))
    })?;

    let calc_pd = compute_payload_digest(&event.payload)?;
    if event.payload_digest != calc_pd {
        return Err(LedgerError::Integrity(format!(
            "Corruption detected in complete record (payload digest mismatch): {} != {calc_pd}",
            event.payload_digest
        )));
    }
    let calc_eh = compute_event_hash(&event)?;
    if event.event_hash != calc_eh {
        return Err(LedgerError::Integrity(format!(
            "Corruption detected in complete record (event hash mismatch): {} != {calc_eh}",
            event.event_hash
        )));
    }

    if lines.len() > 1 {
        let prev_line = lines[lines.len() - 2].trim();
        let prev_event: ProjectEvent = serde_json::from_str(prev_line).map_err(|e| {
            LedgerError::Integrity(format!(
                "Corruption detected in preceding complete record: {e}"
            ))
        })?;
        if event.sequence.get() != prev_event.sequence.get() + 1 {
            return Err(LedgerError::Integrity(format!(
                "Corruption detected in complete record (broken sequence: {} != {})",
                event.sequence,
                prev_event.sequence.get() + 1
            )));
        }
        if event.prev_event_hash != prev_event.event_hash {
            return Err(LedgerError::Integrity(
                "Corruption detected in complete record (broken prev_event_hash)".to_owned(),
            ));
        }
    }

    Ok(0)
}
