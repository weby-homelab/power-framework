# P.O.W.E.R. Control Plane — Agent Instructions

Authoritative local-first control plane for verifiable AI-assisted software engineering
and Linux infrastructure operations, with structured Second Brain knowledge substrate.
In `v3.8.4` (`ADR-0009`), the primary surface is the Rust `powerd` daemon + `power` CLI
(`5` subcommands) + MCP `2026-07-28` (`7` compact operations); the transition Python runtime
remains available with `power` (27 top-level commands) and local stdio `power-mcp` (21 tools).

## Core Governance Invariants

All agent actions in this repository must strictly adhere to the two inviolable principles of [ADR-0007](../docs/adr/0007-power-3.8-north-star-control-plane-architecture.md) and the hybrid daemon topology of [ADR-0009](../docs/adr/0009-hybrid-rust-powerd-control-plane.md):
1. **`LLM OUTPUT NEVER GRANTS AUTHORITY`** — Model completions are untrusted proposals; execution requires deterministic verification and approval gates.
2. **`DERIVED STATE MUST NEVER SILENTLY BECOME CANONICAL AUTHORITY`** — Indexes, embeddings, and graphs are rebuildable projections. Canonical truth lives exclusively in Git history, signed commits, and verified CAS artifacts.

## Project Structure

```
crates/                    # Native Rust control plane (v3.8.4 / ADR-0009)
  powerd/                  #   single-writer daemon (SO_PEERCRED UDS + loopback HTTP/WS + /mcp)
  power-ledger/            #   SQLite WAL append-only ledger + SHA-256 hash chain
  power-broker/            #   Landlock FS/TCP + rlimit + setsid + SSRF + redaction sandbox
  power-mcp/               #   MCP 2026-07-28 server (7 compact intent operations)
  power-cli/               #   <15ms `power` CLI & synchronous `power mcp-proxy`
python/power-knowledge/    # Optional Python sidecar (FTS5 + OpenAI-compatible HTTP SPI)
plugins/power-plugin-mcpfs/# Detached optional UDS diagnostic plugin (SO_PEERCRED, no FUSE3)
contracts/                 # Draft 2020-12 JSON Schemas (single schema authority)
web/, deploy/web/          # Thin static SPA Web Cockpit (zero SQLite/vault bind-mounts)
src/power_framework/       # Transition Python library & compatibility runtime
  core/                    #   models, parser, indexer, linter, searcher, application service, CLI
  mcp/                     #   official MCP SDK v2 stdio server (21 async tools) + policy/redaction
tests/                     # Pytest suite; CI enforces coverage >=70%
scripts/                   # Dev/CI utilities (incl. check_doc_drift.py)
docs/                      # MkDocs-material documentation site (incl. archived v3.7 docs/mcpfs/)
skills/                    # MCP skill definitions (power, power-mcpfs)
```

## Development Commands

```bash
uv sync --locked --all-packages --group dev --extra semantic --extra rerank --extra web
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
pytest tests/ -v                               # Run Python tests (coverage >=70%)
ruff check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
ruff format --check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
mypy src/power_framework/                      # Type check (strict mode)
tach check --exact                             # Module boundary check
python scripts/check_doc_drift.py              # Doc-drift gate
pre-commit run --all-files                     # Git hooks (ruff + mypy + pip-audit)
```

## Coding Conventions

- **Types**: Strict Pydantic v2 models for all API/data boundaries (`core/models.py`)
- **Style**: Ruff (select E/F/W/I/N/UP/B/A/SIM/TCH/S/C4/DTZ/T20/PT/RUF/PERF/RET/LOG/FIX), line-length 100, 4-space indent, `snake_case`
- **Validation**: `pydantic.Field` with `description` and governance fields (`owner`, `status`, `expiry`, `related`)
- **Concurrency**: `ThreadPoolExecutor` with strict 50% CPU cap: `max_workers = max(1, (os.cpu_count() or 4) // 2)` (never raw threads or unbounded pools)
- **Commits**: GPG-signed (`git commit -S`), conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`)

## Architecture

| Module                | Purpose                                                |
| --------------------- | ------------------------------------------------------ |
| `core/models.py`      | Pydantic v2 OKF schemas + Graph RAG fields             |
| `core/parser.py`      | Safe YAML frontmatter parsing                          |
| `core/indexer.py`     | Recursive bounded catalog generation (index.md + _index*.md) |
| `core/linter.py`      | Health checks: links, metadata, orphans, stale/expired |
| `core/searcher.py`    | FTS5/dense/hybrid/reranked search (`auto` default; labelled FTS fallback) |
| `experimental/embeddings.py` | Optional BGE-M3 ONNX (1024d) + MiniLM fallback       |
| `mcp/policy.py`, `mcp/redaction.py` | Shared fail-closed profiles (`disabled`, `readonly`, `operator`), `--project` isolation, and credential redaction |
| `mcp/power_server.py` | Transition official MCP SDK v2 server, 21 async tools over local stdio (optional policy hook via `POWER_MCP_POLICY_PROFILE`) |
| `plugins/power-plugin-mcpfs/` | Detached optional UDS diagnostic plugin delegating to `powerd.sock` (`SO_PEERCRED`, no FUSE3 mount adapter; replaces retired `src/power_framework/mcpfs/`) |

## Workflow

1. Branch from `main`: `feature/name` or `fix/name` (sequential single-branch development on `main`)
2. Implement with tests (regression coverage required; follow `.agents/testing-profile.yaml` and global `lean-agentic-testing` skill: focused `T1–T4` checks during iteration, `T6` conservative fallback on unknown impact/schemas/lockfiles/global fixtures)
3. Run full gate before PR: `ruff check . && mypy src && tach check --exact && pytest tests/ -v` (plus Rust `cargo fmt --all -- --check && cargo clippy --workspace --all-targets -- -D warnings && cargo test --workspace` when touching `crates/` or `contracts/`; docs-only edits run `scripts/check_doc_drift.py` and `mkdocs build --strict`)
4. GPG-signed commit, publish branch through authenticated GitHub REST, open PR
5. CI must pass (tests, ruff, mypy, CodeQL, coverage >=70%)
6. Squash-merge after review

## Key Dependencies

- Base: `pydantic>=2.0`, `pyyaml>=6.0`, `pathspec>=0.12`, `defusedxml>=0.7.1` — offline FTS/core path
- `semantic` extra: `onnxruntime`, `tokenizers`, `huggingface-hub`, and `numpy`
- `rerank` extra: `fastembed` and its explicit neural runtime dependencies
- `mcp`/`remote`: `mcp>=2.0,<3.0` — official local MCP server/client SDK

## Skills (on-demand)

- `holistic-analysis` — Codebase analysis + step-by-step verification protocol
- `cleanup-branches` — Remove merged git branches
- `power` — Native `v3.8.x` control-plane workflow (`powerd`, `power mcp-proxy`, 7 MCP tools, 5 Rust CLI subcommands)
- `power-mcpfs` — Safety guidance for the optional `power-plugin-mcpfs` diagnostic client and native `powerd` MCP transport (no FUSE3 mount adapter in `v3.8.x`)

The canonical search default is `auto`: verified dense only when the local
generation/provider is ready, otherwise an explicit FTS result with fallback
metadata. Detailed dev guide: `CONTRIBUTING.md` | Full docs: `docs/` | CI:
`.github/workflows/`
