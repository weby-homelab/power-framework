# ADR-0009: Hybrid Rust `powerd` Control Plane & Bounded Context Decomposition

- **Status:** Accepted
- **Date:** 2026-12-06
- **Supersedes:** [ADR-0007](0007-power-3.8-north-star-control-plane-architecture.md) Section 11 (*POWER Edge vs. Optional POWER Hub* Python-only / no-daemon assumption) and removes `release/models.lock.json` coupling from the control plane.

## Context

Prior iterations (`v3.7.x`) combined Obsidian Markdown linting/healing, cryptographic hash-chain ledger replay, semantic RAG indexing, MCP stdio servers, `openai/mcpfs` FUSE3 integration, and a Dockerized Web UI inside one flat Python wheel (`src/power_framework/core/`). This produced six structural defects:

1. **Flat God Package & Layer Violations:** `cli.py` (transport) and `project_store.py` (ledger) lived alongside `healer.py` (vault file mutator) inside `core/`.
2. **Split-Brain Source of Truth:** Mutable Markdown status views coexisted as peers with the append-only cryptographic event ledger.
3. **Absent OS Execution Broker:** Execution policies were enforced inside the same Python process rather than via OS primitives (`Landlock`, `rlimit`, `setsid` PGID kill).
4. **Multi-Process SQLite / Container Contention:** Per-agent stdio `power-mcp` processes and a bind-mounted `power-web` Docker container contended over SQLite WAL files and `~/.cache/power`.
5. **Core Coupling to `openai/mcpfs` & 2024 ML Weights:** Experimental `mcpfs` (5s fixed timeouts, Bash script exposure) and SHA-256 ML weight locks (`release/models.lock.json`, 2024 ONNX models) coupled core releases to ML artifacts.
6. **MCP Tool Bloat:** 21 MCP tools inflated agent context windows on every turn (`23,009` schema bytes baseline).

## Decision

P.O.W.E.R. transitions to a **hybrid Rust + Python bounded-context modular monorepo** anchored by a single-writer local daemon (`powerd`):

### 1. Bounded Contexts

- **`crates/power-ledger` (Rust, `#![forbid(unsafe_code)]`):** Authoritative single-writer SQLite WAL event store (`LedgerHandle` actor), SHA-256 JCS hash-chain, `TrustedReplayReceipt`, and Phase-4 historical/federated overlay separation — 100% golden-vector compatible with Python `v3.7.17`.
- **`crates/power-broker` (Rust):** OS-enforced constrained execution using Landlock ABI v5 filesystem + ABI v4 TCP network sandboxing, `RLIMIT_AS` / `RLIMIT_CPU` / `RLIMIT_NOFILE` / `RLIMIT_FSIZE`, `setsid()` + PGID timeout kill, `env_clear()`, JSON-aware secret redaction, and DNS-pinned SSRF filtering (`SandboxMode::SystemdUserScope` adds per-cgroup `-pTasksMax`, while `Bubblewrap` adds `--unshare-net`). HTTP `/api/v1/exec` is locked strictly to the read-only capability profile (`readonly`).
- **`crates/power-mcp` (Rust, `#![forbid(unsafe_code)]`):** MCP `2026-07-28` Streamable HTTP protocol engine exposing `<= 7` consolidated intent-oriented tools (`>60%` schema token reduction vs. 21-tool baseline), strict `Origin`/`MCP-Protocol-Version`/`Mcp-Method`/constant-time SHA-256 capability token checks, `SEP-2133` Skills, and `SEP-2663` Tasks + `ResolveContinuation`.
- **`crates/powerd` (Rust, `#![forbid(unsafe_code)]`):** Single-writer control-plane daemon owning SQLite WAL, `0600` UDS listener with Linux `SO_PEERCRED` UID verification, loopback Axum HTTP/WebSocket API + `/mcp`, unified W3C `trace_id` propagation, and graceful degradation when the knowledge sidecar is offline.
- **`crates/power-cli` (Rust, `#![forbid(unsafe_code)]`):** Native `<15ms` `power` CLI and sync `mcp-proxy` bridging legacy stdio MCP clients directly to `powerd.sock`.
- **`python/power-knowledge` (Optional Python Sidecar):** Isolated UDS JSON-RPC 2.0 (`contracts/knowledge_rpc.schema.json`) indexing incremental FTS5 (`lexical`) and dense vector/rerank (`hybrid`) caches outside the vault in `$XDG_CACHE_HOME/power/<vault-sha256-16>/index.db`. Calls external OpenAI-compatible HTTP SPI (`/v1/embeddings`, `/v1/rerank`; Apache-2.0 2026 defaults such as `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B`) with DNS-pinned SSRF checks and zero local ML weight locks.
- **`plugins/power-plugin-mcpfs` (Detached Optional Plugin):** Thin UDS `SO_PEERCRED` delegation client replacing embedded FUSE3 monolith code (`src/power_framework/mcpfs/`).
- **`web/` & `deploy/web/` (Thin Static SPA):** Zero-SQLite browser UI communicating strictly over loopback HTTP/WebSocket to `powerd`, removing all `:/brain:rw` and `power-web-cache` Docker bind-mounts.

### 2. Elimination of Split-Brain

The `powerd` event ledger (`crates/power-ledger`) is the sole canonical System of Record for workflow state and governance decisions. Vault Markdown views (`POWER_STATUS.md`, `POWER Control.base`) are regenerated deterministically with filesystem mode `0o400` (read-only projections) and never parsed back as authoritative ledger transitions.

### 3. Machine-Readable Contracts (`contracts/`)

Draft 2020-12 JSON Schemas (`contracts/ledger_event.schema.json`, `contracts/broker_exec.schema.json`, `contracts/knowledge_rpc.schema.json`) govern Rust serde + `schemars` and Python Pydantic v2 boundaries, enforced in CI (`rust-and-contracts` + `tach check --exact`).

## Consequences

- **Positive:** Single SQLite WAL writer eliminates lock contention and container WAL corruption; kernel-enforced Landlock sandbox protects host filesystem/network; `>60%` smaller MCP catalog saves agent context tokens; `powerd` remains available even if `power-knowledge` or external SPI endpoints stop; `<15ms` CLI startup avoids Python cold-start latency on every proxy/status call.
- **Negative / Migration Cost:** Dual-toolchain build (Cargo + uv/Python) in CI and release workflows; legacy `src/power_framework/` Python modules remain temporarily isolated under strict `tach` boundaries while callers complete transition to `powerd`.
