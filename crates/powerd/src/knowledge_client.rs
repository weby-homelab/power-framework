//! Async UDS JSON-RPC 2.0 client to `power-knowledge` sidecar with graceful degradation.

use std::path::PathBuf;
use std::time::Duration;

use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt as _, AsyncReadExt as _, AsyncWriteExt as _, BufReader};
use tokio::net::UnixStream;
use uuid::Uuid;

use crate::{KnowledgeMethodCall, KnowledgeRpcRequest, KnowledgeRpcResponse, RpcId};

const MAX_KNOWLEDGE_RESP_BYTES: usize = 4 * 1024 * 1024;

/// Result of calling the optional `power-knowledge` sidecar.
#[derive(Debug, Clone)]
pub enum KnowledgeCallOutcome {
    Ok(Value),
    Degraded { reason: String, trace_id: String },
}

impl KnowledgeCallOutcome {
    /// Convert outcome to structured JSON suitable for MCP/HTTP/CLI responses.
    #[must_use]
    pub fn into_json(self, trace_id: &str) -> Value {
        match self {
            Self::Ok(val) => json!({
                "available": true,
                "degraded": false,
                "trace_id": trace_id,
                "data": val
            }),
            Self::Degraded { reason, trace_id } => json!({
                "available": false,
                "degraded": true,
                "trace_id": trace_id,
                "reason": reason,
                "hits": []
            }),
        }
    }
}

/// Asynchronous Unix Domain Socket client for `power-knowledge`.
#[derive(Clone)]
pub struct KnowledgeClient {
    socket_path: Option<PathBuf>,
    timeout: Duration,
}

impl KnowledgeClient {
    /// Construct a new UDS client. `None` runs in graceful degraded mode immediately.
    #[must_use]
    pub const fn new(socket_path: Option<PathBuf>, timeout: Duration) -> Self {
        Self {
            socket_path,
            timeout,
        }
    }

    /// Invoke one typed `KnowledgeMethodCall` over UDS, degrading cleanly if sidecar is absent.
    pub async fn call(&self, call: KnowledgeMethodCall, trace_id: &str) -> KnowledgeCallOutcome {
        let Some(ref path) = self.socket_path else {
            return KnowledgeCallOutcome::Degraded {
                reason: "power-knowledge sidecar socket is not configured".to_owned(),
                trace_id: trace_id.to_owned(),
            };
        };
        if !path.exists() {
            return KnowledgeCallOutcome::Degraded {
                reason: format!("power-knowledge sidecar offline ({})", path.display()),
                trace_id: trace_id.to_owned(),
            };
        }

        let req_id = RpcId::String(Uuid::new_v4().to_string());
        let req = KnowledgeRpcRequest {
            jsonrpc: "2.0".to_owned(),
            id: req_id.clone(),
            trace_id: trace_id.to_owned(),
            call,
        };
        let Ok(encoded) = serde_json::to_string(&req) else {
            return KnowledgeCallOutcome::Degraded {
                reason: "failed to serialize knowledge RPC request".to_owned(),
                trace_id: trace_id.to_owned(),
            };
        };

        let fut = send_uds_rpc(path, encoded);
        match tokio::time::timeout(self.timeout, fut).await {
            Ok(Ok(resp)) => {
                if resp.id != req_id || resp.trace_id != trace_id {
                    return KnowledgeCallOutcome::Degraded {
                        reason: "knowledge sidecar response id/trace_id mismatch".to_owned(),
                        trace_id: trace_id.to_owned(),
                    };
                }
                if resp.result.is_some() == resp.error.is_some() {
                    return KnowledgeCallOutcome::Degraded {
                        reason:
                            "knowledge sidecar response violated JSON-RPC result/error exclusivity"
                                .to_owned(),
                        trace_id: trace_id.to_owned(),
                    };
                }
                if let Some(err) = resp.error {
                    KnowledgeCallOutcome::Degraded {
                        reason: format!("knowledge sidecar error ({}): {}", err.code, err.message),
                        trace_id: trace_id.to_owned(),
                    }
                } else {
                    KnowledgeCallOutcome::Ok(
                        resp.result
                            .map_or_else(|| Value::Object(serde_json::Map::new()), Value::Object),
                    )
                }
            }
            Ok(Err(reason)) => KnowledgeCallOutcome::Degraded {
                reason,
                trace_id: trace_id.to_owned(),
            },
            Err(_) => KnowledgeCallOutcome::Degraded {
                reason: "power-knowledge sidecar RPC timed out".to_owned(),
                trace_id: trace_id.to_owned(),
            },
        }
    }
}

async fn send_uds_rpc(
    path: &std::path::Path,
    encoded_json: String,
) -> Result<KnowledgeRpcResponse, String> {
    let stream = UnixStream::connect(path)
        .await
        .map_err(|e| format!("unable to connect to knowledge socket: {e}"))?;
    let (read_half, mut write_half) = stream.into_split();
    write_half
        .write_all(encoded_json.as_bytes())
        .await
        .map_err(|e| format!("write error: {e}"))?;
    write_half
        .write_all(b"\n")
        .await
        .map_err(|e| format!("write newline error: {e}"))?;
    write_half
        .flush()
        .await
        .map_err(|e| format!("flush error: {e}"))?;

    let mut reader = BufReader::new(read_half.take((MAX_KNOWLEDGE_RESP_BYTES + 1) as u64));
    let mut line = String::new();
    let n = reader
        .read_line(&mut line)
        .await
        .map_err(|e| format!("read error: {e}"))?;
    if n == 0 {
        return Err("knowledge sidecar closed connection before replying".to_owned());
    }
    if line.len() > MAX_KNOWLEDGE_RESP_BYTES {
        return Err("knowledge sidecar response exceeded 4 MiB limit".to_owned());
    }
    serde_json::from_str::<KnowledgeRpcResponse>(line.trim())
        .map_err(|e| format!("malformed knowledge RPC response: {e}"))
}
