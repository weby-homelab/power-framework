//! Unix Domain Socket server with `SO_PEERCRED` peer UID verification (`0600` socket).

use std::fs::{self, Permissions};
use std::os::unix::fs::PermissionsExt as _;
use std::path::Path;
use std::sync::Arc;

use power_mcp::JsonRpcRequest;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt as _, AsyncReadExt as _, AsyncWriteExt as _, BufReader};
use tokio::net::{UnixListener, UnixStream};

use crate::service::{
    ApiAppendRequest, ApiExecRequest, ApiSearchRequest, ControlPlaneState,
    extract_or_generate_trace_id,
};
use crate::{
    KnowledgeAuditParams, KnowledgeHealPlanParams, KnowledgeMethodCall, KnowledgeQueryParams,
    KnowledgeSyncParams, SearchMode,
};

const MAX_UDS_LINE_BYTES: usize = 1_048_576;

/// Newline-delimited JSON request accepted over `powerd.sock`.
#[derive(Debug, Clone, Deserialize)]
pub struct UdsRequest {
    pub id: Value,
    pub method: String,
    #[serde(default)]
    pub params: Value,
    #[serde(default)]
    pub trace_id: Option<String>,
}

/// Newline-delimited JSON response returned over `powerd.sock`.
#[derive(Debug, Clone, Serialize)]
pub struct UdsResponse {
    pub id: Value,
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    pub trace_id: String,
}

/// Bind `powerd.sock` with strict `0700` parent / `0600` socket permissions (rejecting symlinks).
pub fn bind_uds_listener(socket_path: &Path) -> Result<UnixListener, String> {
    if let Some(parent) = socket_path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("create socket parent dir: {e}"))?;
        let _ = fs::set_permissions(parent, Permissions::from_mode(0o700));
    }
    if let Ok(meta) = fs::symlink_metadata(socket_path) {
        if meta.file_type().is_symlink() {
            return Err(format!(
                "refusing to unlink symlink at UDS path {}",
                socket_path.display()
            ));
        }
        fs::remove_file(socket_path).map_err(|e| format!("remove stale UDS socket: {e}"))?;
    }
    let listener = UnixListener::bind(socket_path).map_err(|e| format!("bind UDS socket: {e}"))?;
    fs::set_permissions(socket_path, Permissions::from_mode(0o600))
        .map_err(|e| format!("chmod 0600 UDS socket: {e}"))?;
    Ok(listener)
}

/// Accept loop verifying `SO_PEERCRED` peer UID before servicing each UDS client.
pub async fn serve_uds(listener: UnixListener, state: Arc<ControlPlaneState>) {
    loop {
        match listener.accept().await {
            Ok((stream, _)) => {
                let st = Arc::clone(&state);
                tokio::spawn(async move {
                    if let Err(err) = handle_uds_connection(stream, st).await {
                        tracing::warn!(error = %err, "UDS connection terminated");
                    }
                });
            }
            Err(err) => {
                tracing::error!(error = %err, "UDS accept error");
                break;
            }
        }
    }
}

async fn handle_uds_connection(
    stream: UnixStream,
    state: Arc<ControlPlaneState>,
) -> Result<(), String> {
    let cred = stream
        .peer_cred()
        .map_err(|e| format!("SO_PEERCRED failed: {e}"))?;
    if cred.uid() != state.allowed_uid {
        tracing::warn!(
            peer_uid = cred.uid(),
            expected_uid = state.allowed_uid,
            "SO_PEERCRED UID mismatch rejected"
        );
        return Err(format!(
            "unauthorized peer UID {} (expected {})",
            cred.uid(),
            state.allowed_uid
        ));
    }

    let dispatcher = Arc::new(state.mcp_dispatcher());
    let (read_half, mut write_half) = stream.into_split();
    let mut reader = BufReader::new(read_half);
    let mut line = String::new();

    loop {
        line.clear();
        let n = (&mut reader)
            .take((MAX_UDS_LINE_BYTES + 1) as u64)
            .read_line(&mut line)
            .await
            .map_err(|e| format!("UDS read error: {e}"))?;
        if n == 0 {
            break;
        }
        if line.len() > MAX_UDS_LINE_BYTES {
            let err_resp = UdsResponse {
                id: Value::Null,
                ok: false,
                result: None,
                error: Some("UDS message exceeds 1 MiB limit".to_owned()),
                trace_id: extract_or_generate_trace_id(None, None),
            };
            write_json_line(&mut write_half, &err_resp).await?;
            break;
        }
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let resp = process_uds_line(trimmed, &state, &dispatcher).await;
        write_json_line(&mut write_half, &resp).await?;
    }
    Ok(())
}

