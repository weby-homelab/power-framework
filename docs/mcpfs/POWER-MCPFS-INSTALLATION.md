# POWER MCPFS Bridge — Installation & Usage Guide

> **Archived `v3.7` FUSE3 documentation (retired from core in `v3.8.0` / `ADR-0009`):**
> `src/power_framework/mcpfs/` and the FUSE3 subcommands (`power integrations mcpfs {install|mount|status|list|refresh|unmount|uninstall}`) were removed from core in `v3.8.0`.
> The detached optional plugin `plugins/power-plugin-mcpfs/` currently ships only UDS diagnostics (`power integrations mcpfs doctor`) with no FUSE3 mount adapter.
> For active `v3.8.x` agent guidance, see [`skills/power-mcpfs/SKILL.md`](https://github.com/weby-homelab/power-framework/blob/main/skills/power-mcpfs/SKILL.md) and the [Universal AI Agent Deployment Guide](../guides/agent-deployment.md).

## Prerequisites

- **OS & Architecture:** Linux `x86_64` (kernel with FUSE3 support)
- **User privileges:** Non-root user (`uid != 0`) with read/write access to `/dev/fuse` and `fusermount3`
- **Runtime:** `bash`, Python `>=3.13,<3.15` with `power-framework` (`mcp` extra installed), `XDG_RUNTIME_DIR` set (`0700`)
- **Build toolchain (to compile pinned `openai/mcpfs`):** Rust toolchain (`rustc` supporting edition `2024`, `cargo`), C compiler, `pkg-config`, OpenSSL development headers

## 1. Build Pinned Upstream `openai/mcpfs`

Clone `openai/mcpfs` **outside** the POWER repository and check out the exact pinned commit:

```bash
git clone https://github.com/openai/mcpfs.git ~/projects/openai-mcpfs-upstream
cd ~/projects/openai-mcpfs-upstream
git checkout 48b359f59fb58b7d679594d42dadaa205fd2e62c
cargo build --workspace --locked --release
cargo test --workspace --locked
```

Expected pinned `Cargo.lock` SHA-256:
`0c2dbc886cbee31281b3c0535ab842989078244d95a57df720873c5409936741`

## 2. Verify Prerequisites (`doctor`)

```bash
power integrations mcpfs doctor
```

By default `default_enabled` is `false` and `ready` becomes `true` once the pinned binary is installed and verified.

## 3. Install Pinned Binary (Dry-Run First)

```bash
# Preview provenance verification plan (no changes written)
power integrations mcpfs install --source-dir ~/projects/openai-mcpfs-upstream

# Apply with explicit approval
power integrations mcpfs install \
  --source-dir ~/projects/openai-mcpfs-upstream \
  --apply --approved
```

Artifacts are installed into `~/.local/share/power/mcpfs/` (`0700` binary + `manifest.json` + `LICENSE` + `NOTICE` + `Cargo.lock`).

## 4. Mount, Inspect, Refresh, and Unmount

```bash
# Opt-in readonly mount (default profile)
power integrations mcpfs mount /path/to/vault --scope default --profile readonly --enable

# Optional project-scoped mount
power integrations mcpfs mount /path/to/vault --scope alpha --project 01_Projects/alpha --profile readonly --enable

# Check live status and active mounts
power integrations mcpfs status --scope default
power integrations mcpfs list

# Refresh snapshot after vault edits
power integrations mcpfs refresh --scope default

# Clean unmount
power integrations mcpfs unmount --scope default
```

## 5. Invoking Mounted Tools via Bash

```bash
MOUNT="${XDG_RUNTIME_DIR}/power/mcpfs/default"
"$MOUNT/search" --tools "search"
"$MOUNT/tools/search_vault_tool" --help
"$MOUNT/tools/get_server_info" '{}'
"$MOUNT/tools/search_vault_tool" --query "architecture" --max_results=5
cat "$MOUNT/resources/power/system/info.json"
cat "$MOUNT/skills/power/SKILL.md"
```
