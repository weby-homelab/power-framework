//! Shared `powerd` control-plane state, W3C `trace_id` propagation,
//! broker auditing through single-writer ledger, and MCP backend dispatch.

use std::collections::BTreeMap;
use std::os::unix::fs::MetadataExt as _;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use jiff::Timestamp;
use power_broker::policy::PolicyRegistry;
use power_broker::{
    BrokerAuditEvent, BrokerCapabilityProfile, BrokerExecRequest, BrokerExecResult,
    ExecutionBroker, NetworkPolicy, collect_parent_sensitive_values, is_sensitive_key, redact_text,
};
use power_ledger::models::{AppendCommand, CanonicalEventType, ProjectEvent};
use power_mcp::{BoxFuture, JsonRpcError, McpBackend, McpDispatcher};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use tokio::sync::broadcast;
use uuid::Uuid;

use crate::knowledge_client::KnowledgeClient;
use crate::ledger_actor::LedgerHandle;
use crate::{
    KnowledgeAuditParams, KnowledgeHealPlanParams, KnowledgeHealthParams, KnowledgeMethodCall,
    KnowledgeQueryParams, KnowledgeSyncParams, SearchMode,
};

const DEFAULT_AUDIT_PROJECT: &str = "prj_control_plane";

/// Runtime configuration passed to `powerd`.
#[derive(Debug, Clone)]
pub struct DaemonConfig {
    pub ledger_db: PathBuf,
    pub uds_socket: PathBuf,
    pub http_bind: Option<String>,
    pub allow_non_loopback: bool,
    pub knowledge_socket: Option<PathBuf>,
    pub capability_token: Option<String>,
    pub web_dir: Option<PathBuf>,
    pub workspace_root: PathBuf,
}

/// Request DTO used for HTTP `/api/v1/projects/{id}/events` and UDS `ledger.append`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ApiAppendRequest {
    pub event_type: String,
    pub actor: String,
    pub payload: Map<String, Value>,
    #[serde(default)]
    pub source: Option<String>,
    #[serde(default)]
    pub idempotency_key: Option<String>,
}

/// Request DTO for HTTP `/api/v1/exec` and UDS `exec`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ApiExecRequest {
    pub capability_profile: String,
    pub command: String,
    #[serde(default)]
    pub args: Vec<String>,
    #[serde(default)]
    pub working_dir: Option<String>,
    pub actor: String,
    #[serde(default)]
    pub timeout_ms: Option<u64>,
    #[serde(default)]
    pub audit_project_id: Option<String>,
}

/// Request DTO for HTTP `/api/v1/search` and UDS `search`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ApiSearchRequest {
    pub vault_root: String,
    pub query: String,
    #[serde(default)]
    pub mode: Option<SearchMode>,
    #[serde(default)]
    pub limit: Option<u16>,
    #[serde(default)]
    pub rerank: Option<bool>,
}

/// Core control-plane state shared across UDS `SO_PEERCRED`, HTTP `/api/v1/*`, `/mcp`, and `/ws/events`.
pub struct ControlPlaneState {
    pub ledger: LedgerHandle,
    pub broker: ExecutionBroker,
    pub knowledge: KnowledgeClient,
    pub capability_token: Option<String>,
    pub allowed_uid: u32,
    pub workspace_root: PathBuf,
    resolve_tokens: Mutex<BTreeMap<String, (String, String)>>,
    extra_secrets: Vec<String>,
}

