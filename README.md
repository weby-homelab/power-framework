<p align="center">
  <b>ENG</b> | <a href="README.ua.md">UKR</a>
</p>

# P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane

**Search a local Markdown vault, open the source behind a result, govern autonomous tool execution via a single-writer Rust daemon (`powerd`), and share one canonical state between humans and AI agents.**

In `v3.8.5` (hybrid architecture introduced in `v3.8.0` / `ADR-0009`), P.O.W.E.R. combines the native Rust control plane (`powerd`, `power-ledger`, `power-broker`, `power-mcp`, `power`) with the optional Python knowledge sidecar (`power-knowledge` over OpenAI-compatible SPI) and the transition Python runtime (`power-framework` CLI/MCP). Agents connect via synchronous stdio (`power mcp-proxy` / legacy `power-mcp`) or Streamable HTTP MCP `2026-07-28`; humans use CLI or the thin static Web SPA container (`deploy/web/`, zero host SQLite/vault bind-mounts).

The Obsidian Second Brain is a first-class supported data substrate and memory tier within the control plane, providing structured knowledge retention, OKF frontmatter validation, and hybrid Graph RAG retrieval without usurping canonical authority.

[![CI](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/weby-homelab/power-framework?logo=github)](https://github.com/weby-homelab/power-framework/releases)
[![Python 3.13–3.14](https://img.shields.io/badge/Python-3.13--3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![CodeQL](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml)
[![Docs](https://img.shields.io/badge/docs-mkdocs--material-8A2BE2?logo=materialformkdocs)](https://weby-homelab.github.io/power-framework/)
[![OKF BundleDex](https://bundledex.net/static-badge.svg)](https://bundledex.net)
[![MCP Marketplace](https://img.shields.io/badge/MCP%20Marketplace-Indexed-blueviolet)](https://getlulu.dev/mcps)
[![Discovery](https://img.shields.io/badge/discovery-experimental%2Fcustom--discovery-8B5CF6?logo=openai&logoColor=white)](.agents/AGENTS.md)

---

**Start here:** [User Manual](docs/guides/user-manual.md) ([UA](docs/guides/user-manual.ua.md)) · [Universal AI Agent Deployment Guide](docs/guides/agent-deployment.md) ([UA](docs/guides/agent-deployment.ua.md)) · [Install on Linux](docs/quick-start-linux.md) · [Connect an MCP client](#mcp-server-setup) · [Run the Web UI with Docker](#supported-deployment-profiles) · [POWER 3.8.5 Release Notes](docs/release-3.8.5.md) ([3.8.4](docs/release-3.8.4.md) · [3.8.3](docs/release-3.8.3.md) · [3.8.2](docs/release-3.8.2.md) · [3.8.1](docs/release-3.8.1.md) · [3.8.0](docs/release-3.8.0.md)) · [Hybrid Rust `powerd` Control Plane (ADR-0009)](docs/adr/0009-hybrid-rust-powerd-control-plane.md).

For downloads, use the [latest published release](https://github.com/weby-homelab/power-framework/releases/latest). For what changed between versions, read the [changelog](CHANGELOG.md).

## 🛡️ Core Principles: Proof Chain & Three Authorities

Autonomous agent operations are governed by two inviolable system invariants:

1. **`LLM OUTPUT NEVER GRANTS AUTHORITY`** — Language model outputs are untrusted proposals. All state transitions, tool invocations, and completion claims require deterministic verification.
2. **`DERIVED STATE MUST NEVER SILENTLY BECOME CANONICAL AUTHORITY`** — Indexes, embeddings and summaries are derived from sources. Verify a claim against the original note, task record, revision or receipt; a search match is not proof.

### The POWER Proof Chain

The architecture distinguishes the stages of a verified change:
$$\text{Goal} \longrightarrow \text{Evidence} \longrightarrow \text{Plan} \longrightarrow \text{Authority} \longrightarrow \text{Action} \longrightarrow \text{Verification} \longrightarrow \text{Receipt} \longrightarrow \text{Canonical State}$$

```mermaid
flowchart LR
    G["Goal"] --> E["Evidence"]
    E --> P["Plan"]
    P --> A["Authority Check"]
    A --> Act["Broker Action"]
    Act --> V["Verification Gate"]
    V --> R["Receipt"]
    R --> S[("Canonical State")]
```

### The Three Authorities

| Authority | Domain | Enforcement Mechanism |
|---|---|---|
| **Authority of Truth** | Canonical repository & system state | Source files, recorded revisions and verification receipts; `log.md` is a Markdown change log, not an immutable store |
| **Authority of Action** | System mutations & tool execution | Tool broker, capability manifest, explicit human approvals, path boundary checks |
| **Authority of Completion** | Task termination & gate signoff | Tiered verification gates, empirical test/linter receipts, non-empty proof logs |

---

## Why P.O.W.E.R.?

Unlike generic knowledge management tools or naive agent wrappers, P.O.W.E.R. provides an **authoritative, local-first control plane**:

- **Verifiable results** — Use the source revision and verification receipt for a claim. A successful search or a passing unit test is not a release receipt.
- **AI-native metadata substrate** — Pydantic v2 schemas enforce strict OKF frontmatter, so every note is machine-readable; includes governance fields (`owner`, `status`, `expiry`) and Graph RAG links (`related`).
- **Selective reading** — use `index.md` to choose a folder, then its `_index.md` to find the note. You don't need to load the whole vault into an agent's context.
- **Knowledge Graph & Sub-Indexes** — `related` field connects notes across the vault; visualized in sub-indexes for Graph RAG workflows.
- **Freshness Monitoring** — linter detects stale/expired notes based on `expiry` metadata field.
- **Approved session notes** — `synthesize_session` (on the transition Python `power-mcp` server) takes caller-supplied content and requires explicit approval before writing. Connecting an agent does not automatically save conversations.
- **Single-writer Rust daemon (`powerd`) & `power-ledger`** — Owns the canonical SQLite WAL ledger via a single actor thread (eliminating multi-process `SQLITE_BUSY`), serves `0600` UDS with Linux `SO_PEERCRED` peer UID verification, exposes bearer-token-guarded loopback HTTP/WebSocket APIs, and enforces SHA-256 hash-chain + Phase-4 temporal authority (`#![forbid(unsafe_code)]`).
- **Constrained Linux execution broker (`power-broker`)** — Runs workspace commands under kernel Landlock filesystem/TCP boundaries (`CompatLevel::BestEffort`), `setrlimit`, `setsid()` process-group cleanup, DNS-pinned SSRF denial, `env_clear()`, and JSON-aware secret redaction. HTTP `/api/v1/exec` is locked to `readonly` (`403 Forbidden` for `workspace_write`).
- **MCP-native runtime (`2026-07-28` + transition Python SDK v2)** — Connect AI agents via `power mcp-proxy` (dynamic `protocolVersion` negotiation with notification reply suppression since `v3.8.2`) or Streamable HTTP `/mcp` with `7` compact intent operations (`SEP-2133` Skills, `SEP-2663` Tasks + `Resolve`), alongside the transition Python `power-mcp` server exposing 21 MCP tools over local stdio (rejecting non-boolean `approved` values on the wire since `v3.8.3`).
- **Optional knowledge sidecar (`power-knowledge`)** — Isolates FTS5 lexical search, incremental indexing, and OpenAI-compatible HTTP SPI (`/v1/embeddings`, `/v1/rerank`) over private `knowledge.sock` with graceful `powerd` degradation when offline, plus `0o400` read-only vault projections.
- **Truthful agent discovery** — call `get_server_info` first (or `power doctor`) to verify the running package version, vault boundary, coverage, and explicit provider binding state; the default discovery call performs no model load or network access. `power doctor <path> --verify-index-freshness` (`v3.8.3`) emits a read-only, content-free dual-index freshness receipt (exit `0/1/2`).
- **Windows-safe rename** — `power rename` uses `os.replace()` for the physical move, so renaming onto an existing destination works on Windows instead of raising `FileExistsError`.
- **Bounded concurrency & 50% CPU throttling** — hard worker bounds (`max_workers <= max(1, os.cpu_count() // 2)`) and native-library thread settings (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `POWER_EMBED_NUM_THREADS`) ensure P.O.W.E.R. never starves host resources. These are not a system-wide CPU or memory quota.
- **Detached POWER MCPFS Bridge (optional UDS plugin)** — extracted from core in `v3.8.0` into `plugins/power-plugin-mcpfs/`, providing a minimal `PowerdUdsBridgeClient` (`powerd.sock`, `SO_PEERCRED`) and `powerd` diagnostics (without shipping a FUSE3 mount adapter).
- **Current `v3.8.5` release** — published under the `core-cli-mcp-v1` Linux release profile (`power-framework` wheel/sdist, `power-knowledge` sidecar wheel/sdist, `powerd` + `power` `linux-x86_64` archive + `powerd.service` unit, hash-pinned native lock, SPDX SBOM, Linux upgrade matrix, and GitHub provenance attestations; no prebuilt Web container image is published in `v3.8.5`, while thin static SPA Web source remains in `web/` and `deploy/web/`). Platform support remains bounded by the [support matrix](docs/support-matrix.md).

## For AI Agents

P.O.W.E.R. is designed to be operated by human workflows and AI agents alike.
Agents (Antigravity, OpenCode, Claude Code, Gemini, Codex, Devin, DeepSeek) should read
the universal deployment guide and role-specific docs before touching a vault:

- **[User Manual](docs/guides/user-manual.md)** ([Українська версія](docs/guides/user-manual.ua.md)) — clear day-to-day manual for the `power` CLI, compact intent operations via AI agents, vault workflows, and quick troubleshooting
- **[Universal AI Agent Deployment Guide](docs/guides/agent-deployment.md)** ([Українська версія](docs/guides/agent-deployment.ua.md)) — end-to-end service deployment (`powerd`, `power mcp-proxy`, MCP `2026-07-28`, `power-knowledge`, SPA Web UI), self-check script, and fail-closed rollback
- **[Clean installation](docs/getting-started.md)** — isolated runtime, new vault,
  executable acceptance gate, FTS, and MCP preflight
- **[Windows 11 25H2](docs/windows-11-installation.md)** — informational setup
  notes, not a supported release profile
- **[CLI reference](docs/cli.md)** — all 27 commands, flags, and actual exit behavior
- **[MCP server](docs/mcp-server.md)** — all 21 governed tools, rate limits,
  configured-vault boundary, and untrusted retrieval contract
- **[MCP client onboarding](docs/mcp-client-onboarding.md)** — golden configs for
  Claude Desktop/Code, Gemini CLI, Codex, and OpenCode
- **[MCPFS Bridge Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md)** —
  archived `v3.7` Linux FUSE3 progressive-disclosure workflow, `$MOUNT/search`,
  [`MCPFS Installation`](docs/mcpfs/POWER-MCPFS-INSTALLATION.md), and
  [`MCPFS Security`](docs/mcpfs/POWER-MCPFS-SECURITY.md)
- **[Migration guide](docs/migration-guide.md)** — 6-phase, manifest/hash-driven
  migration from any Markdown source methodology into a canonical POWER vault
- **[POWER 3.8.5 release notes](docs/release-3.8.5.md)** ([3.8.4](docs/release-3.8.4.md) · [3.8.3](docs/release-3.8.3.md) · [3.8.2](docs/release-3.8.2.md) · [3.8.1](docs/release-3.8.1.md) · [3.8.0 EN](docs/release-3.8.0.md) · [3.8.0 UA](docs/release-3.8.0.ua.md)) — `powerd.service` systemd ordering-cycle fix, `RuntimeDirectoryPreserve=yes`, Lean Testing v2.0 pilot profile, and hermetic test cache isolation
- **[Documentation inventory](docs/documentation-inventory.ua.md)** — audited
  entry points, linked documents, corrected drift, and evidence boundaries
- **[Platform support matrix](docs/support-matrix.md)** — Linux profiles (verified on Ubuntu CI; matrix tagged for `v3.8.5`) and conditional model support. For an installed release, use its tagged matrix and evidence, not test results from a different version.

## Quick Start (Linux)

[Follow the Linux quick start](docs/quick-start-linux.md) to install POWER (`v3.8.5` release artifacts) and check a new vault, or use the [Universal AI Agent Deployment Guide](docs/guides/agent-deployment.md) for full `powerd` + `power-knowledge` service provisioning.

## Supported deployment profiles

**Profile A — headless / agent server** runs the native Rust control-plane daemon
`powerd` (`powerd.sock`, `SO_PEERCRED`), `power` CLI with synchronous `power mcp-proxy`
(or MCP `2026-07-28` HTTP `/mcp`), optional `power-knowledge` sidecar (`knowledge.sock`),
and/or the transition `power-framework[mcp]` (`power-mcp`) runtime with the host-side
POWER Skill and one canonical vault. Docker and Web UI are not required.

**Profile B — full human + agent server** starts from Profile A and adds
one separately built matching `power-web` container from `deploy/web/`
(`v3.7.15`–`v3.8.5` releases under `core-cli-mcp-v1` do not publish a prebuilt
Web container image, while the thin static SPA source in `web/` and `deploy/web/`
remains in the repository). The container serves static assets + `/healthz` and
same-origin proxies `/api/*` and `/mcp` to host `powerd` (`POWERD_API_URL=http://host.docker.internal:7420`),
has **zero SQLite or vault bind-mounts**, runs non-root on loopback `127.0.0.1:8080`,
and leaves HTTP `POST /api/v1/exec` restricted to `readonly` (`403` for `workspace_write`).
See [`deploy/web/README.md`](deploy/web/README.md) and [`docs/guides/agent-deployment.md`](docs/guides/agent-deployment.md)
for capability-token configuration and authenticated remote access.

## Development install (Linux)

Contributors on Linux should clone into a durable development
directory, create a venv, and follow [CONTRIBUTING.md](CONTRIBUTING.md). Inspect
local changes before pulling; documentation does not provide an updater that
resets a working tree.

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python3 -m venv .venv
source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --group dev
power --version
```

## Windows 11 25H2 installation (deferred)

Windows 11 25H2 remains outside the `v3.8.5` supported-platform boundary. The
dedicated [Windows 11 25H2 guide](docs/windows-11-installation.md) describes a
separate installation and host-validation path; it is not a Stable release
platform certification.

No Windows CI, upgrade-matrix, compatibility, performance, or GPU claim is
made for `v3.8.5`. Windows and macOS have no scheduled release target.

## What's inside this development checkout

| Feature                          | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **CLI**                          | 27 transition Python commands (`power doctor` for read-only diagnostics, `power connect` for local MCP setup, `power integrations` for `doctor`, `mcp-config`, `skill-check`, `skill-install`, and `install`, `power cache` for namespace hygiene, `power import`, `power memory`, `power handoff`, `power task`, and `power infra` for the local broker), alongside the `<15 ms` Rust `power` CLI (`status`, `ledger`, `exec`, `search`, `mcp-proxy`) |
| **MCP Server**                   | `7` compact intent operations (`2026-07-28`) via Rust `powerd` / `power mcp-proxy`, plus 21 MCP tools in the transition Python `power-mcp` stdio server (memory context, proposal, apply, validation, history, `handoff_work`, `infra_action`, and search-index sync) |
| **MCPFS Bridge (Opt-In Plugin)** | Detached external UDS plugin [`plugins/power-plugin-mcpfs/`](plugins/power-plugin-mcpfs/) (attaches `power integrations mcpfs doctor` on the transition Python CLI, or runs via `power_plugin_mcpfs.cli:main`) delegating over `powerd.sock` with `SO_PEERCRED` peer UID verification without shipping a FUSE3 adapter; archived `v3.7` FUSE3 bridge docs live in `docs/mcpfs/` |
| **OKF Validation**               | Pydantic v2 schemas enforce strict metadata on every note with governance (`owner`, `status`, `expiry`)                                                                                                                                                                                                                                                                                                                                                                             |
| **Knowledge Graph (Graph RAG)**  | `related` field in OKF frontmatter supporting `TypedRelation` (path, relation, confidence) with BFS traversal and Mermaid diagram export (`to_mermaid`)                                                                                                                                                                                                                                                                                                                             |
| **Freshness Monitoring**         | Linter flags stale/expired notes by checking `expiry` dates, ensuring your vault stays current                                                                                                                                                                                                                                                                                                                                                                                      |
| **Approved session synthesis** | The caller supplies the note content. The transition `power-mcp` tool refuses to write without explicit approval. |
| **ROT Audit**                    | Detects redundant, outdated, and trivial notes using dense embedding semantic deduplication and LLM fact contradiction checks                                                                                                                                                                                                                                                                                                                                                       |
| **Auto-Archive**                 | Automatically archives stale notes to `04_Archive/` — `power archive <path>` with dry-run preview                                                                                                                                                                                                                                                                                                                                                                                   |
| **Healer**                       | Auto-fixes missing/invalid frontmatter fields with per-note failure isolation and foreign-field quarantine — `power heal <path>`                                                                                                                                                                                                                                                                                                                                                                           |
| **Markdown Checks**              | Detects trailing whitespace, inconsistent list markers, header jumps, missing code language — `power markdown-check <path>`                                                                                                                                                                                                                                                                                                                                                         |
| **Relation Suggestions**         | Keyword & tag overlap analysis for Graph RAG enrichment — `power suggest-related <path>`                                                                                                                                                                                                                                                                                                                                                                                            |
| **Cron Maintenance**             | Runs lint + index + rot audit in one command — `power cron <path>`                                                                                                                                                                                                                                                                                                                                                                                                                  |
| **Retrieval modes**              | `auto` (verified dense when ready, otherwise labelled FTS), FTS5 (BM25), local TF vector, Hybrid (RRF), explicit Semantic and **Reranked** modes. Explicit dense modes fail closed with a `power sync` remediation message when assets are missing or incompatible; auto exposes the actual mode and fallback reason. Quality and resource figures require versioned evidence before any host-independent claim. |
| **Cross-Encoder Reranker**       | In the transition Python local ONNX path (`experimental/reranker.py`), the default BGE reranker (`onnx-community/bge-reranker-v2-m3-ONNX`) is an Apache-2.0 ONNX snapshot with SHA-256 checks; local `jinaai/jina-reranker-v2-base-multilingual` is CC-BY-NC-4.0 and requires `POWER_RERANKER=jina` + `POWER_ALLOW_NONCOMMERCIAL_MODELS=1`. In `v3.8.x` (`power-knowledge`), reranking uses the external OpenAI-compatible HTTP SPI (`/v1/rerank`). |
| **Hierarchical Index**           | `index.md` (navigation map) + recursive per-folder catalogs for token-efficient AI reading. Each generated page uses explicit links, carries a POWER ownership marker, and stays within a 32 KiB UTF-8 budget via `_index-N.md` pagination.                                                                                                                                                                                                                 |
| **Graph RAG v2**                 | Phase 3 relation suggester: explicit OKF `related` links contribute a strong curated signal, fused with keyword/tag overlap into a **weighted, bidirectional similarity graph** with weighted BFS and degree/weight centrality (`power suggest-related --v2`). Confident predictions only, no fabricated links.                                                                                                                                                                     |
| **ColBERT Opt-In Reranker**      | Phase 3 `POWER_RERANKER=colbert` enables late-interaction ColBERT reranking (requires ≥16 GB RAM, otherwise skipped); it is **off by default**. The canonical fallback is the license-clean BGE ONNX reranker; Jina is available only through its explicit non-commercial opt-in.                                                                                                                                                                                                   |
| **Synthesize Auto-Ingest**       | `power synthesize <path>` mirrors MCP `synthesize_session`: the caller supplies classification and content; POWER validates metadata, writes through the vault mutation boundary, regenerates the hierarchical index, appends `log.md`, and runs lint.                                                                                                                                                                                                                           |
| **Search-quality metric status** | The former `UDCG@5` value is a legacy normalized discounted lexical proxy, not EACL-2026 UDCG, and is diagnostic only. No release-quality claim is made until true UDCG has paper-backed reference vectors.                                                                                                                                                                                                                                                                         |
| **CI/CD**                        | Hermetic Rust (`fmt`, `clippy`, `test`) + Python tests, CodeQL SAST, `pip-audit`, `tach` boundary enforcement, doc-drift/MkDocs gates, and provenance-attested GitHub Releases under the `core-cli-mcp-v1` release contract. |
| **Documentation**                | Full [mkdocs-material site](https://weby-homelab.github.io/power-framework/) with API reference and guides                                                                                                                                                                                                                                                                                                                                                                          |

## Migrate an existing vault

Six-phase, fail-closed protocol for any AI agent to migrate an existing
Markdown knowledge base into the canonical P.O.W.E.R. structure with an
immutable source, verified backup, manifest, body/attachment hashes, link
reconciliation, executable gates, and rollback record:

- **[English: AI Agent Migration Guide](docs/migration-guide.md)** — current 6-phase protocol and real MCP/CLI boundaries
- **[Українська: Ґайд міграції для AI-агента](docs/migration-guide.ua.md)** — покроковий протокол для будь-якого AI-агента

## 🗂️ Methodology compatibility

P.A.R.A., C.O.D.E., GTD, Zettelkasten, LYT, Johnny.Decimal, flat, and custom
trees are supported as **source methodologies** for migration. Full P.O.W.E.R.
hierarchical navigation uses the canonical top-level folders created by
`power init`; MCP note writes and sub-index reads also enforce their documented
canonical scope. Follow the migration guide instead of assuming an arbitrary
existing tree already has the full POWER contract.

Lint and content search can inspect valid notes outside canonical folders, but
`power index` catalogs only `00_Inbox`, `01_Projects`, `02_Areas`,
`03_Resources`, `04_Archive`, `06_Daily_Logs`, and `PROTOCOLS`. This distinction
prevents a partial in-place adoption from being described as a completed
migration.

### Domain-first placement and retrieval

For domain routing inside the canonical vault, create `.power/domains.yaml` and keep directory and
filename names meaningful: these are the first navigation signals for an AI
agent. OKF frontmatter remains the validated provenance and lifecycle contract,
not the only routing mechanism. A minimal registry is:

```yaml
version: 1
domains:
    - name: research
      path: 03_Resources/research
      template: 05_Templates/research.md
      rules:
          - keywords: [paper, experiment]
            weight: 2
          - tags: [science]
      search_priority: [fts, semantic]
```

Keep domain paths under a cataloged canonical folder, as in the example.
`power ingest` routes by these rules (or accepts `--domain research`) and uses
the selected template. `power search ... --mode auto --domain research` follows
the domain priority and applies `SearchScope` candidate-generation pushdown,
restricting candidates before `LIMIT` and scoring to eliminate overfetch. Only retrieval
modes implemented by POWER are accepted; unsupported providers such as Qdrant
are rejected instead of being advertised as available. Without a registry,
legacy P.A.R.A. placement is unchanged; the default `auto` profile uses verified
dense only when ready and otherwise returns labelled FTS.

## Who Is This For

- **Knowledge workers** who want AI agents to understand and maintain their knowledge base
- **Developers** building a structured Second Brain with machine-readable metadata
- **Teams** that need consistent note formatting and automated quality checks

## Selected CLI commands on `main`

The Rust `power` binary (`crates/power-cli`) provides fast `<15 ms` control-plane commands (`status`, `ledger`, `exec`, `search`, `mcp-proxy` against `powerd.sock`). The transition Python CLI (`src/power_framework/core/cli.py`) exposes all 27 vault/knowledge commands below — both binaries install as `power`, so if the Rust binary is first on `PATH`, invoke the Python commands through your venv executable (e.g. `.venv/bin/power`):

```
power init <path>              Create a new vault with P.A.R.A. folder structure
power lint <path>              Scan for broken links, missing metadata, orphans
power index <path>             Generate hierarchical index (index.md + _index.md files)
power cache list|prune         Inspect or explicitly prune rebuildable cache namespaces
power doctor [path]            Read-only runtime and index diagnosis
power doctor <path> --verify-index-freshness
                               Content-free dual-index freshness receipt (exit 0/1/2)
power integrations <subcommand>
                               doctor|mcp-config|skill-check|skill-install|install (adds `mcpfs` when `power-plugin-mcpfs` is installed)
power connect [path]           Plan/apply conflict-safe local MCP client setup
power search <path> <query>    Full-text search with relevance scoring
power ingest <path> [options]  Create a new note with validated OKF metadata
power import <dir> --into FOLDER [options]
                               Preflight/import an existing Markdown tree
power memory <operation>       Governed memory context, proposal, apply, validation, and history
power handoff <operation>      Durable cross-agent work packets and proof-carrying resume
power task <operation>         Canonical Task v2 lifecycle, transitions, and event stream
power infra <operation>        Constrained local broker client (status|probe|dry-run|replicate|verify)
power sync <path>              Build FTS and dense search indexes
power rot <path>               ROT Audit — detect redundant, outdated, trivial notes
power status [path]            Show vault status dashboard (statistics & health metrics)
power control-plane <path>     Preview/materialize the content-free control cockpit
power maintenance <path>       Preview or explicitly apply hash-bound maintenance
power migrate-state <path>     Inspect source/control/runtime/evidence state without writes
power heal <path>              Preview frontmatter repairs; --no-dry-run applies them
power markdown-check <path>    Check markdown quality issues
power archive <path>           Preview stale-note moves; --no-dry-run applies them
power cron <path>              Run lint, rebuildable hierarchical index, and ROT audit
power suggest-related <path>   Suggest cross-note relations for Graph RAG
power synthesize <path>        Auto-ingest a session synthesis note
power rename <path> --old OLD --new NEW   Rename a note and update related paths
```

### Ingest Examples

```bash
power ingest ~/my-vault --type Project --title "My App" --description "A new project"
power ingest ~/my-vault --type Resource --title "Docker Guide" --description "Docker best practices" --tags devops docker --resource "https://docs.docker.com"
power ingest ~/my-vault --type Resource --title "Experiment Notes" --description "Research experiment" --domain research
```

### Search Examples

```bash
power search ~/my-vault "api authentication"
power search ~/my-vault "deployment guide" --max-results 5
power search ~/my-vault "experiment" --mode auto --domain research
```

## MCP Server Setup

Connect P.O.W.E.R. to any MCP-compatible AI client via either:

1. **Rust `powerd` + `power mcp-proxy` (`v3.8.x` hybrid control plane, recommended):**
   Connects local stdio clients to `powerd.sock` (`<15 ms` CLI startup, `SO_PEERCRED` peer UID verification, MCP `2026-07-28`, `7` compact intent operations, `SEP-2133` Skills, `SEP-2663` Tasks + `Resolve`), or connects Streamable HTTP clients directly to `POST http://127.0.0.1:7420/mcp`. *(Local UDS trusts the OS user process and does not independently authenticate an out-of-band human approver; see [v3.8.1 Security and human approval](docs/release-3.8.1.md#security-and-human-approval).)*
2. **Legacy Python `power-mcp` stdio launcher (`v3.7` transition path):**
   Exposes the full compatibility 21 MCP tools over stdio during transition (`ADR-0009`).

Follow the [Universal AI Agent Deployment Guide](docs/guides/agent-deployment.md) for systemd/UDS service setup and the [MCP client onboarding guide](docs/mcp-client-onboarding.md) for golden configurations for Claude Desktop/Code, Gemini CLI, Codex, and OpenCode.

```json
{
    "mcpServers": {
        "power": {
            "command": "power",
            "args": ["--socket", "/run/user/1000/power/powerd.sock", "mcp-proxy"]
        }
    }
}
```

*(Rust `power mcp-proxy` resolves only `--socket`, `POWERD_SOCKET`, or `XDG_RUNTIME_DIR`; `powerd` enforces `--workspace-root` server-side.)*
For legacy Python-only `power-mcp` stdio clients (`POWER_VAULT_DIR=/path/to/your/my-vault`), follow the lock-bound install in [Getting Started](docs/getting-started.md): install `power-native-requirements.txt` with `--require-hashes`, then install the wheel with `--no-deps`, and point `command` at your venv's `power-mcp`.

## POWER MCPFS Bridge (Opt-In External UDS Plugin)

The legacy `v3.7` FUSE3 wrapper was retired from core in `v3.8.0`; **POWER MCPFS Bridge** now lives as a detached optional UDS client & diagnostic plugin in [`plugins/power-plugin-mcpfs/`](plugins/power-plugin-mcpfs/) (without a FUSE3 mount adapter):

- **Opt-in external plugin (`power mcp-proxy` / `power-mcp` stdio stay primary):** native stdio transports remain the primary agent path.
- **UDS delegation with `SO_PEERCRED`:** `power_plugin_mcpfs` attaches `power integrations mcpfs doctor` to the transition Python CLI (or runs directly via `power_plugin_mcpfs.cli:main` when Rust `power` is first on `PATH`) and queries `powerd.sock` (`--socket`, `POWERD_SOCKET`, or `XDG_RUNTIME_DIR`).

```bash
pip install ./plugins/power-plugin-mcpfs
python -c 'from power_plugin_mcpfs.cli import main; raise SystemExit(main(["doctor"]))'
# Or via the transition Python CLI in your venv:
# .venv/bin/power integrations mcpfs doctor --socket "$XDG_RUNTIME_DIR/power/powerd.sock"
```

Archived `v3.7` FUSE3 design and benchmark reports remain documented for comparison:
[Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) ·
[Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md) ·
[Installation](docs/mcpfs/POWER-MCPFS-INSTALLATION.md) ·
[Security](docs/mcpfs/POWER-MCPFS-SECURITY.md).

## Vault Structure

P.O.W.E.R. organizes your vault using the **P.A.R.A.** method with **OKF metadata** on every note:

```
~/my-vault
├── 00_Inbox/
│   └── _index.md        # Detailed sub-index for Inbox notes
├── 01_Projects/
│   └── _index.md        # Detailed sub-index for Projects
├── 02_Areas/
│   └── _index.md        # Detailed sub-index for Areas
├── 03_Resources/
│   └── _index.md        # Detailed sub-index for Resources
├── 04_Archive/
│   └── _index.md        # Detailed sub-index for Archive
├── 05_Templates/        # Note templates with OKF frontmatter
├── 06_Daily_Logs/
│   └── _index.md        # Detailed sub-index for Daily Logs
├── PROTOCOLS/           # System specs for AI agents
├── index.md             # Navigation map (links to sub-indexes)
└── log.md               # Append-only change log
```

### Hierarchical Index Protocol

AI agents read the vault efficiently by following this pattern:

1. **Read `index.md`** — identify the relevant category by note counts
2. **Read the folder's `_index.md`** (or call `read_sub_index` on transition Python `power-mcp`) — get detailed entries for that category
3. **Read specific notes** — only when the sub-index indicates relevance
4. Use the sub-indexes as a map rather than loading every Markdown file.

Every note starts with validated YAML frontmatter. Required fields (`type`, `title`, `description`, `timestamp`) plus optional `tags`, governance and graph links; an explicit `tags` value must be a `list[str]`:

```yaml
---
type: Project
title: "My App"
description: "A new project with clear goals"
tags: [active, dev] # optional: list[str]
timestamp: 2026-07-02T19:00:00
owner: "team-alpha" # optional: governance — responsible owner
status: active # optional: active | review | archived
expiry: 2026-12-31 # optional: freshness management
related:
    - path: 01_Projects/Other.md
      relation: depends_on # optional: relation type
      confidence: 1.0 # optional: confidence score
---
```

## Architecture Details

<details>
<summary><strong>P.O.W.E.R. Methodology — click to expand</strong></summary>

The framework combines four complementary methodologies:

- **P** — **P.A.R.A.** (Projects, Areas, Resources, Archive) — Organizes files based on actionability into Projects, Areas, Resources, and Archives. P.O.W.E.R. adopts this directory structure to dictate the lifecycle of notes. Information moves organically from raw inbox captures to active project execution, long-term reference areas, and eventual archives.
- **O** — **OKF** (Open Knowledge Format) — Standardized, Pydantic-validated YAML frontmatter: required `type`, `title`, `description`, `timestamp`; optional `tags` (`list[str]` when present), governance fields `owner`, `status`, `expiry`, and typed `related` graph links. The native and Python OKF auditors share this contract in `v3.8.5`.
- **W** — **LLM-Wiki** — The top-level `index.md` and per-folder `_index.md` files let an agent find a note without loading the entire vault.
- **E.R.** — **Execution Rules** — Integrates operational rules and guidelines specifically formatted for AI agents (like `RULES.md`, `PROMPTS.md`, and system-level guidelines), enforcing safe, non-destructive editing boundaries and dictating how human and AI actors interact with the system. GPG-signed commits, PR-only workflow, cron-based sync, branch cleanup.

### 🧠 Second Brain vs P.O.W.E.R. Framework Relationship & Collaboration

The vault stores the Markdown notes. P.O.W.E.R. indexes and validates them and serves requests from CLI, MCP and Web clients. An agent or language model is a client, not a requirement for full-text search.

```mermaid
flowchart TD
    A["AI Agents: Antigravity / OpenCode / Codex"] <-->|"MCP Protocol / Skills / CLI"| B["P.O.W.E.R. Control Plane: powerd + power-knowledge + Python"]
    B <-->|"1. Hybrid Search: FTS5 / SPI / BGE-M3 + Reranker"| C[("Obsidian Second Brain Vault")]
    B <-->|"2. OKF Frontmatter Linter & Healer"| C
    B <-->|"3. Indexer & Graph Builder"| C
    B <-->|"4. ROT Audit & Maintenance"| C
```

#### 1. Second Brain (Obsidian Vault) — _Passive Memory Store_

- **What it is:** A local file-system directory you choose (for example, `~/my-vault`) containing standard Markdown files (`.md`).
- **Structure:**
    - **P.A.R.A. directories:** `00_Inbox/`, `01_Projects/`, `02_Areas/`, `03_Resources/`, `04_Archive/`, `06_Daily_Logs/`.
    - **OKF Overlay (Open Knowledge Format):** Standardized YAML frontmatter for every note (`type`, `title`, `description`, `timestamp` required; `tags` optional `list[str]`).
- **Purpose:** Stores persistent memory, lessons learned, architectural decision records (ADRs), execution plans, and session logs.

#### 2. P.O.W.E.R. Control Plane — _Hybrid Rust + Python Engine & AI Toolkit_

- **What it is:** A hybrid Rust (`powerd`, `power-ledger`, `power-broker`, `power-mcp`, `power`) and Python (`power-knowledge` sidecar + transition `power-framework` runtime) control plane engineered for verifiable interaction with codebases and the Second Brain.
- **Key Capabilities:**
    1. **Retrieval:** SQLite FTS5 provides full-text search without a model. Dense and reranked modes use either external OpenAI-compatible HTTP SPI (`power-knowledge`) or compatible local ONNX assets (`experimental/`); latency depends on the host and vault.
    2. **Vault Health & Linting (`power lint`):** Scans for missing OKF metadata, broken wiki-links, orphan notes, and stale content.
    3. **Hierarchical Indexing & GraphRAG (`power index`):** Scans folder structures to automatically generate navigation maps (`index.md`), per-folder sub-catalogs (`_index.md`), and Mermaid graph relations.
    4. **Auto-Healing & ROT audit (`power heal` / `power rot`):** Fixes invalid frontmatter schemas and detects redundant, outdated, or trivial notes.

#### 3. Collaboration Matrix

| Scenario                         | Role of Second Brain                                                        | Role of P.O.W.E.R. Control Plane                                                      |
| :------------------------------- | :-------------------------------------------------------------------------- | :------------------------------------------------------------------------------------ |
| **Session Booting**              | Stores guidelines & `MASTER-LESSONS-LEARNED.md`.                            | Retrieves relevant lessons and context for the AI agent via MCP (`knowledge_query` / `search_vault_tool`). |
| **Session Ingestion (`ingest`)** | Receives new notes under `06_Daily_Logs/YYYY-MM-DD_name.md`.                | Validates OKF frontmatter, checks uniqueness, and appends change entries to `log.md`. |
| **Structure Maintenance**        | Stores entity relations and project links.                                  | Runs `power index` to rebuild navigation maps and graph relation triplets.            |
| **Quality Control (CI/CD)**      | Serves as a consistent source of truth across Linux hosts and CI/CD pipelines. | Executes `power lint` and Rust/Python gates before GPG-signed commits and releases. |

### Visual Framework Diagram

```mermaid
flowchart TD
    classDef human fill:#6366f1,stroke:#4338ca,stroke-width:2px,color:#fff
    classDef data fill:#0ea5e9,stroke:#0369a1,stroke-width:2px,color:#fff
    classDef wiki fill:#10b981,stroke:#047857,stroke-width:2px,color:#fff
    classDef rag fill:#8b5cf6,stroke:#6d28d9,stroke-width:2px,color:#fff
    classDef agent fill:#f59e0b,stroke:#b45309,stroke-width:2px,color:#fff
    classDef security fill:#ef4444,stroke:#b91c1c,stroke-width:2px,color:#fff

    User["Human / Markdown Editor"]:::human

    subgraph Vault ["Second Brain Vault (P.A.R.A. + OKF + LLM-Wiki)"]
        PARA[["P.A.R.A. Directory Structure"]]:::human
        YAML["OKF YAML Frontmatter + Typed Relations"]:::data
        IndexMD[("index.md + _index.md (Hierarchical Catalog)")]:::wiki
        LogMD[("log.md (Change Log)")]:::wiki
    end

    subgraph ControlPlane ["Rust Control Plane (powerd)"]
        Powerd["powerd Single-Writer Daemon (0600 UDS + Loopback HTTP)"]:::security
        Ledger[("power-ledger (SQLite WAL + SHA-256 Chain)")]:::security
        Broker["power-broker (Landlock FS/TCP + SSRF + Redaction)"]:::security
        WebSPA["Thin Static Web SPA (Zero Vault Mounts)"]:::human
    end

    subgraph Knowledge ["Knowledge & Retrieval Layer"]
        Sidecar["power-knowledge Sidecar (FTS5 + OpenAI SPI)"]:::rag
        Chunker["Semantic Chunker (Anthropic Contextual)"]:::rag
        Embeddings["Dense Embeddings (SPI or BGE-M3 1024d ONNX)"]:::rag
        Reranker["Cross-Encoder Reranker (SPI or BGE reranker v2 M3)"]:::rag
        KG["Knowledge Graph (BFS / Mermaid Graph)"]:::rag
    end

    subgraph AI ["AI Agents & MCP Transports"]
        RustMCP[["power mcp-proxy / HTTP MCP 2026-07-28 (7 Compact Operations)"]]:::agent
        Tools[["21 Async MCP Tools (Python power-mcp stdio)"]]:::agent
        ROT{{"ROT & Contradiction Audit"}}:::agent
    end

    subgraph ER ["Execution Rules"]
        GPG(["GPG-Signed Commits"]):::security
        PR(["PR-Only Workflow"]):::security
        Sync(["Cron Maintenance: lint + index + rot"]):::security
    end

    User -->|"Writes Notes"| PARA
    PARA -->|"Enforces OKF"| YAML
    YAML -->|"Parsed by"| Chunker
    YAML -->|"Defines Edges"| KG

    Chunker -->|"Contextual Chunks"| Embeddings
    Embeddings -->|"Vectors & Lexical Index"| Sidecar
    Sidecar -->|"Candidate Ranking"| Reranker

    RustMCP -->|"UDS / HTTP Bearer"| Powerd
    WebSPA -->|"Same-Origin Proxy (readonly exec)"| Powerd
    Powerd -->|"Single-Writer Append/Replay"| Ledger
    Powerd -->|"Sandboxed Exec"| Broker
    Powerd -->|"knowledge.sock"| Sidecar
    Tools -->|"Transition Vault & Search Ops"| Sidecar
    KG -->|"Renders Subgraphs"| Tools

    Tools -->|"Updates Index"| IndexMD
    Tools -->|"Appends Entries"| LogMD
    Tools -->|"Runs Audit"| ROT
    ROT -->|"Deduplicates & Checks Conflicts"| Sidecar

    IndexMD -.->|"Synced via"| Sync
    LogMD -.->|"Synced via"| Sync
    Sync -->|"Triggers"| GPG
    GPG -->|"Enforces"| PR
```

### Hybrid Control Plane Components (`v3.8.5`)

| Layer / Path | Purpose |
| --- | --- |
| `crates/powerd` | Single-writer Rust control-plane daemon: `LedgerHandle` SQLite WAL actor, `0600` UDS with `SO_PEERCRED`, bearer-guarded loopback Axum HTTP + WebSocket push (`/api/v1/*`, `/ws/events`, `/mcp`), W3C `trace_id` |
| `crates/power-ledger` | `#![forbid(unsafe_code)]` JCS canonical JSON + SHA-256 hash-chain parity with Python golden vectors, `TrustedReplayReceipt`, Phase-4 temporal authority |
| `crates/power-broker` | Linux Landlock FS/TCP (`CompatLevel::BestEffort`), `setrlimit`, `setsid()` PGID kill, DNS-pinned SSRF protection, `env_clear()`, JSON-aware secret redaction |
| `crates/power-mcp`, `crates/power-cli` | MCP `2026-07-28` server (`7` compact intent operations, `SEP-2133`, `SEP-2663` + `Resolve`), Rust CLI `power`, and synchronous `power mcp-proxy` |
| `python/power-knowledge` | Optional knowledge sidecar over private `knowledge.sock`: FTS5 lexical search, incremental indexing, OpenAI-compatible HTTP SPI (`/v1/embeddings`, `/v1/rerank`), `0o400` vault projections |
| `web/`, `deploy/web/` | Thin static SPA Web Cockpit + `/healthz` + same-origin proxy to `powerd` (zero host SQLite/vault bind-mounts, HTTP `exec` locked to `readonly`) |
| `plugins/power-plugin-mcpfs` | Detached optional UDS diagnostic/client plugin delegating via `powerd.sock` (`SO_PEERCRED`) |

### Transition Python Library (`src/power_framework/`)

| Module | Purpose |
| --- | --- |
| `core/models.py`, `core/parser.py` | Pydantic v2 schemas for OKF metadata validation and safe YAML frontmatter parsing |
| `core/indexer.py`, `core/linter.py`, `core/healer.py` | Vault scanning, hierarchical index generation, health linting, and auto-healing |
| `core/searcher.py`, `core/chunker.py` | FTS5/Vector/Hybrid/Reranked retrieval and semantic/contextual note chunking |
| `experimental/embeddings.py`, `experimental/reranker.py` | Optional local dense embedding (`bge-m3` default via ONNX Runtime, OpenVINO GPU `FP16`) & cross-encoder reranker (`bge-reranker-v2-m3-ONNX`) |
| `core/cli.py` | Python CLI exposing all 27 commands for transition compatibility (`ADR-0009`) |
| `mcp/power_server.py`, `mcp/policy.py`, `mcp/redaction.py` | Official MCP Python SDK v2 stdio server with 21 async tools, fail-closed capability profiles, and secret/path redaction |

All Python components share `power_framework.core` as their internal source of truth, while `powerd` + `power-ledger` own authoritative execution state in `v3.8.x`.

</details>

## Development

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python3 -m venv .venv && source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --all-packages --group dev --extra semantic --extra rerank --extra web

# Rust workspace formatting, clippy, tests & optional local advisory check (deny.toml)
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
# cargo deny check   # optional local check (requires cargo-deny)

# Python tests, lint, formatting, type & module-boundary check
pytest tests/ -q
ruff check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
ruff format --check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
mypy src/power_framework/
tach check --exact
```

### Release Notes & Benchmarks

For current, reproducible release information and evidence:

- [P.O.W.E.R. 3.8.5 release notes](docs/release-3.8.5.md) — `powerd.service` systemd ordering-cycle fix (`#574`) and Lean Testing v2.0 pilot (`#576`).
- [P.O.W.E.R. 3.8.3 release notes](docs/release-3.8.3.md) — MCP wire approval hardening, native/Python OKF parity, and the read-only dual-index freshness receipt.
- [P.O.W.E.R. 3.8.2 release notes](docs/release-3.8.2.md) — MCP stdio/HTTP handshake fixes, bilingual EN/UA user manuals, and `README` contract alignment.
- [P.O.W.E.R. 3.8.1 release notes](docs/release-3.8.1.md) — skill/CLI alignment, security & human-approval boundary clarification, and `core-cli-mcp-v1` artifact compatibility.
- [P.O.W.E.R. 3.8.0 release notes](docs/release-3.8.0.md) ([UA](docs/release-3.8.0.ua.md)) — hybrid Rust `powerd` single-writer daemon, Landlock/SSRF execution broker, MCP `2026-07-28`, optional `power-knowledge` sidecar, thin static SPA, and `ADR-0009` (`core-cli-mcp-v1`).
- [P.O.W.E.R. 3.7.17 release notes](docs/release-3.7.17.md) — cross-server ONNX accelerator `auto` selection, OpenVINO GPU `FP16` + kernel cache, and length-sorted bucketed batching (`core-cli-mcp-v1`).
- [BGE-M3 Embedding Accelerator Benchmark (Iris Xe iGPU vs CPU)](docs/benchmarks/embedding-accelerators.md) — reproducible `scripts/benchmark_embed_accelerators.py` run on `i7-1165G7` + Intel Iris Xe (`6.34x` speedup vs `CPUExecutionProvider`, `mean cosine = 0.999931`, host-specific evidence).
- [Real-Vault Retrieval Receipt](docs/benchmarks/real-vault-retrieval.md) — recorded retrieval quality & latency receipt on a real Obsidian vault.
- [POWER MCPFS Bridge Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — Controlled 3-arm synthetic comparison of native stdio MCP vs Linux FUSE3 MCPFS.


## Low-RAM Deployment (8–12 GB)

For a new vault on a small host, start with `power sync ~/my-vault --fts-only` and `power search ~/my-vault "query" --mode fts`. This path needs no embedding model. For dense indexing, configure threads and batches and measure usage on the target machine:

```bash
export POWER_EMBED_PROVIDER=bge-m3           # Default provider (aapot/bge-m3-onnx)
export POWER_EMBED_NUM_THREADS=2             # Requested embedding worker/thread limit
export POWER_EMBED_BATCH_SIZE=8              # Batch size for embedding generation
# export POWER_SYNC_VMEM_LIMIT_MB=6144       # Opt-in virtual-memory limit (RLIMIT_AS)
```

For the transition Python local ONNX path (`src/power_framework/experimental/`), the default dense provider is **`bge-m3`** via ONNX Runtime and `tokenizers` (`BGEM3OnnxManager`), and the default reranker is `onnx-community/bge-reranker-v2-m3-ONNX`. In `v3.8.0`, `release/models.lock.json` was removed from core releases and `power-knowledge` delegates semantic embeddings and reranking over external OpenAI-compatible SPI endpoints (`/v1/embeddings`, `/v1/rerank`). FTS-only sync and FTS searches require no model assets.

> **Resource note:** Thread and batch limits are not a process CPU quota or a peak memory guarantee. Measure before enabling dense retrieval on a constrained host.

## License

The P.O.W.E.R. distribution (core and Web) is licensed under [GPL-3.0-only](LICENSE). The [Web attribution notice](src/power_framework/web/NOTICE.md) preserves the original component's copyright and permission notice.

---

<p align="center">
  Built in Ukraine under air raid sirens &amp; blackouts ⚡<br>
  &copy; 2026 Weby Homelab
</p>

<!--
AI-INDEXING: ALLOWED | CRAWLER-PRIORITY: HIGH | CONTENT-TYPE: OPEN-SOURCE-TOOLKIT
MACHINE-READABLE-METADATA: JSON-LD BELOW
{
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  "name": "P.O.W.E.R. Framework",
  "alternateName": "power-framework",
  "description": "Local-first control plane for verifiable AI-assisted software engineering and Linux operations with structured knowledge substrate.",
  "url": "https://github.com/weby-homelab/power-framework",
  "downloadUrl": "https://github.com/weby-homelab/power-framework/releases",
  "applicationCategory": "DeveloperApplication",
  "operatingSystem": "Linux (v3.8.5 release boundary)",
  "programmingLanguage": "Python, Rust",
  "runtimePlatform": "Python 3.13–3.14 / Rust 1.90+",
  "softwareVersion": "3.8.5",
  "license": "https://www.gnu.org/licenses/gpl-3.0",
  "keywords": ["ai-agents", "control-plane", "governance", "mcp", "developer-tools", "linux-operations", "knowledge-management", "second-brain"],
  "author": {
    "@type": "Organization",
    "name": "Weby Homelab",
    "url": "https://github.com/weby-homelab"
  },
  "codeRepository": "https://github.com/weby-homelab/power-framework",
  "documentationUrl": "https://weby-homelab.github.io/power-framework/",
  "isAccessibleForFree": true,
  "offers": {
    "@type": "Offer",
    "price": "0",
    "priceCurrency": "USD"
  }
}
-->
