# POWER MCPFS Bridge — Rollback & Safe Removal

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