impl ControlPlaneState {
    /// Initialize state with single-writer ledger, default safe capability profiles, and sidecar client.
    pub fn initialize(config: &DaemonConfig) -> Result<Arc<Self>, String> {
        if config.http_bind.is_some()
            && config
                .capability_token
                .as_deref()
                .map(str::trim)
                .is_none_or(|t| t.len() < 12)
        {
            return Err(
                "http_bind requires a capability_token of at least 12 characters".to_owned(),
            );
        }
        let ledger = LedgerHandle::open(&config.ledger_db).map_err(|e| e.to_string())?;
        let mut registry = PolicyRegistry::new();
        register_default_profiles(&mut registry, &config.workspace_root);
        let broker = ExecutionBroker::standalone(registry);
        let knowledge = KnowledgeClient::new(
            config.knowledge_socket.clone(),
            std::time::Duration::from_secs(5),
        );
        let allowed_uid = std::fs::metadata("/proc/self")
            .map_err(|e| format!("failed to read /proc/self uid: {e}"))?
            .uid();

        Ok(Arc::new(Self {
            ledger,
            broker,
            knowledge,
            capability_token: config.capability_token.clone(),
            allowed_uid,
            workspace_root: config.workspace_root.clone(),
            resolve_tokens: Mutex::new(BTreeMap::new()),
            extra_secrets: collect_parent_sensitive_values(),
        }))
    }

    /// Validate `raw_vault` resolves strictly inside configured `workspace_root`.
    pub fn validate_vault_root(&self, raw_vault: &str) -> Result<PathBuf, String> {
        let ws = std::fs::canonicalize(&self.workspace_root)
            .map_err(|e| format!("workspace_root invalid: {e}"))?;
        let candidate = std::fs::canonicalize(raw_vault)
            .map_err(|e| format!("vault_root '{raw_vault}' invalid: {e}"))?;
        if !candidate.starts_with(&ws) {
            return Err(format!(
                "vault_root '{}' is outside configured workspace_root '{}'",
                candidate.display(),
                ws.display()
            ));
        }
        Ok(candidate)
    }

    /// Subscribe to committed ledger events.
    #[must_use]
    pub fn subscribe_events(&self) -> broadcast::Receiver<ProjectEvent> {
        self.ledger.subscribe()
    }

    /// Health snapshot across ledger, pragmas, and optional `power-knowledge` sidecar.
    pub async fn system_health(&self, trace_id: &str) -> Value {
        let pragmas = self.ledger.pragma_health().await;
        let knowledge = self
            .knowledge
            .call(
                KnowledgeMethodCall::Health(KnowledgeHealthParams {
                    vault_root: Some(self.workspace_root.to_string_lossy().into_owned()),
                }),
                trace_id,
            )
            .await
            .into_json(trace_id);

        match pragmas {
            Ok((jm, sync, fk)) => json!({
                "status": "ok",
                "daemon": "powerd",
                "version": env!("CARGO_PKG_VERSION"),
                "trace_id": trace_id,
                "ledger": {
                    "journal_mode": jm,
                    "synchronous": sync,
                    "foreign_keys": fk
                },
                "knowledge_sidecar": knowledge
            }),
            Err(e) => json!({
                "status": "error",
                "daemon": "powerd",
                "trace_id": trace_id,
                "error": e
            }),
        }
    }