async fn write_json_line(
    writer: &mut tokio::net::unix::OwnedWriteHalf,
    resp: &UdsResponse,
) -> Result<(), String> {
    let mut encoded = serde_json::to_vec(resp).map_err(|e| e.to_string())?;
    encoded.push(b'\n');
    writer
        .write_all(&encoded)
        .await
        .map_err(|e| format!("UDS write error: {e}"))?;
    writer
        .flush()
        .await
        .map_err(|e| format!("UDS flush error: {e}"))?;
    Ok(())
}

async fn process_uds_line(
    raw: &str,
    state: &ControlPlaneState,
    dispatcher: &power_mcp::McpDispatcher<crate::service::PowerdMcpBackend>,
) -> UdsResponse {
    let req: UdsRequest = match serde_json::from_str(raw) {
        Ok(r) => r,
        Err(e) => {
            return UdsResponse {
                id: Value::Null,
                ok: false,
                result: None,
                error: Some(format!("invalid JSON request: {e}")),
                trace_id: extract_or_generate_trace_id(None, None),
            };
        }
    };
    let trace_id = extract_or_generate_trace_id(None, req.trace_id.as_deref());
    let outcome = dispatch_uds_method(state, dispatcher, &req.method, req.params, &trace_id).await;
    match outcome {
        Ok(val) => UdsResponse {
            id: req.id,
            ok: true,
            result: Some(val),
            error: None,
            trace_id,
        },
        Err(err) => UdsResponse {
            id: req.id,
            ok: false,
            result: None,
            error: Some(err),
            trace_id,
        },
    }
}

async fn dispatch_uds_method(
    state: &ControlPlaneState,
    dispatcher: &power_mcp::McpDispatcher<crate::service::PowerdMcpBackend>,
    method: &str,
    params: Value,
    trace_id: &str,
) -> Result<Value, String> {
    match method {
        "status" => Ok(state.system_health(trace_id).await),
        "ledger.append" => handle_uds_append(state, params, trace_id).await,
        "ledger.verify" => {
            let pid = param_str(&params, "project_id")?;
            let ver = state.ledger.verify(&pid).await?;
            serde_json::to_value(ver).map_err(|e| e.to_string())
        }
        "ledger.replay" => {
            let pid = param_str(&params, "project_id")?;
            let from_seq = params
                .get("from_sequence")
                .and_then(Value::as_u64)
                .unwrap_or(1);
            let evs = state.ledger.replay(&pid, from_seq).await?;
            serde_json::to_value(evs).map_err(|e| e.to_string())
        }
        "ledger.state" => {
            let pid = param_str(&params, "project_id")?;
            let st = state.ledger.historical_state(&pid).await?;
            serde_json::to_value(st).map_err(|e| e.to_string())
        }
        "exec" => {
            let req: ApiExecRequest =
                serde_json::from_value(params).map_err(|e| format!("invalid exec params: {e}"))?;
            let res = state.execute_brokered(req, trace_id).await?;
            serde_json::to_value(res).map_err(|e| e.to_string())
        }
        "search" | "sync" | "audit" | "heal_plan" => {
            handle_uds_knowledge(state, method, params, trace_id).await
        }
        "mcp" => {
            let rpc_req: JsonRpcRequest =
                serde_json::from_value(params).map_err(|e| format!("invalid MCP RPC: {e}"))?;
            let rpc_resp = dispatcher.dispatch(rpc_req, trace_id).await;
            serde_json::to_value(rpc_resp).map_err(|e| e.to_string())
        }
        other => Err(format!("unknown UDS method '{other}'")),
    }
}

