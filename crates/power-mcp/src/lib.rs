//! MCP 2026-07-28 Streamable HTTP protocol & tool contract scaffold (Phase 4 target).
#![forbid(unsafe_code)]

use schemars::JsonSchema;
use serde::{Deserialize, Serialize};

/// Consolidated MCP tool identifiers (`<= 8` intent-oriented tools).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum McpToolName {
    KnowledgeQuery,
    LedgerVerify,
    TaskTransition,
    BrokerExec,
    VaultAudit,
    SystemHealth,
}

#[cfg(test)]
mod tests {
    use super::McpToolName;

    #[test]
    fn tool_names_serialize_snake_case() {
        let json = serde_json::to_string(&McpToolName::KnowledgeQuery).expect("serialize");
        assert_eq!(json, "\"knowledge_query\"");
    }
}
