//! Broker facade combining Policy -> Sandbox -> Redaction -> Ledger Audit.

use std::sync::{Arc, Mutex};

use jiff::Timestamp;
use power_ledger::canonical_json::{canonical_json_bytes, sha256_hex};
use power_ledger::models::{AppendCommand, CanonicalEventType};
use power_ledger::store::SqliteLedgerStore;
use serde_json::{Map, Value};

use crate::policy::PolicyRegistry;
use crate::redaction::{collect_parent_sensitive_values, redact_text};
use crate::sandbox::{SandboxMode, run_sandboxed};
use crate::{
    BrokerAuditEvent, BrokerDecision, BrokerError, BrokerExecRequest, BrokerExecResult,
    SandboxBackend,
};

/// Constrained execution broker enforcing capability profiles, Linux isolation,
/// secret redaction, and mandatory canonical ledger auditing.
pub struct ExecutionBroker {
    registry: PolicyRegistry,
    ledger: Option<Arc<Mutex<SqliteLedgerStore>>>,
    project_id: String,
    extra_secrets: Vec<String>,
    sandbox_mode: SandboxMode,
}

impl ExecutionBroker {
    /// Construct a broker backed by an existing policy registry and canonical ledger store.
    #[must_use]
    pub fn new(
        registry: PolicyRegistry,
        ledger: Arc<Mutex<SqliteLedgerStore>>,
        project_id: impl Into<String>,
    ) -> Self {
        Self {
            registry,
            ledger: Some(ledger),
            project_id: project_id.into(),
            extra_secrets: collect_parent_sensitive_values(),
            sandbox_mode: SandboxMode::Auto,
        }
    }

    /// Construct a standalone broker (without ledger persistence) for isolated tests/utilities.
    #[must_use]
    pub fn standalone(registry: PolicyRegistry) -> Self {
        Self {
            registry,
            ledger: None,
            project_id: "prj_broker_audit".to_owned(),
            extra_secrets: collect_parent_sensitive_values(),
            sandbox_mode: SandboxMode::Auto,
        }
    }

    /// Register additional sensitive literal values to scrub from child output and audit logs.
    pub fn add_sensitive_literals<I, S>(&mut self, secrets: I)
    where
        I: IntoIterator<Item = S>,
        S: Into<String>,
    {
        for s in secrets {
            let val = s.into();
            if val.len() >= 4 {
                self.extra_secrets.push(val);
            }
        }
    }

    /// Set the sandbox wrapper preference (`Auto` selects native `LandlockRlimit`).
    pub fn set_sandbox_mode(&mut self, mode: SandboxMode) {
        self.sandbox_mode = mode;
    }

    /// Access the policy registry.
    #[must_use]
    pub const fn registry(&self) -> &PolicyRegistry {
        &self.registry
    }

    /// Validate, execute inside Linux sandbox, redact outputs, and emit a ledger audit event.
    pub async fn execute(&self, req: &BrokerExecRequest) -> Result<BrokerExecResult, BrokerError> {
        let safe_req_id = sanitize_bounded_id(&req.request_id, 128, "req_invalid");
        let safe_trace_id = sanitize_trace_id(&req.trace_id);
        let plan = match self.registry.validate_request(req) {
            Ok(plan) => plan,
            Err(err) => {
                let (redacted_reason, reason_count) =
                    redact_text(&err.to_string(), &self.extra_secrets);
                let prov_sha = compute_provenance_sha256(req, "", "", None)?;
                let result = BrokerExecResult {
                    request_id: safe_req_id.clone(),
                    decision: BrokerDecision::Deny,
                    denial_reason: Some(redacted_reason),
                    exit_code: None,
                    timed_out: false,
                    stdout_redacted: String::new(),
                    stderr_redacted: String::new(),
                    redactions_count: reason_count,
                    provenance_sha256: prov_sha,
                    sandbox_backend: SandboxBackend::PolicyDenied,
                    trace_id: safe_trace_id.clone(),
                };
                self.emit_audit_event(req, &result)?;
                tracing::warn!(
                    trace_id = %safe_trace_id,
                    request_id = %safe_req_id,
                    actor = %sanitize_actor(&req.actor, &self.extra_secrets),
                    "broker execution denied by policy"
                );
                return Ok(result);
            }
        };

        let raw_out = run_sandboxed(
            &plan,
            &req.args,
            req.timeout_ms,
            req.max_memory_bytes,
            req.max_pids,
            req.network_policy,
            self.sandbox_mode,
        )
        .await?;

        let (stdout_redacted, out_redactions) = redact_text(&raw_out.stdout, &self.extra_secrets);
        let (stderr_redacted, err_redactions) = redact_text(&raw_out.stderr, &self.extra_secrets);
        let total_redactions = out_redactions + err_redactions;
        let provenance_sha256 =
            compute_provenance_sha256(req, &stdout_redacted, &stderr_redacted, raw_out.exit_code)?;

        let result = BrokerExecResult {
            request_id: req.request_id.clone(),
            decision: BrokerDecision::Allow,
            denial_reason: if raw_out.timed_out {
                Some(format!("Process exceeded timeout of {}ms", req.timeout_ms))
            } else {
                None
            },
            exit_code: raw_out.exit_code,
            timed_out: raw_out.timed_out,
            stdout_redacted,
            stderr_redacted,
            redactions_count: total_redactions,
            provenance_sha256,
            sandbox_backend: raw_out.backend,
            trace_id: req.trace_id.clone(),
        };

        self.emit_audit_event(req, &result)?;
        tracing::info!(
            trace_id = %safe_trace_id,
            request_id = %safe_req_id,
            exit_code = ?result.exit_code,
            timed_out = result.timed_out,
            redactions = result.redactions_count,
            "broker execution completed"
        );
        Ok(result)
    }

