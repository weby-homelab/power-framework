# POWER 3.8.0 — Hybrid Rust + Python Control Plane

This release builds on [POWER 3.7.17](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.17) by refactoring the P.O.W.E.R. control plane from a flat Python monolith into a bounded-context hybrid architecture anchored by a single-writer Rust daemon (`powerd`), strictly adhering to [ADR-0009](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/adr/0009-hybrid-rust-powerd-control-plane.md) under the `core-cli-mcp-v1` release profile.

## Architecture & Highlights

- **Single-writer Rust control-plane daemon (`crates/powerd`):**
  - Owns the canonical SQLite WAL event ledger via a single-writer `LedgerHandle` actor (zero concurrent multi-process `SQLITE_BUSY`).
  - Serves `0600` Unix Domain Socket (`powerd.sock`) with Linux `SO_PEERCRED` peer UID verification.
  - Exposes optional loopback Axum HTTP + WebSocket push (`/api/v1/*`, `/ws/events`, `/mcp`) guarded by constant-time SHA-256 capability bearer tokens and unified W3C `trace_id` propagation.
- **Cryptographic ledger crate (`crates/power-ledger`, `#![forbid(unsafe_code)]`):**
  - Byte-for-byte JCS canonical JSON and SHA-256 hash-chain parity with Python `v3.7.17` golden vectors, `TrustedReplayReceipt` verification, and Phase-4 historical/federated overlay separation.
- **Constrained Linux execution broker (`crates/power-broker`):**
  - Uses Linux kernel Landlock (`CompatLevel::BestEffort`) targeting ABI v5 filesystem rules and ABI v4 TCP denial (`NetworkPolicy::Deny`, enforcing up to the host kernel's supported Landlock ABI), POSIX `setrlimit` bounds (`RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_NOFILE`, `RLIMIT_FSIZE`), `setsid()` process-group timeout kills, `env_clear()`, JSON-aware secret redaction, and DNS-pinned SSRF protection.
- **MCP `2026-07-28` server & fast Rust CLI (`crates/power-mcp`, `crates/power-cli`):**
  - Implements Streamable HTTP (`POST /mcp` only; `GET` returns `405`), strict loopback `Origin`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method` validation, SEP-2133 Skills, SEP-2663 Tasks + `Resolve(...)`, and 7 compact intent tools (>60% schema footprint reduction vs legacy 21-tool baseline).
  - `power` CLI and synchronous `power mcp-proxy` deliver `<15 ms` startup (`<1 ms` measured cold/warm `--help`).
- **Optional knowledge sidecar (`python/power-knowledge`):**
  - Isolates FTS5 lexical search, incremental chunk indexing, and OpenAI-compatible HTTP SPI (`/v1/embeddings`, `/v1/rerank`, defaulting to `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B` via `POWER_EMBED_BASE_URL` and `POWER_RERANK_BASE_URL`, with explicit `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` for local loopback SPI servers) over private `knowledge.sock` with graceful `powerd` degradation when offline, plus `0o400` read-only projections (`POWER_STATUS.md`, `POWER Control.base`).
- **Thin static SPA Web Cockpit (`web/` + `deploy/web/`):**
  - Eliminates host SQLite/vault bind-mounts (`:/brain:rw`, `power-web-cache`) from the Web container; serves a CSP-restricted SPA + `/healthz` + same-origin proxy to `powerd`, while HTTP `/api/v1/exec` is locked to `readonly` (`403` for `workspace_write`).
- **Detached MCPFS plugin (`plugins/power-plugin-mcpfs`):**
  - Extracted `mcpfs` out of the core package into an optional UDS-delegating plugin with `SO_PEERCRED` peer UID verification.

## Breaking & Structural Changes

- Removed `release/models.lock.json` and bundled ONNX runtime model hash coupling from core releases (semantic/rerank inference now connects through the external OpenAI-compatible SPI in `power-knowledge`).
- Removed in-package `src/power_framework/mcpfs/`, `tests/mcpfs/`, and `scripts/benchmark_mcpfs_vs_mcp.py`.
- Restricted `POST /api/v1/exec` over HTTP to `"readonly"` (`"workspace_write"` returns HTTP `403 Forbidden`).
- Removed vault/SQLite bind-mounts from `deploy/web/compose.yaml` and `deploy/web/Dockerfile`.

## Migration Notes (`v3.7.x -> v3.8.0`)

1. Start `powerd` (e.g. via `packaging/systemd/powerd.service` or `powerd --ledger-db <LEDGER_DB> --socket <POWERD_SOCK> --http-bind 127.0.0.1:7420 --capability-token <TOKEN> --workspace-root <VAULT_ROOT>`).
2. Point stdio MCP clients to `power --socket <POWERD_SOCK> mcp-proxy` (UDS-to-stdio bridge), or configure Streamable HTTP `2026-07-28` clients directly against `http://127.0.0.1:7420/mcp` with capability bearer token, loopback `Origin`, `MCP-Protocol-Version: 2026-07-28`, and `Mcp-Method` headers.
3. If semantic search or reranking is required, launch `python -m power_knowledge --socket <KNOWLEDGE_SOCK> --allowed-root <VAULT_ROOT> --powerd-socket <POWERD_SOCK>` (passing `--knowledge-socket <KNOWLEDGE_SOCK>` to `powerd`) and configure `POWER_EMBED_BASE_URL` / `POWER_RERANK_BASE_URL` (plus `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` for local loopback endpoints).
4. Legacy Python entrypoints (`src/power_framework/`, `power-mcp`, `power-web`) remain available during the `v3.7 -> v3.8` transition period per ADR-0009.

## Guides & References

- [Universal AI Agent Deployment Guide (EN)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/guides/agent-deployment.md)
- [Universal AI Agent Deployment Guide (UA)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/guides/agent-deployment.ua.md)
- [Ukrainian Release Notes (`v3.8.0`)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/release-3.8.0.ua.md)
- [ADR-0009: Hybrid Rust `powerd` Control Plane](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/adr/0009-hybrid-rust-powerd-control-plane.md)
- [Architecture Overview](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/architecture.md)
- [Unified Runtime Profile](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/architecture/unified-runtime.md)
- [Getting Started](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/getting-started.md)
- [Web Cockpit Deployment Guide](https://github.com/weby-homelab/power-framework/blob/v3.8.0/deploy/web/README.md)

Verify `SHA256SUMS` and GitHub build-provenance attestations before installing downloaded release artifacts.
