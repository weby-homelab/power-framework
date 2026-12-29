# Architecture

P.O.W.E.R. is an authoritative local-first control plane for verifiable AI-assisted software
engineering and Linux infrastructure operations. It bridges autonomous agents, developer tools,
and host operating systems via deterministic proof chains, broker-mediated execution boundaries,
and structured knowledge substrates.

See [ADR-0007: North-Star Control Plane Architecture](adr/0007-power-3.8-north-star-control-plane-architecture.md)
for the canonical product definition, Three Authorities, and end-to-end proof chain,
and [ADR-0009: Hybrid Rust `powerd` Control Plane](adr/0009-hybrid-rust-powerd-control-plane.md)
(which supersedes ADR-0007 Section 11) for the Rust `powerd` daemon, Landlock broker,
MCP `2026-07-28` compact surface, and optional `power-knowledge` sidecar topology.

## Hybrid Rust Control Plane (`v3.8+` — ADR-0009)

```text
contracts/*.schema.json (Draft 2020-12 Single Schema Authority)
  │
  ├── crates/power-ledger    ── Canonical SQLite WAL append-only ledger & Phase-4 replay
  ├── crates/power-broker    ── Landlock ABI v5/v4 sandbox + rlimit + secret redaction + SSRF
  ├── crates/power-mcp       ── MCP 2026-07-28 Streamable HTTP (7 tools, SEP-2133, SEP-2663)
  ├── crates/powerd          ── Single-writer daemon (SO_PEERCRED UDS + 127.0.0.1 HTTP/WS)
  ├── crates/power-cli       ── Native `power` CLI & <15ms `mcp-proxy` stdio forwarder
  ├── python/power-knowledge ── Optional UDS sidecar (FTS5/vector cache + external SPI)
  ├── plugins/power-plugin-mcpfs ── Detached UDS plugin delegating to `powerd`
  └── web/                   ── Thin static SPA (zero SQLite or vault bind-mounts)
```

In `v3.8+`, `release/models.lock.json` is retired in favor of the external
OpenAI-compatible `/v1/embeddings` and `/v1/rerank` SPI (Apache-2.0 2026 defaults),
while Obsidian `POWER_STATUS.md` and `POWER Control.base` are generated as `0o400`
read-only projections derived from `powerd`.

## Package layout

```
src/power_framework/
├── __init__.py         # Public API exports
├── py.typed            # PEP 561 marker
├── core/
│   ├── __init__.py     # Stable core exports; optional exports are lazy
│   ├── cli.py          # CLI entry point (argparse) — 27 commands
│   ├── constants.py    # Centralized constants (exclusion lists, skip files, system dirs)
│   ├── healer.py       # Frontmatter Healer
│   ├── markdown_checks.py  # Markdown quality checks
│   ├── models.py       # OKFMetadata, NoteType, NoteStatus
│   ├── parser.py       # YAML frontmatter parsing (PyYAML)
│   ├── linter.py       # Vault health + ROT audit + archive
│   ├── indexer.py      # Hierarchical index generation
│   ├── searcher.py     # Full-text search (FTS5/Vector/Hybrid/Reranked)
│   ├── chunker.py      # Semantic & contextual chunker (Anthropic Contextual Retrieval)
│   ├── metrics/        # Retrieval metrics (legacy discounted lexical gain; true UDCG deferred)
│   ├── application.py  # Stable typed use-case boundary for all transports
│   ├── control_plane.py # Content-free Markdown cockpit and optional Bases asset
│   ├── lifecycle.py    # Portable read-only session lifecycle adapters
│   ├── health_loop.py  # Cheap deduplicated health observations/backoff
│   ├── provenance.py   # Opt-in exact-byte evidence capture and verification
│   ├── project_models.py # Project State Engine domain contracts and schemas
│   ├── project_store.py  # Cryptographic append-only event ledger and SQLite store
│   ├── project_ingestion.py # Fail-closed event ledger ingestion and batch verification
│   ├── semantic_models.py # Typed provenance-bound semantic knowledge entities
│   ├── semantic_compiler.py # Deterministic semantic compilation and contradiction taxonomy
│   └── utils.py        # Path safety, atomic writes, version, rate limiter
├── experimental/       # Optional adapters, never imported by core startup
│   ├── embeddings.py    # Dense embedding managers
│   ├── reranker.py      # Cross-encoder and opt-in rerankers
│   ├── query_expansion.py # Synonym/LLM query expansion
│   ├── relations.py     # Graph relation suggestions
│   ├── rot_scoring.py   # Semantic ROT scoring
│   └── graph_extraction.py # Untrusted graph candidates
├── mcp/
│   ├── __init__.py     # Package marker (lazy exports)
│   ├── entrypoint.py   # public power-mcp launcher and preflight
│   ├── policy.py       # Shared fail-closed capability profiles & scope boundary
│   ├── preflight.py    # dependency-light vault boundary check
│   ├── redaction.py    # Credential redaction and subprocess env scrubbing
│   └── power_server.py # legacy stdio server (21 tools; superseded by 7-tool Rust crates/power-mcp in ADR-0009)
├── (mcpfs detached)    # Detached into plugins/power-plugin-mcpfs/ in ADR-0009
└── web/                # legacy Python Web adapter (superseded by thin static web/ SPA)

tests/
├── test_cli.py         # CLI functional tests
├── test_healer.py      # Healer unit tests
├── test_indexer.py     # Indexer unit tests
├── test_integration.py # Full-cycle integration tests
├── test_linter.py      # Linter tests
├── test_mcp_server.py  # MCP tool tests
├── test_markdown_checks.py  # Markdown quality tests
├── test_models.py      # Model validation tests
├── test_parser.py      # Parser tests
├── test_relations.py   # Relation suggestions tests
├── test_rot.py         # ROT audit tests
├── test_rot_scoring.py # A2 scoring tests
├── test_searcher.py    # Search scoring tests
└── test_security.py    # Path traversal + atomic write tests
```

