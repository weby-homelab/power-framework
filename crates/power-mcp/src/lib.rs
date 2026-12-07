//! MCP `2026-07-28` Streamable HTTP protocol, security guards, and compact 7-tool surface.
#![forbid(unsafe_code)]

pub mod protocol;
pub mod security;
pub mod tools;

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

pub use protocol::{
    BoxFuture, JsonRpcError, JsonRpcRequest, JsonRpcResponse, McpBackend, McpDispatcher,
    McpResourceDescriptor, McpTaskRecord, McpTaskStatus, ResolveContinuation,
};
pub use security::{
    MCP_PROTOCOL_VERSION, McpSecurityError, validate_origin, validate_protocol_headers,
    verify_capability_token,
};
pub use tools::{LEGACY_21_TOOL_SCHEMA_BYTES, McpToolDescriptor, intent_tool_catalog};

/// Consolidated MCP tool identifiers (`<= 7` intent-oriented tools).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum McpToolName {
    KnowledgeQuery,
    LedgerAppend,
    LedgerVerify,
    TaskTransition,
    BrokerExec,
    VaultAudit,
    SystemHealth,
}

#[cfg(test)]
mod tests {
    use serde_json::{Map, Value, json};

    use super::{
        BoxFuture, JsonRpcError, JsonRpcRequest, LEGACY_21_TOOL_SCHEMA_BYTES, MCP_PROTOCOL_VERSION,
        McpBackend, McpDispatcher, McpTaskStatus, McpToolName, intent_tool_catalog,
        validate_origin, validate_protocol_headers, verify_capability_token,
    };

    struct MockBackend;

    impl McpBackend for MockBackend {
        fn call_tool<'a>(
            &'a self,
            tool_name: &'a str,
            _arguments: Map<String, Value>,
            trace_id: &'a str,
        ) -> BoxFuture<'a, Result<Value, JsonRpcError>> {
            Box::pin(async move {
                match tool_name {
                    "task_transition" => Ok(json!({
                        "task_id": "tsk_01",
                        "trace_id": trace_id,
                        "resolve": {
                            "status": "needs_approval",
                            "resolve_token": "tok_abc",
                            "prompt": "Approve transition to EXECUTION",
                            "next_tool": "task_transition"
                        }
                    })),
                    _ => Ok(json!({"ok": true, "trace_id": trace_id})),
                }
            })
        }
    }

    #[test]
    fn tool_names_serialize_and_reduce_schema_footprint_over_60_percent() {
        let json = serde_json::to_string(&McpToolName::KnowledgeQuery).expect("serialize");
        assert_eq!(json, "\"knowledge_query\"");

        let catalog = intent_tool_catalog();
        assert_eq!(catalog.len(), 7);
        let serialized = serde_json::to_vec(&catalog).expect("serialize catalog");
        let reduction_pct =
            (LEGACY_21_TOOL_SCHEMA_BYTES - serialized.len()) * 100 / LEGACY_21_TOOL_SCHEMA_BYTES;
        assert!(
            reduction_pct >= 60,
            "expected >=60% reduction from {} bytes, got {} bytes ({}% reduction)",
            LEGACY_21_TOOL_SCHEMA_BYTES,
            serialized.len(),
            reduction_pct
        );
    }

    #[test]
    fn mcp_2026_07_28_security_guards_enforce_origin_headers_and_tokens() {
        assert!(validate_origin(None).is_ok());
        assert!(validate_origin(Some("http://127.0.0.1:8080")).is_ok());
        assert!(validate_origin(Some("http://localhost:3000")).is_ok());
        assert!(validate_origin(Some("http://[::1]:8080")).is_ok());
        assert_eq!(
            validate_origin(Some("https://evil.example"))
                .expect_err("evil")
                .status_code(),
            403
        );
        assert_eq!(
            validate_origin(Some("null"))
                .expect_err("null")
                .status_code(),
            403
        );

        assert!(
            validate_protocol_headers(Some(MCP_PROTOCOL_VERSION), Some("tools/list"), "tools/list")
                .is_ok()
        );
        assert_eq!(
            validate_protocol_headers(Some("2025-03-26"), None, "tools/list")
                .expect_err("old ver")
                .status_code(),
            400
        );
        assert_eq!(
            validate_protocol_headers(Some(MCP_PROTOCOL_VERSION), Some("tools/call"), "tools/list")
                .expect_err("mismatch method")
                .status_code(),
            400
        );

        assert!(
            verify_capability_token(Some("cap_secret_123"), Some("Bearer cap_secret_123"), None)
                .is_ok()
        );
        assert!(
            verify_capability_token(Some("cap_secret_123"), None, Some("cap_secret_123")).is_ok()
        );
        assert_eq!(
            verify_capability_token(Some("cap_secret_123"), Some("Bearer wrong"), None)
                .expect_err("bad tok")
                .status_code(),
            401
        );
    }

    #[tokio::test]
    async fn dispatcher_handles_lifecycle_resolve_tasks_skills_and_blocks_server_push() {
        let dispatcher = McpDispatcher::new(MockBackend);
        let trace = "0123456789abcdef0123456789abcdef";

        let init = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(1)),
                    method: "initialize".to_owned(),
                    params: None,
                },
                trace,
            )
            .await;
        assert_eq!(
            init.result.expect("init")["protocolVersion"],
            MCP_PROTOCOL_VERSION
        );

        let call = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(2)),
                    method: "tools/call".to_owned(),
                    params: Some(json!({"name": "task_transition", "arguments": {}})),
                },
                trace,
            )
            .await;
        assert!(call.error.is_none());

        let task_get = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(3)),
                    method: "tasks/get".to_owned(),
                    params: Some(json!({"taskId": "tsk_01"})),
                },
                trace,
            )
            .await;
        let task_rec: super::McpTaskRecord =
            serde_json::from_value(task_get.result.expect("task get")).expect("task record");
        assert_eq!(task_rec.status, McpTaskStatus::InputRequired);
        assert_eq!(task_rec.resolve.expect("resolve").resolve_token, "tok_abc");

        let res_read = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(4)),
                    method: "resources/read".to_owned(),
                    params: Some(json!({"uri": "power://skills/index"})),
                },
                trace,
            )
            .await;
        assert!(
            res_read.result.expect("read")["contents"][0]["text"]
                .as_str()
                .expect("text")
                .contains("power://skills/governance")
        );

        let elicit = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(5)),
                    method: "elicitation/create".to_owned(),
                    params: None,
                },
                trace,
            )
            .await;
        assert_eq!(elicit.error.expect("unsupported").code, -32601);
    }

    #[tokio::test]
    async fn dispatcher_negotiates_stdio_and_pins_http_protocol_version() {
        let dispatcher = McpDispatcher::new(MockBackend);
        let trace = "0123456789abcdef0123456789abcdef";

        let negotiated_init = dispatcher
            .dispatch(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(6)),
                    method: "initialize".to_owned(),
                    params: Some(json!({"protocolVersion": "2025-11-25"})),
                },
                trace,
            )
            .await;
        assert_eq!(
            negotiated_init.result.expect("negotiated init")["protocolVersion"],
            "2025-11-25"
        );

        let pinned_init = dispatcher
            .dispatch_pinned_protocol(
                JsonRpcRequest {
                    jsonrpc: "2.0".to_owned(),
                    id: Some(json!(7)),
                    method: "initialize".to_owned(),
                    params: Some(json!({"protocolVersion": "2025-11-25"})),
                },
                trace,
            )
            .await;
        assert_eq!(
            pinned_init.result.expect("pinned init")["protocolVersion"],
            MCP_PROTOCOL_VERSION
        );
    }
}
