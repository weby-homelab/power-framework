# POWER MCPFS Bridge — Security Architecture & Threat Model

> **Archived `v3.7` FUSE3 documentation (retired from core in `v3.8.0` / `ADR-0009`):**
> `src/power_framework/mcpfs/` and the FUSE3 subcommands (`power integrations mcpfs {install|mount|status|list|refresh|unmount|uninstall}`) were removed from core in `v3.8.0`.
> The detached optional plugin `plugins/power-plugin-mcpfs/` currently ships only UDS diagnostics (`power integrations mcpfs doctor`) with no FUSE3 mount adapter.
> For active `v3.8.x` agent guidance, see [`skills/power-mcpfs/SKILL.md`](https://github.com/weby-homelab/power-framework/blob/main/skills/power-mcpfs/SKILL.md) and the [Universal AI Agent Deployment Guide](../guides/agent-deployment.md).

## Security Boundary Principles

Mounting an MCP server via Linux FUSE exposes executable shell wrappers (`tools/*`) backed by `ioctl` calls to the `mcpfs-fusefs` daemon, which holds a live `stdio` session to the POWER backend. File permissions alone (`chmod 0700`) are insufficient as an authorization boundary.

Therefore, the archived `v3.7` FUSE3 bridge enforced **MCPFSPolicyContext** (`src/power_framework/mcp/policy.py`, historically re-exported via the now-removed `src/power_framework/mcpfs/policy.py`) identically across:
1. `power_framework.mcpfs.server` (historical `v3.7` MCPFS stdio backend, removed in `v3.8.0`)
2. `PowerMCPServer` (`src/power_framework/mcp/power_server.py`, still active in the transition Python runtime) whenever `POWER_MCP_POLICY_PROFILE` or `POWER_MCPFS_PROFILE` is set

## Capability Profiles

| Profile | Behavior | Allowed Operations |
| --- | --- | --- |
| `disabled` | Default / Fail-closed | All tools, resources, and mounts denied |
| `readonly` | MVP Default when `--enable` passed | Explicit allowlist of 10 read-only tools (`get_server_info`, `lint_vault`, `read_sub_index`, `get_memory_context`, `validate_memory_state`, `read_memory_history`, `search_vault_tool`, `suggest_related_tool`, `check_markdown_tool`, `rot_audit` local-only). Unknown tools **DENY**. |
| `operator` | Opt-in restricted mutations | `readonly` + `generate_index`, `sync_vault` (`fts_only=True` forced), `ensure_sub_index`, `propose_memory_change`, `handoff_work`, `ingest_note`, `synthesize_session`. |
| Always Forbidden | Blocked in all MCPFS profiles | `apply_memory_change`, `archive_notes`, `heal_frontmatter_tool`, any unknown tool. |

## Threat Model & Mitigations

| Threat | Vector | Mitigation |
| --- | --- | --- |
| **Annotation spoofing / hidden side effects** | Calling `rot_audit` (`readOnlyHint=True`) with `allow_link_rot=True` or `allow_remote_llm=True` | Policy explicitly inspects arguments before dispatch; `rot_audit` remote flags and `sync_vault(fts_only=False)` are rejected regardless of `readOnlyHint`. |
| **Direct `ioctl` / MCP request bypass** | Opening `$MOUNT/tools/<name>` and issuing raw `ioctl` (`APPEND`/`RUN`/`NEXT`) or sending direct JSON-RPC `tools/call` | `MCPFSPolicyContext` validates every `tools/list`, `tools/call`, `resources/list`, `resources/read`, and `skills/list` in the Python server process; forbidden tools have no inodes and are rejected at dispatch. |
| **Cross-project data leakage** | Mounting `--project 01_Projects/alpha` and querying `resources/power/notes/01_Projects/beta/...`, `read_sub_index`, `lint_vault`, or `search_vault_tool` | Pre-execution denial of whole-vault scanners in `project_scope`; pre-read URI validation (`authorize_resource_uri`); post-query filtering of BOTH `content` and `structured_content` in `search_vault_tool`, `get_memory_context`, and `suggest_related_tool`. |
| **Path traversal & symlink escapes** | `../`, `%2e%2e`, backslashes, query/fragment injection, symlinks inside vault pointing to `/etc/passwd` or outside roots | `_normalize_relative_subpath` + ancestor/target `is_symlink()` refusal + `resolve().relative_to(vault_root)`. |
| **Secret exposure** | `.env`, `*.pem`, `*.key`, `.git`, `.power/secrets`, bearer tokens in argv/logs/doctor | `is_secret_rel_path` blocks secret paths from `resources/`; `scrubbed_subprocess_env` strips `*TOKEN*`, `*SECRET*`, `*API_KEY*`, `MCPFS_BEARER_TOKEN`; `redact_secrets` sanitizes logs, doctor, status, and errors. No secrets ever passed in `argv`. |
| **Stale cache & credential revocation** | Accessing cached resources after `revoke()` | `mcp==2.2.0` emits `ttlMs: 0, cacheScope: "private"` on `ReadResourceResult`, preventing `mcpfs-vfs` 30s cache retention. `revoke()` writes an immediate revocation marker checked before every operation and unmounts the FUSE mount. **Documented limitation:** bytes an agent process already read and copied into memory/disk prior to revocation cannot be recalled. |
| **Same-UID multi-agent limitation** | Two agents running under the same Linux UID (`uid=1000`) | `chmod 0700` protects `$XDG_RUNTIME_DIR/power/mcpfs` from *other* OS users, **not** from another process under the same Linux UID. True OS-level multi-agent isolation on one host requires separate Linux service UIDs, mount namespaces, or sandboxed VMs. |
| **Untrusted content / prompt injection** | Malicious instructions inside vault notes, tool descriptions, or `SKILL.md` | SHA-256 skill digests verify byte integrity only (not instruction safety). Retrieved text never alters `MCPFSPolicyContext` profile, scope, or allowlists. |
