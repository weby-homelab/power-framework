//! MCP `2026-07-28` JSON-RPC 2.0 dispatcher, Resources/Skills (SEP-2133),
//! MCP Tasks (SEP-2663), and `Resolve(...)` continuation pattern.

use std::collections::BTreeMap;
use std::future::Future;
use std::pin::Pin;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use crate::security::MCP_PROTOCOL_VERSION;
use crate::tools::intent_tool_catalog;

/// Boxed async future used by [`McpBackend`] trait implementations.
pub type BoxFuture<'a, T> = Pin<Box<dyn Future<Output = T> + Send + 'a>>;

/// Typed MCP JSON-RPC 2.0 request envelope.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JsonRpcRequest {
    pub jsonrpc: String,
    #[serde(default)]
    pub id: Option<Value>,
    pub method: String,
    #[serde(default)]
    pub params: Option<Value>,
}

/// Typed MCP JSON-RPC 2.0 error object.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JsonRpcError {
    pub code: i64,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub data: Option<Value>,
}

/// Typed MCP JSON-RPC 2.0 response envelope.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JsonRpcResponse {
    pub jsonrpc: String,
    pub id: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<JsonRpcError>,
}

/// SEP-2663 MCP task lifecycle status.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum McpTaskStatus {
    Working,
    InputRequired,
    Completed,
    Failed,
}

/// SEP-2663 tracked async/interactive MCP task record.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct McpTaskRecord {
    pub task_id: String,
    pub status: McpTaskStatus,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub resolve: Option<ResolveContinuation>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub output: Option<Value>,
}

/// Client-driven `Resolve(...)` continuation replacing legacy server-push `elicit`/`sampling`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ResolveContinuation {
    pub status: String,
    pub resolve_token: String,
    pub prompt: String,
    pub next_tool: String,
}

/// Progressive-disclosure MCP Resource / Skill descriptor (SEP-2133).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct McpResourceDescriptor {
    pub uri: &'static str,
    pub name: &'static str,
    pub description: &'static str,
    pub mime_type: &'static str,
}

const SKILL_RESOURCES: &[(&str, &str, &str, &str)] = &[
    (
        "power://skills/index",
        "POWER Skills Index",
        "Progressive-disclosure entrypoint mapping governance, broker, and knowledge skills.",
        "# POWER Control Plane Skills (MCP 2026-07-28)\n- power://skills/governance\n- power://skills/broker\n- power://skills/knowledge\n",
    ),
    (
        "power://skills/governance",
        "Governance & Ledger Skill",
        "Rules for single-writer ledger events, Phase-4 replay, and Resolve() approvals.",
        "Use `ledger_append` for observations and `ledger_verify` to inspect Phase-4 state. Never write SQLite directly.\n",
    ),
    (
        "power://skills/broker",
        "Linux Execution Broker Skill",
        "Capability-profile sandboxed execution rules (Landlock + env_clear + redaction).",
        "Invoke `broker_exec` with an explicit profile and absolute working_dir/command. Secrets are automatically redacted.\n",
    ),
    (
        "power://skills/knowledge",
        "Knowledge Sidecar Skill",
        "Vault lexical/hybrid search and OKF audit/heal via power-knowledge UDS.",
        "Use `knowledge_query` (`lexical` or `hybrid`) and `vault_audit`. If offline, powerd returns graceful degradation metadata.\n",
    ),
];

/// Abstract backend implemented by `powerd` to handle MCP tool invocations.
pub trait McpBackend: Send + Sync {
    fn call_tool<'a>(
        &'a self,
        tool_name: &'a str,
        arguments: Map<String, Value>,
        trace_id: &'a str,
    ) -> BoxFuture<'a, Result<Value, JsonRpcError>>;
}

/// Protocol dispatcher handling MCP `2026-07-28` lifecycle, tools, resources, and tasks.
pub struct McpDispatcher<B: McpBackend> {
    backend: B,
    tasks: Mutex<BTreeMap<String, McpTaskRecord>>,
}

