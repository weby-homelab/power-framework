# POWER MCPFS Bridge — Implementation Report

> **Archived `v3.7` FUSE3 implementation report (retired from core in `v3.8.0` / `ADR-0009`):**
> `src/power_framework/mcpfs/`, `tests/mcpfs/`, and the FUSE3 subcommands were removed from core in `v3.8.0`.
> The detached optional plugin `plugins/power-plugin-mcpfs/` currently ships only UDS diagnostics (`power integrations mcpfs doctor`) with no FUSE3 mount adapter.
> For active `v3.8.x` agent guidance, see [`skills/power-mcpfs/SKILL.md`](https://github.com/weby-homelab/power-framework/blob/main/skills/power-mcpfs/SKILL.md) and the [Universal AI Agent Deployment Guide](../guides/agent-deployment.md).

- **Target Release:** POWER Framework `v3.7.16` (branched from `v3.7.15` commit `9798f151aafc89ddd3f4115304a0c986391b1f11`)
- **Feature Branch:** `feature/3.7.16-mcpfs-bridge`
- **Pinned Upstream `openai/mcpfs`:** `48b359f59fb58b7d679594d42dadaa205fd2e62c` (Apache-2.0)

## Delivered Components

1. **Isolated Bridge Package (`src/power_framework/mcpfs/`) & Shared Policy (`src/power_framework/mcp/`):**
   - `src/power_framework/mcp/redaction.py` — canonical credential redaction and subprocess env scrubbing (re-exported by `src/power_framework/mcpfs/redaction.py` for compatibility).
   - `src/power_framework/mcp/policy.py` — canonical fail-closed `MCPFSPolicyContext` (profiles `disabled`/`readonly`/`operator`, explicit allowlists, side-effect argument guards, project scope isolation, symlink/secret blocking, runtime revocation; re-exported by `src/power_framework/mcpfs/policy.py`).
   - `src/power_framework/mcpfs/__init__.py` — pinned upstream metadata and digests.
   - `src/power_framework/mcpfs/resources.py` — bounded read-only `power://` resources and `io.modelcontextprotocol/skills` provider.
   - `src/power_framework/mcpfs/server.py` — opt-in stdio MCP server wrapping existing POWER tools.
   - `src/power_framework/mcpfs/lifecycle.py` — unprivileged FUSE3 `doctor`, provenance-verified `install`, `mount`, `status`, `list`, `revoke`, `refresh`, `unmount`, `uninstall`.
   - `src/power_framework/mcpfs/cli.py` & `src/power_framework/mcpfs/__main__.py` — `power integrations mcpfs ...` and `python -m power_framework.mcpfs ...`.
2. **Minimal Shared Policy & CLI Integration:**
   - `src/power_framework/mcp/power_server.py` — optional policy enforcement when `POWER_MCP_POLICY_PROFILE` or `POWER_MCPFS_PROFILE` is set (zero changes when unset; all 20 `@mcp.tool` definitions preserved).
   - `src/power_framework/core/cli.py` — nested `mcpfs` subcommands under `integrations` (preserving `cli_commands == 26`).
3. **Agent Skill:** `skills/power-mcpfs/SKILL.md` (mirrored in `.agents/skills/power-mcpfs/SKILL.md`).
4. **Tests (`tests/mcpfs/`):** Unit, adversarial security (including live direct `ioctl`), reliability (including `SIGKILL` recovery), and live Linux FUSE3 end-to-end tests.
5. **Evidence Artifacts (`docs/mcpfs/evidence/`):**
   - [`dependency-manifest.json`](evidence/dependency-manifest.json)
   - [`checksums.sha256`](evidence/checksums.sha256)
   - [`benchmark_results.json`](evidence/benchmark_results.json)
   - [`doctor-sanitized.json`](evidence/doctor-sanitized.json)
   - [`acceptance-report.json`](evidence/acceptance-report.json)
