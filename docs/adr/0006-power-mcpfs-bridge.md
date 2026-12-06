# ADR 0006: Optional POWER MCPFS Bridge over Pinned OpenAI `mcpfs`

- **Status:** Accepted (Experimental Opt-In)
- **Date:** 2026-12-05
- **Base Version:** P.O.W.E.R. Framework `v3.7.15` (`9798f151aafc89ddd3f4115304a0c986391b1f11`)
- **Upstream Dependency:** `openai/mcpfs` pinned at `48b359f59fb58b7d679594d42dadaa205fd2e62c` (Apache-2.0)

## Context

AI coding agents (Antigravity, Claude Code, Codex, OpenCode, Gemini CLI, and local shell agents) connect to POWER via `power-mcp` over `stdio` exposing 20 governed tools. Loading the entire 20-tool JSON schema catalog upfront consumes ~21.2 KB (~5,304 estimated tokens) of prompt context per session even when an agent only needs to read a status file, skill, or run one search.

At the same time, POWER's core architectural invariants require:
1. Preserving native `power-mcp` compatibility (`20` tools, `stdio` default, zero breaking changes).
2. Keeping `project.dependencies` lean (base FTS-only install, zero Rust/FUSE dependencies in Python core).
3. Enforcing identical fail-closed authorization across all transports without trusting client-side hints (`readOnlyHint`) or filesystem hiding alone.

## Decision

Introduce **POWER MCPFS Bridge** as an isolated, opt-in package (`src/power_framework/mcpfs/`) that pairs the pinned external upstream `openai/mcpfs` FUSE3 binary (`mcpfs-fusefs`) with a policy-enforcing stdio server (`power_framework.mcpfs.server`) and shared policy boundary (`MCPFSPolicyContext`).

Key design choices:
- **External pinned binary:** Consume `openai/mcpfs` at commit `48b359f59fb58b7d679594d42dadaa205fd2e62c` verified by `Cargo.lock`, `LICENSE`, `NOTICE`, and binary SHA-256 checksums.
- **Disabled by default & unprivileged FUSE3:** Mounted only under `$XDG_RUNTIME_DIR/power/mcpfs/<scope>` (`0700`), without `allow_other`, without root (`UID != 0`), defaulting to `readonly` capability profile.
- **Shared Policy Boundary:** `MCPFSPolicyContext` enforces explicit tool allowlists, side-effect argument guards, vault/project scope isolation, secret path filtering, and runtime revocation both in `power_framework.mcpfs.server` and optionally in native `PowerMCPServer` (`POWER_MCP_POLICY_PROFILE`).
- **CLI nesting:** Expose lifecycle management under `power integrations mcpfs <...>` (and `python -m power_framework.mcpfs`) so top-level CLI complexity budgets (`26` commands) remain intact.

## Rejected Alternatives

1. **Re-implementing a custom FUSE3/ioctl driver in Python:** Rejected due to kernel-ABI maintenance burden, lower safety, and unnecessary duplication of `openai/mcpfs` (`mcpfs-fusefs`, `mcpfs-vfs`, `mcpfs-ioctl`).
2. **Replacing native `power-mcp`:** Rejected because `mcpfs` is an explicit developer demo, lacks interactive OAuth/sampling/elicitation, and cannot replace the canonical stdio MCP interface.
3. **Enabling Streamable HTTP by default:** Rejected because POWER's supported MCP surface is local `stdio`; HTTP adds bearer-token transport and network exposure risks.
4. **Making `mcpfs-virtiofs` mandatory:** Rejected because VM vhost-user setups are specialized; `virtio-fs` remains an optional experimental extension outside the core FUSE3 MVP.

## Consequences

- Agents gain progressive filesystem discovery (`$MOUNT/search`, `tools/`, `resources/`, `skills/`) with ~92.67% smaller discovery payloads.
- Tool invocation via Bash incurs a small shell+ioctl latency overhead (+3.9 ms p50 on search) and ~13.9 MiB additional RSS for `mcpfs-fusefs`.
- Removing the bridge (`power integrations mcpfs uninstall --apply --approved`) deletes only `~/.local/share/power/mcpfs` and `$XDG_RUNTIME_DIR/power/mcpfs`, leaving all vaults and native MCP intact.
