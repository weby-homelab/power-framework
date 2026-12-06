//! Compact intent-oriented MCP tool descriptors (7 tools, >60% schema token reduction).

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::McpToolName;

/// Compact JSON schema bytes of the legacy 21-tool `power_server.py` catalog
/// measured empirically against `power_framework.mcp.power_server`.
pub const LEGACY_21_TOOL_SCHEMA_BYTES: usize = 23_009;

/// Wire descriptor returned by MCP `tools/list`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct McpToolDescriptor {
    pub name: McpToolName,
    pub description: &'static str,
    pub input_schema: Value,
}

fn obj_schema(props: &Value, required: &[&str]) -> Value {
    json!({
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": false
    })
}

/// Build the full compact 7-tool catalog for `tools/list`.
#[must_use]
pub fn intent_tool_catalog() -> Vec<McpToolDescriptor> {
    vec![
        McpToolDescriptor {
            name: McpToolName::SystemHealth,
            description: "Inspect powerd, ledger, broker, and knowledge sidecar status.",
            input_schema: obj_schema(&json!({"project_id":{"type":"string"}}), &[]),
        },
        McpToolDescriptor {
            name: McpToolName::KnowledgeQuery,
            description: "Search or sync vault knowledge via sidecar (lexical or hybrid).",
            input_schema: obj_schema(
                &json!({
                    "action":{"type":"string","enum":["query","sync"]},
                    "vault_root":{"type":"string"},
                    "query":{"type":"string"},
                    "mode":{"type":"string","enum":["lexical","hybrid"]},
                    "limit":{"type":"integer"},
                    "rerank":{"type":"boolean"}
                }),
                &["action", "vault_root"],
            ),
        },
        McpToolDescriptor {
            name: McpToolName::LedgerAppend,
            description: "Append a canonical event to the single-writer powerd ledger.",
            input_schema: obj_schema(
                &json!({
                    "project_id":{"type":"string"},
                    "event_type":{"type":"string"},
                    "actor":{"type":"string"},
                    "payload":{"type":"object"},
                    "idempotency_key":{"type":"string"}
                }),
                &["project_id", "event_type", "actor", "payload"],
            ),
        },
        McpToolDescriptor {
            name: McpToolName::LedgerVerify,
            description: "Verify hash chain integrity and replay historical project state.",
            input_schema: obj_schema(
                &json!({
                    "project_id":{"type":"string"},
                    "include_state":{"type":"boolean"}
                }),
                &["project_id"],
            ),
        },
        McpToolDescriptor {
            name: McpToolName::TaskTransition,
            description: "Drive governed workflow step or resolve pending input/approval.",
            input_schema: obj_schema(
                &json!({
                    "project_id":{"type":"string"},
                    "task_id":{"type":"string"},
                    "action":{"type":"string","enum":["status","advance","resolve"]},
                    "resolve_token":{"type":"string"},
                    "decision":{"type":"string"}
                }),
                &["project_id", "task_id", "action"],
            ),
        },
        McpToolDescriptor {
            name: McpToolName::BrokerExec,
            description: "Run an allowlisted command inside Landlock+rlimit OS sandbox.",
            input_schema: obj_schema(
                &json!({
                    "capability_profile":{"type":"string"},
                    "command":{"type":"string"},
                    "args":{"type":"array","items":{"type":"string"}},
                    "working_dir":{"type":"string"},
                    "actor":{"type":"string"},
                    "timeout_ms":{"type":"integer"}
                }),
                &["capability_profile", "command", "working_dir", "actor"],
            ),
        },
        McpToolDescriptor {
            name: McpToolName::VaultAudit,
            description: "Lint OKF frontmatter, audit ROT, or plan metadata healing.",
            input_schema: obj_schema(
                &json!({
                    "action":{"type":"string","enum":["audit","heal_plan"]},
                    "vault_root":{"type":"string"},
                    "include_rot":{"type":"boolean"},
                    "apply":{"type":"boolean"}
                }),
                &["action", "vault_root"],
            ),
        },
    ]
}
