# POWER MCPFS Bridge — Rollback & Safe Removal

> **Archived `v3.7` FUSE3 documentation (retired from core in `v3.8.0` / `ADR-0009`):**
> `src/power_framework/mcpfs/` and the FUSE3 subcommands (`power integrations mcpfs {install|mount|status|list|refresh|unmount|uninstall}`) were removed from core in `v3.8.0`.
> The detached optional plugin `plugins/power-plugin-mcpfs/` currently ships only UDS diagnostics (`power integrations mcpfs doctor`) with no FUSE3 mount adapter.
> For active `v3.8.x` agent guidance, see [`skills/power-mcpfs/SKILL.md`](https://github.com/weby-homelab/power-framework/blob/main/skills/power-mcpfs/SKILL.md) and the [Universal AI Agent Deployment Guide](../guides/agent-deployment.md).

Because **POWER MCPFS Bridge** is opt-in and isolated from POWER's core vaults, databases, indexes, and native `power-mcp` server, rollback is non-destructive and reversible.

## 1. Unmount Active FUSE Mounts

```bash
power integrations mcpfs unmount --all
power integrations mcpfs list
```

Verify no `mcpfs` FUSE mounts or processes remain:

```bash
grep mcpfs /proc/self/mountinfo || echo "No active mcpfs mounts"
pgrep -af mcpfs-fusefs || echo "No mcpfs-fusefs processes"
```

## 2. Uninstall Bridge Artifacts (Dry-Run First)

```bash
# Preview paths to be removed (vaults and POWER configs are preserved)
power integrations mcpfs uninstall

# Remove ~/.local/share/power/mcpfs and $XDG_RUNTIME_DIR/power/mcpfs
power integrations mcpfs uninstall --apply --approved
```

`uninstall --apply --approved` explicitly preserves:
- Vault Markdown notes (`POWER_VAULT_DIR`)
- Hierarchical indexes (`index.md`, `_index.md`)
- Search databases (`search.db`)
- POWER client configurations and native `power-mcp`

## 3. Source-Level Rollback (Git)

To revert code changes cleanly on Git without affecting `v3.7.15`:

```bash
git checkout v3.7.15
```