impl<B: McpBackend> McpDispatcher<B> {
    /// Construct a new MCP dispatcher backed by `backend`.
    #[must_use]
    pub fn new(backend: B) -> Self {
        Self {
            backend,
            tasks: Mutex::new(BTreeMap::new()),
        }
    }

    /// Dispatch a JSON-RPC request with protocol negotiation (UDS / stdio transport).
    pub async fn dispatch(&self, req: JsonRpcRequest, trace_id: &str) -> JsonRpcResponse {
        self.dispatch_inner(req, trace_id, true).await
    }

    /// Dispatch a JSON-RPC request pinning `initialize.protocolVersion` to [`MCP_PROTOCOL_VERSION`]
    /// so Streamable HTTP responses match `validate_protocol_headers`.
    pub async fn dispatch_pinned_protocol(
        &self,
        req: JsonRpcRequest,
        trace_id: &str,
    ) -> JsonRpcResponse {
        self.dispatch_inner(req, trace_id, false).await
    }

    async fn dispatch_inner(
        &self,
        req: JsonRpcRequest,
        trace_id: &str,
        negotiate_protocol: bool,
    ) -> JsonRpcResponse {
        tracing::debug!(method = %req.method, trace_id = %trace_id, "mcp dispatch");
        let id = req.id.clone().unwrap_or(Value::Null);
        if req.jsonrpc != "2.0" {
            return err_resp(id, -32600, "jsonrpc must equal '2.0'");
        }
        match req.method.as_str() {
            "initialize" => {
                let params = negotiate_protocol.then_some(req.params.as_ref()).flatten();
                ok_resp(id, initialize_result(params))
            }
            "notifications/initialized" | "notifications/cancelled" | "ping" => {
                ok_resp(id, json!({}))
            }
            "tools/list" => ok_resp(id, json!({"tools": intent_tool_catalog()})),
            "tools/call" => self.handle_tool_call(id, req.params, trace_id).await,
            "resources/list" => ok_resp(id, json!({"resources": list_resources()})),
            "resources/read" => handle_resource_read(id, req.params.as_ref()),
            "tasks/list" => self.handle_tasks_list(id),
            "tasks/get" | "tasks/result" => self.handle_task_lookup(id, req.params.as_ref()),
            other => err_resp(
                id,
                -32601,
                &format!("Method '{other}' not supported in MCP {MCP_PROTOCOL_VERSION}"),
            ),
        }
    }

    async fn handle_tool_call(
        &self,
        id: Value,
        params: Option<Value>,
        trace_id: &str,
    ) -> JsonRpcResponse {
        let Some(obj) = params.as_ref().and_then(Value::as_object) else {
            return err_resp(id, -32602, "tools/call requires object params");
        };
        let Some(name) = obj.get("name").and_then(Value::as_str) else {
            return err_resp(id, -32602, "tools/call requires string 'name'");
        };
        let args = obj
            .get("arguments")
            .and_then(Value::as_object)
            .cloned()
            .unwrap_or_default();

        match self.backend.call_tool(name, args, trace_id).await {
            Ok(payload) => {
                if let Some(tid) = payload.get("task_id").and_then(Value::as_str)
                    && let Ok(mut guard) = self.tasks.lock()
                {
                    let status = if payload
                        .get("resolve")
                        .and_then(|r| r.get("status"))
                        .and_then(Value::as_str)
                        .is_some()
                    {
                        McpTaskStatus::InputRequired
                    } else {
                        McpTaskStatus::Completed
                    };
                    let resolve = payload
                        .get("resolve")
                        .cloned()
                        .and_then(|v| serde_json::from_value::<ResolveContinuation>(v).ok());
                    guard.insert(
                        tid.to_owned(),
                        McpTaskRecord {
                            task_id: tid.to_owned(),
                            status,
                            resolve,
                            output: Some(payload.clone()),
                        },
                    );
                }
                let text = serde_json::to_string_pretty(&payload).unwrap_or_default();
                ok_resp(
                    id,
                    json!({
                        "content": [{"type": "text", "text": text}],
                        "structuredContent": payload,
                        "isError": false
                    }),
                )
            }
            Err(rpc_err) => JsonRpcResponse {
                jsonrpc: "2.0".to_owned(),
                id,
                result: None,
                error: Some(rpc_err),
            },
        }
    }

