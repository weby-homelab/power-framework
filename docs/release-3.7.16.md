# POWER 3.7.16 — Linux core, CLI, MCP, and opt-in MCPFS Bridge

This maintenance release builds on [POWER 3.7.15](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.15) under the
`core-cli-mcp-v1` publication profile (Linux wheel, source distribution,
hash-pinned native requirements, package SBOM, manifest, checksums, acceptance
evidence, and release receipt; no Web container image is published by this
release, while Web source stays in the repository).

## Highlights

- **Opt-in POWER MCPFS Bridge (Linux FUSE3):** exposes scoped POWER tools,
  bounded read-only `power://` resources, and `io.modelcontextprotocol/skills`
  over unprivileged Linux FUSE3 via pinned
  `openai/mcpfs@48b359f59fb58b7d679594d42dadaa205fd2e62c` (Apache-2.0), managed
  through `power integrations mcpfs ...`. Disabled by default; native
  `power-mcp` stdio behavior is unchanged.
- **Shared fail-closed policy & redaction boundary:** canonical
  `power_framework.mcp.policy` and `power_framework.mcp.redaction` enforce
  explicit capability profiles (`disabled`, `readonly`, `operator`), `--project`
  scope isolation, runtime revocation, credential redaction, and hard denial of
  `apply_memory_change`, `archive_notes`, and `heal_frontmatter_tool` across
  MCPFS mounts (and optionally on native `power-mcp` via
  `POWER_MCP_POLICY_PROFILE`).
- **Agent skill & evidence suite:** adds `power-mcpfs` progressive-disclosure
  skill, unit/security/reliability/live-FUSE3 tests, and a 3-arm benchmark
  comparing native stdio MCP vs MCPFS on a synthetic Linux vault.
- **Documentation & drift alignment:** updates `README.md`, `README.ua.md`,
  agent skills/instructions, and reference guides to `v3.7.16`.

## Guides & Evidence

- [Getting Started](https://github.com/weby-homelab/power-framework/blob/v3.7.16/docs/getting-started.md) — hash-pinned `v3.7.16` installation
  and `power` / `power-mcp` launchers
- [MCPFS Bridge Installation & Usage](https://github.com/weby-homelab/power-framework/blob/v3.7.16/docs/mcpfs/POWER-MCPFS-INSTALLATION.md) —
  unprivileged FUSE3 setup for pinned `openai/mcpfs`
- [MCPFS Security & Threat Model](https://github.com/weby-homelab/power-framework/blob/v3.7.16/docs/mcpfs/POWER-MCPFS-SECURITY.md) — policy
  profiles, redaction, and trust boundaries
- [MCPFS Performance Benchmark](https://github.com/weby-homelab/power-framework/blob/v3.7.16/docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — schema catalog
  token savings vs per-call FUSE3 invocation overhead

Verify `SHA256SUMS` with GitHub's build-provenance attestation before checking
the downloaded assets against it.