## Design decisions

- **`src/` layout** — Standard Python packaging, prevents import confusion
- **Official MCP Python SDK v2** — Modern MCP server/client primitives with
  2026-07-28 protocol interoperability, structured `ToolError`, async tools,
  and stdio transport
- **Pydantic v2** — `model_dump()`, strict validation, `field_validator`, UTC-aware timestamps
- **Atomic file writes** — `os.replace()` for crash-safe config persistence
- **Path traversal protection** — `Path.relative_to()` boundary checking (not string-prefix)
- **SSRF hardening** — external checks resolve all A/AAAA records, reject every
  non-global address, pin direct connections, and revalidate bounded redirects;
  LLM origins require an explicit HTTPS allowlist
- **XDG cache dir** — each vault receives a stable UUID in `.power/vault.json`
  and an isolated DB at `~/.cache/power-framework/vaults/<vault-uuid>/search.db`.
  `power sync` builds a complete staged generation, validates source coverage
  and SQLite integrity, then atomically publishes it; a failed stage keeps the
  previous active DB readable.
- **Centralized constants** — `core/constants.py` as single source for all exclusion lists, skip files, system dirs
- **Strict mypy** — All core source modules pass `--strict` type checking
- **Transport boundary** — transition Python `power-mcp` uses local stdio only;
  in `v3.8.x`, Rust `powerd` serves authenticated loopback Streamable HTTP `/mcp`
  (`2026-07-28`), and the thin static `power-web` container proxies same-origin
  `/api/*` and `/mcp` on loopback port `8080` without running MCP itself.

## API boundaries

- **Core library** — Stable FTS, parsing, mutation, handoff and application logic lives in `power_framework.core`. Optional dense, graph and ROT adapters live in `power_framework.experimental` and are loaded only when requested.
- **CLI** — Thin argparser wrapper delegating to core functions. Entry: `power_framework.core.cli:main`.
- **MCP server** — Thin orchestration layer delegating to the application
  boundary for stable use cases. Uses `asyncio.to_thread()` for filesystem I/O;
  legacy tools retain compatibility wrappers while new workflows use typed
  envelopes and content-free receipts.
- **Lifecycle and health** — Native hooks are optional; every supported client
  has the portable MCP + Skill contract. Cheap health checks call lightweight
  doctor only, never load a model, use network, or mutate vault content.
- **Optional boundary** — `core.__init__` does not eagerly import embeddings,
  rerankers, graph/relation, query-expansion or ROT implementations. Compatibility
  module paths remain lazy shims while canonical implementations are under
  `power_framework.experimental`.