    fn handle_tasks_list(&self, id: Value) -> JsonRpcResponse {
        let tasks: Vec<McpTaskRecord> = self
            .tasks
            .lock()
            .map(|m| m.values().cloned().collect())
            .unwrap_or_default();
        ok_resp(id, json!({"tasks": tasks}))
    }

    fn handle_task_lookup(&self, id: Value, params: Option<&Value>) -> JsonRpcResponse {
        let Some(tid) = params
            .and_then(Value::as_object)
            .and_then(|o| o.get("taskId").or_else(|| o.get("task_id")))
            .and_then(Value::as_str)
        else {
            return err_resp(id, -32602, "tasks lookup requires 'taskId'");
        };
        let found = self.tasks.lock().ok().and_then(|m| m.get(tid).cloned());
        match found {
            Some(rec) => ok_resp(id, serde_json::to_value(rec).unwrap_or(Value::Null)),
            None => err_resp(id, -32602, &format!("Unknown taskId '{tid}'")),
        }
    }
}

const SUPPORTED_PROTOCOL_VERSIONS: &[&str] = &[
    MCP_PROTOCOL_VERSION,
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
];

fn negotiate_protocol_version(params: Option<&Value>) -> &'static str {
    let requested = params
        .and_then(Value::as_object)
        .and_then(|o| o.get("protocolVersion"))
        .and_then(Value::as_str)
        .map(str::trim);
    requested
        .and_then(|v| {
            SUPPORTED_PROTOCOL_VERSIONS
                .iter()
                .copied()
                .find(|&s| s == v)
        })
        .unwrap_or(MCP_PROTOCOL_VERSION)
}

fn initialize_result(params: Option<&Value>) -> Value {
    json!({
        "protocolVersion": negotiate_protocol_version(params),
        "capabilities": {
            "tools": { "listChanged": false },
            "resources": { "subscribe": false, "listChanged": false },
            "tasks": { "list": {}, "requests": { "tools": { "call": {} } } }
        },
        "serverInfo": {
            "name": "power-mcp",
            "version": env!("CARGO_PKG_VERSION")
        }
    })
}

fn list_resources() -> Vec<McpResourceDescriptor> {
    SKILL_RESOURCES
        .iter()
        .map(|&(uri, name, description, _)| McpResourceDescriptor {
            uri,
            name,
            description,
            mime_type: "text/markdown",
        })
        .collect()
}

fn handle_resource_read(id: Value, params: Option<&Value>) -> JsonRpcResponse {
    let Some(uri) = params
        .and_then(Value::as_object)
        .and_then(|o| o.get("uri"))
        .and_then(Value::as_str)
    else {
        return err_resp(id, -32602, "resources/read requires 'uri'");
    };
    let Some(&(r_uri, _, _, body)) = SKILL_RESOURCES.iter().find(|&&(u, _, _, _)| u == uri) else {
        return err_resp(id, -32602, &format!("Resource not found: '{uri}'"));
    };
    ok_resp(
        id,
        json!({
            "contents": [{
                "uri": r_uri,
                "mimeType": "text/markdown",
                "text": body
            }]
        }),
    )
}

fn ok_resp(id: Value, result: Value) -> JsonRpcResponse {
    JsonRpcResponse {
        jsonrpc: "2.0".to_owned(),
        id,
        result: Some(result),
        error: None,
    }
}

fn err_resp(id: Value, code: i64, message: &str) -> JsonRpcResponse {
    JsonRpcResponse {
        jsonrpc: "2.0".to_owned(),
        id,
        result: None,
        error: Some(JsonRpcError {
            code,
            message: message.to_owned(),
            data: None,
        }),
    }
}