async fn handle_uds_append(
    state: &ControlPlaneState,
    params: Value,
    trace_id: &str,
) -> Result<Value, String> {
    let project_id = param_str(&params, "project_id")?;
    let event_type = param_str(&params, "event_type")?;
    let actor = param_str(&params, "actor")?;
    let payload = params
        .get("payload")
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default();
    let idempotency_key = params
        .get("idempotency_key")
        .and_then(Value::as_str)
        .map(ToOwned::to_owned);
    let caller_source = params
        .get("source")
        .and_then(Value::as_str)
        .map(ToOwned::to_owned)
        .or_else(|| Some("power_cli".to_owned()));
    let ev = state
        .append_event(
            &project_id,
            ApiAppendRequest {
                event_type,
                actor,
                payload,
                source: caller_source,
                idempotency_key,
            },
            trace_id,
        )
        .await?;
    serde_json::to_value(ev).map_err(|e| e.to_string())
}

async fn handle_uds_knowledge(
    state: &ControlPlaneState,
    method: &str,
    params: Value,
    trace_id: &str,
) -> Result<Value, String> {
    let call = match method {
        "search" => {
            let req: ApiSearchRequest = serde_json::from_value(params)
                .map_err(|e| format!("invalid search params: {e}"))?;
            let vault_root = state
                .validate_vault_root(&req.vault_root)?
                .to_string_lossy()
                .into_owned();
            KnowledgeMethodCall::Query(KnowledgeQueryParams {
                vault_root,
                query: req.query,
                mode: req.mode.unwrap_or(SearchMode::Lexical),
                limit: req.limit.unwrap_or(10).clamp(1, 100),
                rerank: req.rerank.unwrap_or(false),
            })
        }
        "sync" => {
            let raw_vault = param_str(&params, "vault_root")?;
            let vault_root = state
                .validate_vault_root(&raw_vault)?
                .to_string_lossy()
                .into_owned();
            KnowledgeMethodCall::Sync(KnowledgeSyncParams {
                vault_root,
                full_rebuild: params
                    .get("full_rebuild")
                    .and_then(Value::as_bool)
                    .unwrap_or(false),
                with_embeddings: params
                    .get("with_embeddings")
                    .and_then(Value::as_bool)
                    .unwrap_or(true),
            })
        }
        "audit" => KnowledgeMethodCall::Audit(KnowledgeAuditParams {
            vault_root: state
                .validate_vault_root(&param_str(&params, "vault_root")?)?
                .to_string_lossy()
                .into_owned(),
            include_rot: params
                .get("include_rot")
                .and_then(Value::as_bool)
                .unwrap_or(false),
        }),
        "heal_plan" => KnowledgeMethodCall::HealPlan(KnowledgeHealPlanParams {
            vault_root: state
                .validate_vault_root(&param_str(&params, "vault_root")?)?
                .to_string_lossy()
                .into_owned(),
            apply: params
                .get("apply")
                .and_then(Value::as_bool)
                .unwrap_or(false),
        }),
        _ => return Err(format!("unexpected method '{method}'")),
    };
    Ok(json!(
        state
            .knowledge
            .call(call, trace_id)
            .await
            .into_json(trace_id)
    ))
}

fn param_str(params: &Value, key: &str) -> Result<String, String> {
    params
        .get(key)
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
        .map(ToOwned::to_owned)
        .ok_or_else(|| format!("missing string param '{key}'"))
}