    fn emit_audit_event(
        &self,
        req: &BrokerExecRequest,
        res: &BrokerExecResult,
    ) -> Result<(), BrokerError> {
        let Some(ref ledger_arc) = self.ledger else {
            return Ok(());
        };
        let (safe_cmd_raw, _) = redact_text(&req.command, &self.extra_secrets);
        let safe_cmd = if safe_cmd_raw.trim().is_empty() {
            "<empty>".to_owned()
        } else {
            safe_cmd_raw
        };
        let safe_actor = sanitize_actor(&req.actor, &self.extra_secrets);
        let safe_profile = sanitize_bounded_id(&req.capability_profile, 64, "invalid");
        let audit = BrokerAuditEvent {
            request_id: res.request_id.clone(),
            actor: safe_actor.clone(),
            capability_profile: safe_profile,
            command: safe_cmd,
            decision: res.decision,
            denial_reason: res.denial_reason.clone(),
            exit_code: res.exit_code,
            provenance_sha256: res.provenance_sha256.clone(),
            trace_id: res.trace_id.clone(),
            timestamp: Timestamp::now().to_string(),
        };
        let audit_val = serde_json::to_value(&audit)
            .map_err(|e| BrokerError::Audit(format!("Audit serialize error: {e}")))?;
        let payload: Map<String, Value> = match audit_val {
            Value::Object(m) => m,
            _ => {
                return Err(BrokerError::Audit(
                    "Audit event did not serialize as JSON object".to_owned(),
                ));
            }
        };

        let mut store = ledger_arc
            .lock()
            .map_err(|_| BrokerError::Audit("Ledger mutex poisoned".to_owned()))?;
        let cmd = AppendCommand {
            project_id: self.project_id.clone(),
            event_type: CanonicalEventType::ObservationRecorded,
            payload,
            actor: safe_actor,
            source: "power_broker".to_owned(),
            session_id: None,
            artifact_refs: Vec::new(),
            evidence_refs: Vec::new(),
            correlation_id: Some(res.trace_id.clone()),
            causation_id: Some(res.request_id.clone()),
            idempotency_key: None,
            event_id: None,
            timestamp: None,
        };
        store
            .append(cmd)
            .map_err(|e| BrokerError::Audit(format!("Ledger audit append failed: {e}")))?;
        Ok(())
    }
}

fn sanitize_bounded_id(raw: &str, max_len: usize, fallback: &str) -> String {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed.len() > max_len {
        fallback.to_owned()
    } else {
        trimmed.to_owned()
    }
}

fn sanitize_trace_id(raw: &str) -> String {
    if raw.len() == 32 && raw.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        raw.to_owned()
    } else {
        "0".repeat(32)
    }
}

fn sanitize_actor(raw: &str, extra_secrets: &[String]) -> String {
    let (redacted, _) = redact_text(raw, extra_secrets);
    let trimmed = redacted.trim();
    if trimmed.is_empty() || trimmed.len() > 128 {
        "unknown".to_owned()
    } else {
        trimmed.to_owned()
    }
}

fn compute_provenance_sha256(
    req: &BrokerExecRequest,
    stdout_redacted: &str,
    stderr_redacted: &str,
    exit_code: Option<i32>,
) -> Result<String, BrokerError> {
    let summary = serde_json::json!({
        "request_id": req.request_id,
        "actor": req.actor,
        "capability_profile": req.capability_profile,
        "command": req.command,
        "args": req.args,
        "exit_code": exit_code,
        "stdout_redacted": stdout_redacted,
        "stderr_redacted": stderr_redacted,
        "trace_id": req.trace_id,
    });
    let bytes = canonical_json_bytes(&summary)
        .map_err(|e| BrokerError::Audit(format!("Provenance digest error: {e}")))?;
    Ok(sha256_hex(&bytes))
}
