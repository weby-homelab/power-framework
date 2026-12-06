//! Constrained Linux execution broker (`power-broker`): Policy -> Landlock Sandbox -> Redaction -> Ledger Audit.

pub mod broker;
pub mod policy;
pub mod redaction;
pub mod sandbox;
pub mod ssrf;

pub use broker::ExecutionBroker;
pub use policy::{PolicyRegistry, ValidatedExecutionPlan};
pub use redaction::{collect_parent_sensitive_values, is_sensitive_key, redact_text};
pub use sandbox::{SandboxMode, SandboxOutput, detect_optional_wrappers, run_sandboxed};
pub use ssrf::{
    ValidatedRemoteUrl, is_unsafe_ip, validate_and_pin_url, validate_redirect_target,
    validate_url_syntax_and_literal,
};

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Errors raised by `power-broker` policy, sandboxing, SSRF, or audit boundaries.
#[derive(Debug, Error)]
pub enum BrokerError {
    #[error("policy denied: {0}")]
    PolicyDenied(String),
    #[error("ssrf denied: {0}")]
    SsrfDenied(String),
    #[error("sandbox failure: {0}")]
    Sandbox(String),
    #[error("audit failure: {0}")]
    Audit(String),
}

/// Network isolation mode for brokered subprocess execution.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum NetworkPolicy {
    Deny,
    Allowlist,
}

/// Broker admission outcome.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum BrokerDecision {
    Allow,
    Deny,
}

/// Active Linux sandbox backend selected by `power-broker`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub enum SandboxBackend {
    #[serde(rename = "landlock+systemd-run")]
    LandlockSystemdRun,
    #[serde(rename = "landlock+bwrap")]
    LandlockBwrap,
    #[serde(rename = "landlock+rlimit")]
    LandlockRlimit,
    #[serde(rename = "policy-denied")]
    PolicyDenied,
}

/// Capability profile validated against `contracts/broker_exec.schema.json`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct BrokerCapabilityProfile {
    pub profile_id: String,
    pub allowed_commands: Vec<String>,
    pub allowed_read_roots: Vec<String>,
    pub allowed_write_roots: Vec<String>,
    pub network_policy: NetworkPolicy,
    pub allowed_hosts: Vec<String>,
    pub max_timeout_ms: u64,
    pub max_memory_bytes: u64,
    pub max_pids: u32,
}

/// Execution request validated against `contracts/broker_exec.schema.json`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct BrokerExecRequest {
    pub request_id: String,
    pub actor: String,
    pub capability_profile: String,
    pub command: String,
    pub args: Vec<String>,
    pub working_dir: String,
    pub timeout_ms: u64,
    pub max_memory_bytes: u64,
    pub max_pids: u32,
    pub network_policy: NetworkPolicy,
    pub allowed_hosts: Vec<String>,
    pub trace_id: String,
}

/// Execution result validated against `contracts/broker_exec.schema.json`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct BrokerExecResult {
    pub request_id: String,
    pub decision: BrokerDecision,
    pub denial_reason: Option<String>,
    pub exit_code: Option<i32>,
    pub timed_out: bool,
    pub stdout_redacted: String,
    pub stderr_redacted: String,
    pub redactions_count: u64,
    pub provenance_sha256: String,
    pub sandbox_backend: SandboxBackend,
    pub trace_id: String,
}

/// Audit event emitted to `power-ledger` for every allowed and denied request.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct BrokerAuditEvent {
    pub request_id: String,
    pub actor: String,
    pub capability_profile: String,
    pub command: String,
    pub decision: BrokerDecision,
    pub denial_reason: Option<String>,
    pub exit_code: Option<i32>,
    pub provenance_sha256: String,
    pub trace_id: String,
    pub timestamp: String,
}

#[cfg(test)]
mod tests {
    use super::{
        BrokerAuditEvent, BrokerCapabilityProfile, BrokerDecision, BrokerExecRequest,
        BrokerExecResult, NetworkPolicy, SandboxBackend,
    };
    use serde_json::json;

    fn subschema_validator(def_name: &str) -> jsonschema::Validator {
        let schema_str = include_str!("../../../contracts/broker_exec.schema.json");
        let mut schema_json: serde_json::Value =
            serde_json::from_str(schema_str).expect("valid schema");
        schema_json["$ref"] = json!(format!("#/$defs/{def_name}"));
        jsonschema::validator_for(&schema_json).expect("compile subschema")
    }

    #[test]
    fn all_broker_dtos_validate_against_contract_schema() {
        let trace_id = "0123456789abcdef0123456789abcdef".to_owned();
        let sha = "a".repeat(64);

        let profile = BrokerCapabilityProfile {
            profile_id: "readonly".to_owned(),
            allowed_commands: vec!["/usr/bin/git".to_owned()],
            allowed_read_roots: vec!["/srv/vault".to_owned()],
            allowed_write_roots: Vec::new(),
            network_policy: NetworkPolicy::Deny,
            allowed_hosts: Vec::new(),
            max_timeout_ms: 5000,
            max_memory_bytes: 67_108_864,
            max_pids: 16,
        };
        assert!(
            subschema_validator("BrokerCapabilityProfile")
                .is_valid(&serde_json::to_value(&profile).expect("ser"))
        );

        let req = BrokerExecRequest {
            request_id: "req_1".to_owned(),
            actor: "agent:test".to_owned(),
            capability_profile: "readonly".to_owned(),
            command: "/usr/bin/true".to_owned(),
            args: Vec::new(),
            working_dir: "/tmp".to_owned(),
            timeout_ms: 5000,
            max_memory_bytes: 67_108_864,
            max_pids: 16,
            network_policy: NetworkPolicy::Deny,
            allowed_hosts: Vec::new(),
            trace_id: trace_id.clone(),
        };
        assert!(
            subschema_validator("BrokerExecRequest")
                .is_valid(&serde_json::to_value(&req).expect("ser"))
        );

        let res = BrokerExecResult {
            request_id: "req_1".to_owned(),
            decision: BrokerDecision::Allow,
            denial_reason: None,
            exit_code: Some(0),
            timed_out: false,
            stdout_redacted: String::new(),
            stderr_redacted: String::new(),
            redactions_count: 0,
            provenance_sha256: sha.clone(),
            sandbox_backend: SandboxBackend::LandlockSystemdRun,
            trace_id: trace_id.clone(),
        };
        assert!(
            subschema_validator("BrokerExecResult")
                .is_valid(&serde_json::to_value(&res).expect("ser"))
        );

        let audit = BrokerAuditEvent {
            request_id: "req_1".to_owned(),
            actor: "agent:test".to_owned(),
            capability_profile: "readonly".to_owned(),
            command: "/usr/bin/true".to_owned(),
            decision: BrokerDecision::Deny,
            denial_reason: Some("forbidden".to_owned()),
            exit_code: None,
            provenance_sha256: sha,
            trace_id,
            timestamp: "2026-12-06T00:00:00Z".to_owned(),
        };
        assert!(
            subschema_validator("BrokerAuditEvent")
                .is_valid(&serde_json::to_value(&audit).expect("ser"))
        );

        let root_schema: serde_json::Value =
            serde_json::from_str(include_str!("../../../contracts/broker_exec.schema.json"))
                .expect("root schema");
        let root_validator = jsonschema::validator_for(&root_schema).expect("root validator");
        assert!(!root_validator.is_valid(&json!({})));
    }
}
