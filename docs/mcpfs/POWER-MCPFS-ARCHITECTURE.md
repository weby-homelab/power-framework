# POWER MCPFS Bridge — Architecture & Compatibility Matrix

> **Archived `v3.7` FUSE3 documentation (retired from core in `v3.8.0` / `ADR-0009`):**
> `src/power_framework/mcpfs/` and the FUSE3 subcommands (`power integrations mcpfs {install|mount|status|list|refresh|unmount|uninstall}`) were removed from core in `v3.8.0`.
> The detached optional plugin `plugins/power-plugin-mcpfs/` currently ships only UDS diagnostics (`power integrations mcpfs doctor`) with no FUSE3 mount adapter.
> For active `v3.8.x` agent guidance, see [`skills/power-mcpfs/SKILL.md`](https://github.com/weby-homelab/power-framework/blob/main/skills/power-mcpfs/SKILL.md) and the [Universal AI Agent Deployment Guide](../guides/agent-deployment.md).

## Status & Baseline Binding

- **Target Release:** POWER Framework `v3.7.16` (initial development baseline `v3.7.15`, `9798f151aafc89ddd3f4115304a0c986391b1f11`; pre-bump `3.7.15` acceptance evidence receipts preserved under `docs/mcpfs/evidence/`).
- **Upstream `openai/mcpfs` Commit:** `48b359f59fb58b7d679594d42dadaa205fd2e62c` (Apache-2.0)
- **Default State:** **Disabled** (`default_enabled: false`). Requires explicit opt-in (`--enable` or `POWER_MCPFS_ENABLED=1`).

## Architecture Overview

```mermaid
flowchart TD
    Agent["AI Agents (Antigravity, Claude Code, Codex, OpenCode, Gemini CLI)"] -->|"Standard Linux commands + ioctl"| FUSE["OpenAI mcpfs-fusefs (Linux FUSE3, RO, unprivileged)"]
    FUSE -->|"Local stdio JSON-RPC (MCP 2026-07-28 / 2025-11-25)"| Bridge["power_framework.mcpfs.server"]
    NativeClient["Native MCP Client"] -->|"power-mcp stdio (optional policy env)"| NativeMCP["power_framework.mcp.power_server"]
    Bridge --> Policy["MCPFSPolicyContext (Allowlist, Scope, Side-effect Guards, Revocation)"]
    NativeMCP -.->|"When POWER_MCP_POLICY_PROFILE set"| Policy
    Policy --> Core["Existing POWER Core / ApplicationService / TaskService / Searcher"]
    Policy --> Resources["Scoped Read-Only Resources & MCP Skills Extension"]
```

> **Note (`v3.8.0` / `ADR-0009`):** The diagram above preserves the `v3.7.16` in-core `power_framework.mcpfs.server` architecture. In `v3.8.0`, `mcpfs` was detached into the external plugin [`plugins/power-plugin-mcpfs/`](https://github.com/weby-homelab/power-framework/tree/main/plugins/power-plugin-mcpfs), which currently provides UDS diagnostics (`doctor`) over `powerd.sock` with `SO_PEERCRED` peer UID verification and ships no FUSE3 mount adapter.

## Mounted Filesystem Layout

Under `$XDG_RUNTIME_DIR/power/mcpfs/<scope>/`:

```text
$XDG_RUNTIME_DIR/power/mcpfs/<scope>/
├── search                       # Upstream generated catalog substring search script
├── tools/                       # Only policy-authorized POWER MCP tools
│   ├── get_server_info
│   ├── search_vault_tool
│   └── ...
├── resources/
│   └── power/
│       ├── system/info.json     # Redacted doctor + policy status
│       ├── control/status.md    # Content-free control-plane summary (unscoped only)
│       ├── tasks/               # Task v2 index and records (unscoped only)
│       ├── catalog/             # index.md and <PARA>/_index.md (unscoped only)
│       └── notes/<rel_path>     # Bounded <=1 MiB Markdown notes in active scope
└── skills/
    ├── power/SKILL.md           # Packaged POWER skill + references (sha256 verified)
    └── power-mcpfs/SKILL.md     # Universal MCPFS agent skill (sha256 verified)
```

For multi-server `mcpfs` mounts (`--server NAME`), upstream `mcpfs` prefixes colliding entries in merged `tools/` as `NAME:<tool>` and reserves `~server-` for servers named `tools`, `resources`, `skills`, or `search`.

## Upstream `openai/mcpfs` Findings (Commit `48b359f59fb5`)

| Property | Upstream Fact |
| --- | --- |
| Workspace crates | `mcpfs`, `mcpfs-fusefs`, `mcpfs-virtiofs`, `mcpfs-vfs`, `mcpfs-ioctl` |
| Rust toolchain | Rust edition `2024` (verified with `rustc 1.100.1`), `rmcp =3.6.0`, `fuser 0.16` |
| FUSE options | `RO`, `DefaultPermissions`, `NoDev`, `NoSuid`, `Exec` (no `allow_other`) |
| Tool input cap | `MAX_TOOL_INPUT = 8 MiB`; ioctl `FRAME = 4096` bytes (`APPEND`/`RUN`/`NEXT`) |
| Request timeouts | `mcp::TIMEOUT = 120s` (connect/discover), `REQUEST_TIMEOUT = 5s` (resource read) |
| Resource cache | `TTL = 30s`, `MAX_BYTES = 16 MiB`, `MAX_ENTRIES = 256`; `ttlMs: 0` disables caching |
| Catalog caps | `100,000` entries/list, `4096` pages, `262,144` projected nodes |
| Skills Extension | `io.modelcontextprotocol/skills` (`skills/list`) requires `"directoryRead"` boolean key in `capabilities.extensions["io.modelcontextprotocol/skills"]` (`vfs/src/mcp.rs:700` panics if omitted) |

Note on `mcp==2.2.0` + `MCPServer`: `ReadResourceResult` serializes `"ttlMs": 0, "cacheScope": "private"` by default, instructing `mcpfs-vfs` not to retain private resource bytes in its 30s memory cache.

## Phase 0 Capability Compatibility Matrix

| POWER Capability | Current Implementation (`v3.7.16`) | MCP Interface | MCPFS Compatibility | Required Changes | Security Risks | Tests |
| --- | --- | --- | --- | --- | --- | --- |
| `get_server_info` | `core/doctor.py` + `mcp/contract.py` | MCP tool + `power://system/info.json` | Full (`readonly`) | Wrap via `MCPFSPolicyContext`, redact paths | Absolute path / env disclosure | Unit + Live FUSE |
| `search_vault_tool` | `ApplicationService.retrieve` + `searcher.py` | MCP tool | Full (`readonly`) | Enforce offline + `project_scope` filter on `content` and `structured_content` | Cross-project leak; prompt injection | Security + Live FUSE |
| `get_memory_context` | `core/memory_api.get_context` | MCP tool | Full (`readonly`) | Filter returned `rel_path` list by `project_scope` | Cross-project leak | Security + Benchmark |
| `validate_memory_state` | `core/memory_api.validate_state` | MCP tool | Full (`readonly`) | Allowlisted in `readonly` | Low (boolean state check) | Unit + Security |
| `read_memory_history` | `ApplicationService.receipt` | MCP tool | `readonly` (unscoped only) | Block in `project_scope` mounts | Cross-project metadata leak | Unit + Security |
| `lint_vault` | `core/linter.run_lint_report` | MCP tool | `readonly` (unscoped only) | Block in `project_scope` mounts | Exposes vault-wide note paths | Unit + Live FUSE |
| `check_markdown_tool` | `core/markdown_checks.check_all` | MCP tool | `readonly` (unscoped only) | Block in `project_scope` mounts | Exposes vault-wide note paths | Unit |
| `read_sub_index` | `_index.md` paginated reader | MCP tool + `power://catalog/` | `readonly` (unscoped only) | Block in `project_scope` mounts | Exposes sibling project titles | Unit + Security |
| `suggest_related_tool` | `experimental/relations.py` | MCP tool | `readonly` | Validate `target_path`, filter suggestions outside `project_scope` | Cross-project edge disclosure | Unit + Security |
| `rot_audit` | `core/linter.run_rot_report` | MCP tool | `readonly` (local-only) | Deny `allow_link_rot=True` / `allow_remote_llm=True` | SSRF / egress via `readOnlyHint=True` | Unit + Direct ioctl |
| `generate_index` | `ApplicationService.generate_index` | MCP tool | `operator` only (unscoped) | Excluded from `readonly` MVP | Vault index mutation | Unit |
| `sync_vault` | `ApplicationService.sync_vault` | MCP tool | `operator` only (unscoped) | Excluded from `readonly`; force `fts_only=True` | Model download / CPU spike | Unit |
| `ensure_sub_index` | `ApplicationService.ensure_sub_index` | MCP tool | `operator` only (unscoped) | Excluded from `readonly` | Index file mutation | Unit |
| `propose_memory_change` | `ApplicationService.propose` | MCP tool | `operator` only | Excluded from `readonly`; validate target in scope | Unapproved proposal spam | Unit |
| `handoff_work` | `ApplicationService.task` | MCP tool + `power://tasks/` | `operator` tool / `readonly` resource | Read-only task metadata via `power://tasks/` | Cross-project task titles | Benchmark + Live FUSE |
| `ingest_note`, `synthesize_session` | `ApplicationService.ingest_note` / `synthesize` | MCP tool | `operator` only | Excluded from `readonly`; enforce `project_scope` prefix | Unauthorized vault writes | Unit + Security |
| `apply_memory_change`, `archive_notes`, `heal_frontmatter_tool` | Destructive/approval-gated tools | MCP tool | **Denied in all MCPFS profiles** | Hard-blocked in `FORBIDDEN_TOOLS` | Destructive state change | Unit + Security |
| Project Context & Control Plane | `control_plane.build_control_plane` | `power://control/status.md` + `power://notes/` | `readonly` (`power://control/status.md` unscoped only; `power://notes/` scoped) | Bounded `<=1 MiB`, `O_NOFOLLOW`, secret path blocklist | Traversal, symlink escape, `.env` leak | Security + Live FUSE |
| Agent Skills | `skills/power/`, `skills/power-mcpfs/` | `skills/list` + `skill://` | Full (`io.modelcontextprotocol/skills`) | Advertise `{"directoryRead": False}`, SHA-256 verify | Malicious skill instructions | Unit + Live FUSE |
| Interactive OAuth / Sampling / Elicitation | N/A in `power-mcp` | MCP protocol extensions | Unsupported by `mcpfs` | Documented as unsupported / future work | N/A | N/A |