    /// Scrub, bind `trace_id`, and append a canonical event through the single-writer actor.
    pub async fn append_event(
        &self,
        project_id: &str,
        req: ApiAppendRequest,
        trace_id: &str,
    ) -> Result<ProjectEvent, String> {
        let event_type = parse_event_type(&req.event_type)?;
        let caller_source = req
            .source
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty() && !matches!(*s, "power_broker" | "pse_governance"))
            .unwrap_or("powerd")
            .to_owned();
        let sanitized_payload = sanitize_json_map(&req.payload, &self.extra_secrets);
        let cmd = AppendCommand {
            project_id: project_id.to_owned(),
            event_type,
            payload: sanitized_payload,
            actor: redact_text(&req.actor, &self.extra_secrets).0,
            source: caller_source,
            session_id: None,
            artifact_refs: Vec::new(),
            evidence_refs: Vec::new(),
            correlation_id: Some(trace_id.to_owned()),
            causation_id: None,
            idempotency_key: req.idempotency_key,
            event_id: None,
            timestamp: None,
        };
        self.ledger.append(cmd).await
    }

    /// Execute inside `power-broker` sandbox and persist `BrokerAuditEvent` via `LedgerHandle`.
    pub async fn execute_brokered(
        &self,
        req: ApiExecRequest,
        trace_id: &str,
    ) -> Result<BrokerExecResult, String> {
        let req_id = format!("req_{}", Uuid::new_v4().simple());
        let working_dir = req
            .working_dir
            .unwrap_or_else(|| self.workspace_root.to_string_lossy().into_owned());
        let broker_req = BrokerExecRequest {
            request_id: req_id,
            actor: req.actor,
            capability_profile: req.capability_profile,
            command: req.command,
            args: req.args,
            working_dir,
            timeout_ms: req.timeout_ms.unwrap_or(5_000),
            max_memory_bytes: 128 * 1024 * 1024,
            max_pids: 32,
            network_policy: NetworkPolicy::Deny,
            allowed_hosts: Vec::new(),
            trace_id: trace_id.to_owned(),
        };

        let result = self
            .broker
            .execute(&broker_req)
            .await
            .map_err(|e| e.to_string())?;

        let audit_pid = req
            .audit_project_id
            .unwrap_or_else(|| DEFAULT_AUDIT_PROJECT.to_owned());
        self.record_broker_audit(&audit_pid, &broker_req, &result)
            .await?;
        Ok(result)
    }

    async fn record_broker_audit(
        &self,
        project_id: &str,
        req: &BrokerExecRequest,
        res: &BrokerExecResult,
    ) -> Result<(), String> {
        let (safe_cmd, _) = redact_text(&req.command, &self.extra_secrets);
        let audit = BrokerAuditEvent {
            request_id: res.request_id.clone(),
            actor: redact_text(&req.actor, &self.extra_secrets).0,
            capability_profile: req.capability_profile.clone(),
            command: if safe_cmd.trim().is_empty() {
                "<empty>".to_owned()
            } else {
                safe_cmd
            },
            decision: res.decision,
            denial_reason: res.denial_reason.clone(),
            exit_code: res.exit_code,
            provenance_sha256: res.provenance_sha256.clone(),
            trace_id: res.trace_id.clone(),
            timestamp: Timestamp::now().to_string(),
        };
        let Value::Object(payload) = serde_json::to_value(&audit).map_err(|e| e.to_string())?
        else {
            return Err("audit payload did not serialize to object".to_owned());
        };
        let cmd = AppendCommand {
            project_id: project_id.to_owned(),
            event_type: CanonicalEventType::ObservationRecorded,
            payload,
            actor: audit.actor,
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
        self.ledger.append(cmd).await?;
        Ok(())
    }

    /// Build the MCP `2026-07-28` dispatcher bound to this control-plane state.
    #[must_use]
    pub fn mcp_dispatcher(self: &Arc<Self>) -> McpDispatcher<PowerdMcpBackend> {
        McpDispatcher::new(PowerdMcpBackend {
            state: Arc::clone(self),
        })
    }
}

/// Bridge connecting `power-mcp` tool calls to `powerd`'s single-writer actor, broker, and sidecar.
pub struct PowerdMcpBackend {
    state: Arc<ControlPlaneState>,
}

impl McpBackend for PowerdMcpBackend {
    fn call_tool<'a>(
        &'a self,
        tool_name: &'a str,
        arguments: Map<String, Value>,
        trace_id: &'a str,
    ) -> BoxFuture<'a, Result<Value, JsonRpcError>> {
        Box::pin(
            async move { dispatch_mcp_tool(&self.state, tool_name, arguments, trace_id).await },
        )
    }
}

async fn dispatch_mcp_tool(
    state: &ControlPlaneState,
    tool_name: &str,
    arguments: Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    match tool_name {
        "system_health" => Ok(state.system_health(trace_id).await),
        "ledger_append" => handle_mcp_ledger_append(state, arguments, trace_id).await,
        "ledger_verify" => handle_mcp_ledger_verify(state, &arguments, trace_id).await,
        "broker_exec" => handle_mcp_broker_exec(state, arguments, trace_id).await,
        "knowledge_query" => handle_mcp_knowledge_query(state, &arguments, trace_id).await,
        "vault_audit" => handle_mcp_vault_audit(state, &arguments, trace_id).await,
        "task_transition" => handle_mcp_task_transition(state, &arguments, trace_id).await,
        other => Err(rpc_err(-32601, format!("Unknown MCP tool '{other}'"))),
    }
}

