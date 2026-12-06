//! `powerd` single-writer daemon runtime and UDS JSON-RPC contract types.
#![forbid(unsafe_code)]

pub mod http_server;
pub mod knowledge_client;
pub mod ledger_actor;
pub mod service;
pub mod uds_server;

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

/// Canonical knowledge retrieval modes (`lexical` | `hybrid`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum SearchMode {
    Lexical,
    Hybrid,
}

/// Typed JSON-RPC request ID (`string` | `integer`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(untagged)]
pub enum RpcId {
    String(String),
    Integer(i64),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeQueryParams {
    pub vault_root: String,
    pub query: String,
    pub mode: SearchMode,
    pub limit: u16,
    pub rerank: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeSyncParams {
    pub vault_root: String,
    pub full_rebuild: bool,
    pub with_embeddings: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeAuditParams {
    pub vault_root: String,
    pub include_rot: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeHealPlanParams {
    pub vault_root: String,
    pub apply: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeHealthParams {
    pub vault_root: Option<String>,
}

/// Strictly paired `method` + `params` variants for JSON-RPC 2.0 calls.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(tag = "method", content = "params")]
pub enum KnowledgeMethodCall {
    #[serde(rename = "knowledge.query")]
    Query(KnowledgeQueryParams),
    #[serde(rename = "knowledge.sync")]
    Sync(KnowledgeSyncParams),
    #[serde(rename = "knowledge.audit")]
    Audit(KnowledgeAuditParams),
    #[serde(rename = "knowledge.heal_plan")]
    HealPlan(KnowledgeHealPlanParams),
    #[serde(rename = "knowledge.health")]
    Health(KnowledgeHealthParams),
}

/// JSON-RPC 2.0 request sent by `powerd` to `power-knowledge`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
pub struct KnowledgeRpcRequest {
    pub jsonrpc: String,
    pub id: RpcId,
    pub trace_id: String,
    #[serde(flatten)]
    pub call: KnowledgeMethodCall,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeRpcError {
    pub code: i64,
    pub message: String,
    pub data: Option<Map<String, Value>>,
}

/// JSON-RPC 2.0 response returned by `power-knowledge`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct KnowledgeRpcResponse {
    pub jsonrpc: String,
    pub id: RpcId,
    pub trace_id: String,
    pub result: Option<Map<String, Value>>,
    pub error: Option<KnowledgeRpcError>,
}

#[cfg(test)]
mod tests {
    use super::{
        KnowledgeMethodCall, KnowledgeQueryParams, KnowledgeRpcError, KnowledgeRpcRequest,
        KnowledgeRpcResponse, RpcId, SearchMode,
    };
    use serde_json::{Map, json};

    #[test]
    fn knowledge_rpc_request_and_response_validate_strictly() {
        let schema_str = include_str!("../../../contracts/knowledge_rpc.schema.json");
        let root_schema: serde_json::Value =
            serde_json::from_str(schema_str).expect("valid schema");
        let root_validator = jsonschema::validator_for(&root_schema).expect("compile root");

        let req = KnowledgeRpcRequest {
            jsonrpc: "2.0".to_owned(),
            id: RpcId::Integer(1),
            trace_id: "0123456789abcdef0123456789abcdef".to_owned(),
            call: KnowledgeMethodCall::Query(KnowledgeQueryParams {
                vault_root: "/srv/vault".to_owned(),
                query: "rust ledger".to_owned(),
                mode: SearchMode::Lexical,
                limit: 10,
                rerank: false,
            }),
        };
        let req_val = serde_json::to_value(&req).expect("serialize req");
        assert!(root_validator.is_valid(&req_val));

        let mut ok_map = Map::new();
        ok_map.insert("hits".to_owned(), json!([]));
        let ok_resp = KnowledgeRpcResponse {
            jsonrpc: "2.0".to_owned(),
            id: RpcId::Integer(1),
            trace_id: "0123456789abcdef0123456789abcdef".to_owned(),
            result: Some(ok_map.clone()),
            error: None,
        };
        assert!(root_validator.is_valid(&serde_json::to_value(&ok_resp).expect("ser")));

        let err_resp = KnowledgeRpcResponse {
            jsonrpc: "2.0".to_owned(),
            id: RpcId::String("req-2".to_owned()),
            trace_id: "0123456789abcdef0123456789abcdef".to_owned(),
            result: None,
            error: Some(KnowledgeRpcError {
                code: -32602,
                message: "invalid params".to_owned(),
                data: None,
            }),
        };
        assert!(root_validator.is_valid(&serde_json::to_value(&err_resp).expect("ser")));

        // Negative: mismatched method/params and non-exclusive result+error must fail
        let mismatched = json!({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "knowledge.query",
            "trace_id": "0123456789abcdef0123456789abcdef",
            "params": {"vault_root": null}
        });
        assert!(!root_validator.is_valid(&mismatched));

        let both_set = json!({
            "jsonrpc": "2.0",
            "id": 1,
            "trace_id": "0123456789abcdef0123456789abcdef",
            "result": ok_map,
            "error": {"code": -1, "message": "err", "data": null}
        });
        assert!(!root_validator.is_valid(&both_set));
        assert!(!root_validator.is_valid(&json!({})));
    }
}