- **Human cockpit fallback** — `power control-plane` always supports the
  conflict-safe `POWER_STATUS.md` view. `--obsidian-base` adds a marker-owned
  `POWER Control.base` with four optional tables; removing it is scoped to that
  generated file and cannot remove user notes.
- **No circular dependencies** — Core never imports from `mcp`. `mcp` imports
  only from `core`. The detached `plugins/power-plugin-mcpfs/` plugin
  communicates with `powerd.sock` over UDS (`SO_PEERCRED`) and never imports
  from internal monolith packages.

## Project State Engine replay authority

Phase 3 semantic candidates are not authoritative merely because an event has a
valid hash chain or a caller supplies a `TrustedReplayReceipt` or
`VerifiedReplayBatch`. `compile_events()` treats caller-provided streams as
untrusted unless an explicit vault root is used to independently verify exact
ordered membership in the canonical Phase 2 ledger. The receipt is audit
evidence of that verification, not a bearer credential; `compile_ledger_replay()`
is the preferred authoritative entry point.

### Phase-4 temporal authority

Phase 4 keeps two projections separate:

- **Historical PSE governance state** is reconstructed only from the canonical
  event sequence and sequence-bound `dor.evaluated` / `dod.evaluated` evidence.
  Task/decision association, RACI, evidence, approval, and completion authority
  must already exist at or before the evaluated sequence. A later authority
  cannot authorize an earlier transition.
- **Current federated composed state** is produced after historical replay by
  overlaying the currently active TaskStore and DecisionService relationships.
  The overlay updates task readiness, decision status, and health projections;
  it never rewrites `phase_history` or historical transition legality.

Snapshots represent the historical prefix through sequence `K`. Authoritative
restore replays the canonical prefix and tail first, then applies the current
federation overlay. Historical replay determinism means the same canonical PSE
history plus the same versioned governance evidence yields the same lifecycle
history. Current composed-state determinism additionally includes the current
TaskStore and DecisionService snapshots, so live subsystem drift may change the
composed `state_revision` without changing historical phase validity.

## Canonical retrieval registry

`SEARCH_MODE_REGISTRY` in `core/searcher.py` is the executable retrieval
contract. The table below is verified in CI; aliases are intentionally excluded
because they are compatibility input, not canonical modes.

| Mode | Candidate sources | Fusion | Reranker | Requires dense index |
| --- | --- | --- | --- | --- |
| `fts` | `fts` | — | no | no |
| `vector` | `tf_vector` | — | no | no |
| `hybrid` | `fts + tf_vector` | `rrf` | no | no |
| `semantic` | `dense` | — | no | yes |
| `reranked` | `fts + tf_vector + dense` | `rrf` | yes | yes |
| `graph_assisted` | `fts + tf_vector + graph` | `rrf_graph` | no | no |

The current default is `auto`, not `reranked`: it uses a verified dense
generation only when the canonical runtime and local model snapshot are ready;
otherwise it uses FTS and labels the actual mode and fallback reason. Explicit
`semantic` remains fail-closed when its dense contract is unavailable unless the
caller enables the documented, labelled fallback.

## Canonical model contract (transition Python local ONNX path)

- Dense embeddings: `BGEM3OnnxManager`,
  `aapot/bge-m3-onnx@76a603396f5eb9f03ed51bbab8f4893fcea7b2fe`.
- Cross-encoder reranking: `BGEM3Reranker`,
  `onnx-community/bge-reranker-v2-m3-ONNX@6f5ff65298512715a1e669753bc754d2bc8f367b`.
- `jinaai/jina-reranker-v2-base-multilingual` is CC-BY-NC-4.0 and available
  only through the explicit `POWER_RERANKER=jina` plus
  `POWER_ALLOW_NONCOMMERCIAL_MODELS=1` opt-in.

In `v3.8.0+`, `release/models.lock.json` was removed from core releases and
`power-knowledge` delegates semantic embeddings and reranking over external
OpenAI-compatible HTTP SPI endpoints (`/v1/embeddings`, `/v1/rerank`). The local
ONNX models above apply only to the optional transition Python path under
`src/power_framework/experimental/` and do not constitute a performance or
quality guarantee.