async fn handle_mcp_ledger_append(
    state: &ControlPlaneState,
    arguments: Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let project_id = req_str(&arguments, "project_id")?;
    let event_type = req_str(&arguments, "event_type")?;
    let actor = req_str(&arguments, "actor")?;
    let payload = arguments
        .get("payload")
        .and_then(Value::as_object)
        .cloned()
        .ok_or_else(|| rpc_err(-32602, "missing object 'payload'"))?;
    let idempotency_key = arguments
        .get("idempotency_key")
        .and_then(Value::as_str)
        .map(ToOwned::to_owned);
    let ev = state
        .append_event(
            project_id,
            ApiAppendRequest {
                event_type: event_type.to_owned(),
                actor: actor.to_owned(),
                payload,
                source: Some("power_mcp".to_owned()),
                idempotency_key,
            },
            trace_id,
        )
        .await
        .map_err(|e| rpc_err(-32000, e))?;
    serde_json::to_value(ev).map_err(|e| rpc_err(-32603, e.to_string()))
}

async fn handle_mcp_ledger_verify(
    state: &ControlPlaneState,
    arguments: &Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let project_id = req_str(arguments, "project_id")?;
    let include_state = arguments
        .get("include_state")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let ver = state
        .ledger
        .verify(project_id)
        .await
        .map_err(|e| rpc_err(-32000, e))?;
    let mut out = json!({"verification": ver, "trace_id": trace_id});
    if include_state && ver.valid {
        let proj = state
            .ledger
            .historical_state(project_id)
            .await
            .map_err(|e| rpc_err(-32000, e))?;
        out["historical_state"] =
            serde_json::to_value(proj).map_err(|e| rpc_err(-32603, e.to_string()))?;
    }
    Ok(out)
}

async fn handle_mcp_broker_exec(
    state: &ControlPlaneState,
    arguments: Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let profile = req_str(&arguments, "capability_profile")?.to_owned();
    let command = req_str(&arguments, "command")?.to_owned();
    let working_dir = req_str(&arguments, "working_dir")?.to_owned();
    let actor = req_str(&arguments, "actor")?.to_owned();
    let args = arguments
        .get("args")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(ToOwned::to_owned)
                .collect()
        })
        .unwrap_or_default();
    let timeout_ms = arguments.get("timeout_ms").and_then(Value::as_u64);
    let res = state
        .execute_brokered(
            ApiExecRequest {
                capability_profile: profile,
                command,
                args,
                working_dir: Some(working_dir),
                actor,
                timeout_ms,
                audit_project_id: None,
            },
            trace_id,
        )
        .await
        .map_err(|e| rpc_err(-32000, e))?;
    serde_json::to_value(res).map_err(|e| rpc_err(-32603, e.to_string()))
}

async fn handle_mcp_knowledge_query(
    state: &ControlPlaneState,
    arguments: &Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let action = req_str(arguments, "action")?;
    let vault_root = state
        .validate_vault_root(req_str(arguments, "vault_root")?)
        .map_err(|e| rpc_err(-32602, e))?
        .to_string_lossy()
        .into_owned();
    let call = match action {
        "query" => {
            let query = req_str(arguments, "query")?.to_owned();
            let mode = match arguments.get("mode").and_then(Value::as_str) {
                Some("hybrid") => SearchMode::Hybrid,
                _ => SearchMode::Lexical,
            };
            let limit = u16::try_from(
                arguments
                    .get("limit")
                    .and_then(Value::as_u64)
                    .unwrap_or(10)
                    .clamp(1, 100),
            )
            .unwrap_or(10);
            let rerank = arguments
                .get("rerank")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            KnowledgeMethodCall::Query(KnowledgeQueryParams {
                vault_root,
                query,
                mode,
                limit,
                rerank,
            })
        }
        "sync" => KnowledgeMethodCall::Sync(KnowledgeSyncParams {
            vault_root,
            full_rebuild: false,
            with_embeddings: true,
        }),
        other => {
            return Err(rpc_err(
                -32602,
                format!("unknown knowledge action '{other}'"),
            ));
        }
    };
    Ok(state
        .knowledge
        .call(call, trace_id)
        .await
        .into_json(trace_id))
}

async fn handle_mcp_vault_audit(
    state: &ControlPlaneState,
    arguments: &Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let action = req_str(arguments, "action")?;
    let vault_root = state
        .validate_vault_root(req_str(arguments, "vault_root")?)
        .map_err(|e| rpc_err(-32602, e))?
        .to_string_lossy()
        .into_owned();
    let call = match action {
        "audit" => KnowledgeMethodCall::Audit(KnowledgeAuditParams {
            vault_root,
            include_rot: arguments
                .get("include_rot")
                .and_then(Value::as_bool)
                .unwrap_or(false),
        }),
        "heal_plan" => KnowledgeMethodCall::HealPlan(KnowledgeHealPlanParams {
            vault_root,
            apply: arguments
                .get("apply")
                .and_then(Value::as_bool)
                .unwrap_or(false),
        }),
        other => {
            return Err(rpc_err(
                -32602,
                format!("unknown vault_audit action '{other}'"),
            ));
        }
    };
    Ok(state
        .knowledge
        .call(call, trace_id)
        .await
        .into_json(trace_id))
}

async fn handle_mcp_task_transition(
    state: &ControlPlaneState,
    arguments: &Map<String, Value>,
    trace_id: &str,
) -> Result<Value, JsonRpcError> {
    let project_id = req_str(arguments, "project_id")?;
    let task_id = req_str(arguments, "task_id")?;
    let action = req_str(arguments, "action")?;
    match action {
        "status" => Ok(json!({
            "task_id": task_id,
            "project_id": project_id,
            "status": "working",
            "trace_id": trace_id
        })),
        "advance" => {
            let tok = format!("rsv_{}", Uuid::new_v4().simple());
            if let Ok(mut map) = state.resolve_tokens.lock() {
                map.insert(tok.clone(), (project_id.to_owned(), task_id.to_owned()));
            }
            Ok(json!({
                "task_id": task_id,
                "project_id": project_id,
                "trace_id": trace_id,
                "resolve": {
                    "status": "needs_approval",
                    "resolve_token": tok,
                    "prompt": format!("Human approval required to advance {task_id}"),
                    "next_tool": "task_transition"
                }
            }))
        }
        "resolve" => {
            let tok = req_str(arguments, "resolve_token")?;
            let decision = req_str(arguments, "decision")?;
            if !matches!(decision, "approve" | "reject") {
                return Err(rpc_err(-32602, "decision must be 'approve' or 'reject'"));
            }
            let valid = state
                .resolve_tokens
                .lock()
                .ok()
                .and_then(|mut m| m.remove(tok))
                .is_some_and(|(exp_pid, exp_tid)| exp_pid == project_id && exp_tid == task_id);
            if !valid {
                return Err(rpc_err(-32602, "invalid or expired resolve_token"));
            }
            let mut payload = Map::new();
            payload.insert("task_id".to_owned(), Value::String(task_id.to_owned()));
            payload.insert("decision".to_owned(), Value::String(decision.to_owned()));
            payload.insert("resolve_token".to_owned(), Value::String(tok.to_owned()));
            let ev = state
                .append_event(
                    project_id,
                    ApiAppendRequest {
                        event_type: "observation.recorded".to_owned(),
                        actor: "user:human_resolver".to_owned(),
                        payload,
                        source: Some("power_mcp_resolve".to_owned()),
                        idempotency_key: Some(format!("rsv_{tok}")),
                    },
                    trace_id,
                )
                .await
                .map_err(|e| rpc_err(-32000, e))?;
            Ok(json!({
                "task_id": task_id,
                "project_id": project_id,
                "status": if decision == "approve" { "completed" } else { "rejected" },
                "decision": decision,
                "event_id": ev.event_id,
                "trace_id": trace_id
            }))
        }
        other => Err(rpc_err(-32602, format!("unknown task action '{other}'"))),
    }
}

/// Extract a 32-hex W3C `trace_id` from `traceparent` or `X-Trace-Id`, or mint a fresh one.
#[must_use]
pub fn extract_or_generate_trace_id(traceparent: Option<&str>, x_trace_id: Option<&str>) -> String {
    if let Some(tp) = traceparent.map(str::trim) {
        let mut parts = tp.split('-');
        if let (Some(ver), Some(tid), Some(span), Some(flags), None) = (
            parts.next(),
            parts.next(),
            parts.next(),
            parts.next(),
            parts.next(),
        ) && ver == "00"
            && is_32_hex(tid)
            && is_hex_n(span, 16)
            && span.bytes().any(|b| b != b'0')
            && is_hex_n(flags, 2)
        {
            return tid.to_owned();
        }
    }
    if let Some(tid) = x_trace_id.map(str::trim)
        && is_32_hex(tid)
    {
        return tid.to_owned();
    }
    Uuid::new_v4().simple().to_string()
}

fn is_hex_n(s: &str, len: usize) -> bool {
    s.len() == len && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn is_32_hex(s: &str) -> bool {
    is_hex_n(s, 32) && s.bytes().any(|b| b != b'0')
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> Result<&'a str, JsonRpcError> {
    map.get(key)
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
        .ok_or_else(|| rpc_err(-32602, format!("missing non-empty string '{key}'")))
}

fn rpc_err(code: i64, message: impl Into<String>) -> JsonRpcError {
    JsonRpcError {
        code,
        message: message.into(),
        data: None,
    }
}

fn sanitize_json_map(map: &Map<String, Value>, extra: &[String]) -> Map<String, Value> {
    map.iter()
        .map(|(k, v)| {
            if is_sensitive_key(k) {
                (k.clone(), Value::String("[REDACTED]".to_owned()))
            } else {
                (k.clone(), sanitize_json_value(v, extra))
            }
        })
        .collect()
}

fn sanitize_json_value(val: &Value, extra: &[String]) -> Value {
    match val {
        Value::String(s) => Value::String(redact_text(s, extra).0),
        Value::Array(arr) => {
            Value::Array(arr.iter().map(|v| sanitize_json_value(v, extra)).collect())
        }
        Value::Object(obj) => Value::Object(sanitize_json_map(obj, extra)),
        other => other.clone(),
    }
}

fn parse_event_type(raw: &str) -> Result<CanonicalEventType, String> {
    serde_json::from_value(Value::String(raw.to_owned()))
        .map_err(|_| format!("unknown or unsupported event_type '{raw}'"))
}

fn register_default_profiles(reg: &mut PolicyRegistry, workspace_root: &Path) {
    let ws = workspace_root.to_string_lossy().into_owned();
    reg.register(BrokerCapabilityProfile {
        profile_id: "readonly".to_owned(),
        allowed_commands: vec![
            "/bin/sh".to_owned(),
            "/usr/bin/cat".to_owned(),
            "/usr/bin/env".to_owned(),
            "/usr/bin/git".to_owned(),
            "/usr/bin/ls".to_owned(),
        ],
        allowed_read_roots: vec![ws.clone()],
        allowed_write_roots: Vec::new(),
        network_policy: NetworkPolicy::Deny,
        allowed_hosts: Vec::new(),
        max_timeout_ms: 15_000,
        max_memory_bytes: 256 * 1024 * 1024,
        max_pids: 32,
    });
    reg.register(BrokerCapabilityProfile {
        profile_id: "workspace_write".to_owned(),
        allowed_commands: vec![
            "/bin/sh".to_owned(),
            "/usr/bin/cat".to_owned(),
            "/usr/bin/env".to_owned(),
            "/bin/sleep".to_owned(),
            "/usr/bin/sleep".to_owned(),
        ],
        allowed_read_roots: vec![ws.clone()],
        allowed_write_roots: vec![ws],
        network_policy: NetworkPolicy::Deny,
        allowed_hosts: Vec::new(),
        max_timeout_ms: 15_000,
        max_memory_bytes: 256 * 1024 * 1024,
        max_pids: 32,
    });
}
