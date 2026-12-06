<p align="center">
  <b>ENG</b> | <a href="README.ua.md">UKR</a>
</p>

# P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane

**Search a local Markdown vault, open the source behind a result, and share the same notes with a human or an AI client.**

On Linux, use the `power` CLI or connect a client to `power-mcp` over stdio. For a browser interface, the full deployment adds the matching Docker Web image; both use the same core and vault.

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

**Start here:** [Install on Linux](docs/quick-start-linux.md) · [Connect an MCP client](#mcp-server-setup) · [Run the Web UI with Docker](#supported-deployment-profiles).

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
    G[Goal] --> E[Evidence]
    E --> P[Plan]
    P --> A[Authority Check]
    A --> Act[Broker Action]
    Act --> V[Verification Gate]
    V --> R[Receipt]
    R --> S[(Canonical State)]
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
- **Approved session notes** — `synthesize_session` takes caller-supplied content and requires explicit approval before writing. Connecting an agent does not automatically save conversations.
- **MCP-native runtime** — expose 21 MCP tools to MCP-compatible AI clients through the official MCP Python SDK v2.
- **Truthful agent discovery** — call `get_server_info` first to verify the running package version, vault boundary, coverage, and explicit provider binding state; the default discovery call performs no model load or network access.
- **Windows-safe rename** — `power rename` uses `os.replace()` for the physical move, so renaming onto an existing destination works on Windows instead of raising `FileExistsError`.
- **Bounded concurrency & 50% CPU throttling** — hard worker bounds (`max_workers <= max(1, os.cpu_count() // 2)`) and native-library thread settings (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `POWER_EMBED_NUM_THREADS`) ensure P.O.W.E.R. never starves host resources. These are not a system-wide CPU or memory quota.
- **Opt-in POWER MCPFS Bridge (Linux FUSE3)** — expose allowlisted POWER tools, bounded read-only `power://` resources, and verified agent skills (`power`, `power-mcpfs`) as a standard read-only filesystem via pinned `openai/mcpfs` (`48b359f59fb5`) and `power integrations mcpfs ...`. Disabled by default; native `power-mcp` stdio stays the primary fast path.
- **Current `v3.7.17` release** — published under the `core-cli-mcp-v1` Linux release profile (wheel, source archive, hash-pinned native lock, SBOM, Linux upgrade matrix, and provenance receipts; no Web container image is published in `3.7.17`, while Web source remains in the repository). Platform support remains bounded by the [support matrix](docs/support-matrix.md).

## For AI Agents

P.O.W.E.R. is designed to be operated by human workflows and AI agents alike.
Agents (Antigravity, OpenCode, Claude Code, Gemini, Codex, Devin, DeepSeek) should read
the role-specific guides before touching a vault:

- **[Clean installation](docs/getting-started.md)** — isolated runtime, new vault,
  executable acceptance gate, FTS, and MCP preflight
- **[Windows 11 25H2](docs/windows-11-installation.md)** — informational setup
  notes, not a supported release profile
- **[CLI reference](docs/cli.md)** — all 27 commands, flags, and actual exit behavior
- **[MCP server](docs/mcp-server.md)** — all 21 governed tools, rate limits,
  configured-vault boundary, and untrusted retrieval contract
- **[MCPFS Bridge Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md)** —
  optional Linux FUSE3 progressive-disclosure workflow, `$MOUNT/search`,
  [`MCPFS Installation`](docs/mcpfs/POWER-MCPFS-INSTALLATION.md), and
  [`MCPFS Security`](docs/mcpfs/POWER-MCPFS-SECURITY.md)
- **[Migration guide](docs/migration-guide.md)** — 6-phase, manifest/hash-driven
  migration from any Markdown source methodology into a canonical POWER vault
- **[Documentation inventory](docs/documentation-inventory.ua.md)** — audited
  entry points, linked documents, corrected drift, and evidence boundaries
- **[Platform support matrix](docs/support-matrix.md)** — Linux profiles (`v3.7.17` verified on Ubuntu CI) and conditional model support. For an installed release, use its tagged matrix and evidence, not test results from a different version.

## Quick Start (Linux)

[Follow the Linux quick start](docs/quick-start-linux.md) to install POWER (`v3.7.17` release artifacts) and check a new vault.

## Supported deployment profiles

**Profile A — headless / agent server** is complete with one native
`power-framework[mcp]` runtime, `power`, required `power-mcp` over local stdio, the
host-side POWER Skill, and one canonical vault. Docker and Web UI are not
required.

**Profile B — full human + agent server** starts from Profile A and adds
one separately built matching `power-web` container (`v3.7.15`–`v3.7.17`
releases under `core-cli-mcp-v1` do not publish a prebuilt Web container image,
while the Web UI source remains in the repository). The Web UI calls the same
`ApplicationService`, mounts the same canonical vault read-write for governed
proposal/apply, stores only rebuildable data in its named cache volume, and is
published on host loopback `127.0.0.1:8080`. The container is non-root and has no
MCP process or MCP TCP port. See [`deploy/web/README.md`](deploy/web/README.md)
for UID/GID provisioning and the authenticated remote-access boundary.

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

Windows 11 25H2 remains outside the `v3.7.17` supported-platform boundary. The
dedicated [Windows 11 25H2 guide](docs/windows-11-installation.md) describes a
separate installation and host-validation path; it is not a Stable release
platform certification.

No Windows CI, upgrade-matrix, compatibility, performance, or GPU claim is
made for `v3.7.17`. Windows and macOS have no scheduled release target.

## What's inside this development checkout

| Feature                          | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **CLI**                          | 27 commands, including `power doctor` for read-only runtime/index diagnosis, `power connect` for conflict-safe local MCP setup, `power integrations` (including `mcpfs` subcommands for the optional FUSE3 bridge, generic suite installers, and Skill/config plans), `power cache` for namespace hygiene, `power import` for preflighted Markdown migration, `power memory` for explicit proposal/approval, `power handoff` for compatibility workflows, `power task` for canonical Task v2 lifecycle management, and `power infra` for the constrained local broker                                                                                                                                                                                                                                  |
| **MCP Server**                   | 21 tools, including governed memory context, proposal, apply, validation, history, `handoff_work`, `infra_action`, and search-index synchronization operations                                                                                                                                                                                                                                                                                                                                                    |
| **MCPFS Bridge (Opt-In)**        | Optional Linux FUSE3 mount over pinned `openai/mcpfs@48b359f59fb5` with shared fail-closed policy profiles (`disabled`/`readonly`/`operator`), `--project` isolation, credential redaction, bounded read-only `power://` resources, and `power-mcpfs` agent skill                                                                                                                                                                                                                  |
| **OKF Validation**               | Pydantic v2 schemas enforce strict metadata on every note with governance (`owner`, `status`, `expiry`)                                                                                                                                                                                                                                                                                                                                                                             |
| **Knowledge Graph (Graph RAG)**  | `related` field in OKF frontmatter supporting `TypedRelation` (path, relation, confidence) with BFS traversal and Mermaid diagram export (`to_mermaid`)                                                                                                                                                                                                                                                                                                                             |
| **Freshness Monitoring**         | Linter flags stale/expired notes by checking `expiry` dates, ensuring your vault stays current                                                                                                                                                                                                                                                                                                                                                                                      |
| **Approved session synthesis** | The caller supplies the note content. The MCP tool refuses to write without explicit approval. |
| **ROT Audit**                    | Detects redundant, outdated, and trivial notes using dense embedding semantic deduplication and LLM fact contradiction checks                                                                                                                                                                                                                                                                                                                                                       |
| **Auto-Archive**                 | Automatically archives stale notes to `04_Archive/` — `power archive <path>` with dry-run preview                                                                                                                                                                                                                                                                                                                                                                                   |
| **Healer**                       | Auto-fixes missing/invalid frontmatter fields with per-note failure isolation and foreign-field quarantine — `power heal <path>`                                                                                                                                                                                                                                                                                                                                                                           |
| **Markdown Checks**              | Detects trailing whitespace, inconsistent list markers, header jumps, missing code language — `power markdown-check <path>`                                                                                                                                                                                                                                                                                                                                                         |
| **Relation Suggestions**         | Keyword & tag overlap analysis for Graph RAG enrichment — `power suggest-related <path>`                                                                                                                                                                                                                                                                                                                                                                                            |
| **Cron Maintenance**             | Runs lint + index + rot audit in one command — `power cron <path>`                                                                                                                                                                                                                                                                                                                                                                                                                  |
| **Retrieval modes**              | `auto` (verified dense when ready, otherwise labelled FTS), FTS5 (BM25), local TF vector, Hybrid (RRF), explicit Semantic and **Reranked** modes. Explicit dense modes fail closed with a `power sync` remediation message when assets are missing or incompatible; auto exposes the actual mode and fallback reason. Quality and resource figures require versioned evidence before any host-independent claim. |
| **Cross-Encoder Reranker**       | The default BGE reranker is an Apache-2.0 ONNX snapshot with SHA-256 checks. Local `jinaai/jina-reranker-v2-base-multilingual` is CC-BY-NC-4.0 and requires `POWER_RERANKER=jina` plus `POWER_ALLOW_NONCOMMERCIAL_MODELS=1` for permitted non-commercial use.                                                                                                                                                                                                                       |
| **Hierarchical Index**           | `index.md` (navigation map) + recursive per-folder catalogs for token-efficient AI reading. Each generated page uses explicit links, carries a POWER ownership marker, and stays within a 32 KiB UTF-8 budget via `_index-N.md` pagination.                                                                                                                                                                                                                 |
| **Graph RAG v2**                 | Phase 3 relation suggester: explicit OKF `related` links contribute a strong curated signal, fused with keyword/tag overlap into a **weighted, bidirectional similarity graph** with weighted BFS and degree/weight centrality (`power suggest-related --v2`). Confident predictions only, no fabricated links.                                                                                                                                                                     |
| **ColBERT Opt-In Reranker**      | Phase 3 `POWER_RERANKER=colbert` enables late-interaction ColBERT reranking (requires ≥16 GB RAM, otherwise skipped); it is **off by default**. The canonical fallback is the license-clean BGE ONNX reranker; Jina is available only through its explicit non-commercial opt-in.                                                                                                                                                                                                   |
| **Synthesize Auto-Ingest**       | `power synthesize <path>` mirrors MCP `synthesize_session`: the caller supplies classification and content; POWER validates metadata, writes through the vault mutation boundary, regenerates the hierarchical index, appends `log.md`, and runs lint.                                                                                                                                                                                                                           |
| **Search-quality metric status** | The former `UDCG@5` value is a legacy normalized discounted lexical proxy, not EACL-2026 UDCG, and is diagnostic only. No release-quality claim is made until true UDCG has paper-backed reference vectors.                                                                                                                                                                                                                                                                         |
| **CI/CD**                        | Hermetic tests, CodeQL SAST, and automated GitHub Releases; release evidence is validated by the versioned `benchmarks/power31` harness and pinned model manifest.                                                                                                                                                                                                                                                                                                                  |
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
the domain priority and applies the domain projection in the current runtime;
candidate-generation pushdown is reserved for the separate Phase 5C gate. Only retrieval
modes implemented by POWER are accepted; unsupported providers such as Qdrant
are rejected instead of being advertised as available. Without a registry,
legacy P.A.R.A. placement is unchanged; the default `auto` profile uses verified
dense only when ready and otherwise returns labelled FTS.

## Who Is This For

- **Knowledge workers** who want AI agents to understand and maintain their knowledge base
- **Developers** building a structured Second Brain with machine-readable metadata
- **Teams** that need consistent note formatting and automated quality checks

## Selected CLI commands on `main`

```
power init <path>              Create a new vault with P.A.R.A. folder structure
power lint <path>              Scan for broken links, missing metadata, orphans
power index <path>             Generate hierarchical index (index.md + _index.md files)
power cache list|prune <path>  Inspect or explicitly prune rebuildable cache namespaces
power doctor [path]            Read-only runtime and index diagnosis
power integrations <subcommand>
                                Suite/Skill/native install plans and opt-in MCPFS FUSE3 bridge (`mcpfs`)
power connect [path]           Plan/apply conflict-safe local MCP client setup
power search <path> <query>    Full-text search with relevance scoring
power ingest <path> [options]  Create a new note with validated OKF metadata
power import <dir> --into FOLDER [options]
                                Preflight/import an existing Markdown tree
power memory <operation>       Governed memory context, proposal, apply, validation, and history
power handoff <operation>      Durable cross-agent work packets and proof-carrying resume
power task <operation>         Canonical Task v2 lifecycle, transitions, and event stream
power sync <path>              Build FTS and dense search indexes
power rot <path>               ROT Audit — detect redundant, outdated, trivial notes
power status [path]            Show vault status dashboard (statistics & health metrics)
power control-plane <path>     Preview/materialize the content-free control cockpit
power maintenance <path>      Preview or explicitly apply hash-bound maintenance
power migrate-state <path>    Inspect source/control/runtime/evidence state without writes
power heal <path>              Preview frontmatter repairs; --no-dry-run applies them
power markdown-check <path>    Check markdown quality issues
power archive <path>           Preview stale-note moves; --no-dry-run applies them
power cron <path>              Run read-only maintenance plus rebuildable index projection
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

Connect P.O.W.E.R. to any MCP-compatible AI client through the local stdio
`power-mcp` launcher. The Web UI is a separate Web-only container and is not an
MCP transport.
The [MCP client onboarding guide](docs/mcp-client-onboarding.md) contains the
canonical configurations for Claude Desktop/Code, Gemini CLI, Codex, and
OpenCode, plus the read-only golden task and approval workflow.

Use the lock-bound installation in [Getting Started](docs/getting-started.md)
before configuring a client. It installs `power-native-requirements.txt` with
`--require-hashes`, then installs the exact wheel with `--no-deps`; do not
install the wheel alone with floating dependency resolution.

**Claude Desktop** (`~/.config/Claude/claude_desktop_config.json`):

```json
{
    "mcpServers": {
        "power": {
            "command": "power-mcp",
            "args": [],
            "env": {
                "POWER_VAULT_DIR": "/path/to/your/my-vault"
            }
        }
    }
}
```

**OpenCode:** use its [MCP configuration guide](https://opencode.ai/docs/mcp-servers/)
for your client version. Configure a local stdio server, point it at the
installed `power-mcp` executable, and set `POWER_VAULT_DIR` to your vault.

## POWER MCPFS Bridge (Opt-In, Linux FUSE3)

For shell-capable agents (Antigravity, Claude Code, Codex, OpenCode, Gemini CLI,
and local terminal LLMs) that benefit from **progressive discovery** instead of
preloading the full MCP tool catalog, `v3.7.16` adds the optional **POWER MCPFS
Bridge** backed by pinned `openai/mcpfs@48b359f59fb58b7d679594d42dadaa205fd2e62c`
(Apache-2.0) over unprivileged Linux FUSE3:

- **Opt-in & disabled by default:** native `power-mcp` stdio stays the primary
  fast transport (`POWER_MCPFS_ENABLED=0` by default).
- **Fail-closed policy boundary:** `mcpfs` exposes explicit capability profiles
  (`disabled`, `readonly` default, `operator`) plus orthogonal
  `--project <rel_dir>` isolation; destructive or approval-gated mutations
  (`apply_memory_change`, `archive_notes`, `heal_frontmatter_tool`) are blocked
  across all MCPFS mounts, secrets (`.env`, keys) and symlink escapes are
  denied, and `POWER_MCP_POLICY_PROFILE` optionally enforces the exact same
  policy on native `power-mcp`.

```bash
power integrations mcpfs doctor
power integrations mcpfs install --source-dir /path/to/openai-mcpfs --apply --approved
power integrations mcpfs mount ~/my-vault --profile readonly --enable

MOUNT="$XDG_RUNTIME_DIR/power/mcpfs/default"
"$MOUNT/search" --tools "search"
"$MOUNT/tools/search_vault_tool" --help
"$MOUNT/tools/search_vault_tool" --query "architecture" --max_results=5
cat "$MOUNT/resources/power/system/info.json"
cat "$MOUNT/skills/power-mcpfs/SKILL.md"
power integrations mcpfs unmount
```

**Measured trade-off (3-arm synthetic Linux benchmark):** progressive discovery
cut initial schema payload by **88.29%** vs unrestricted `power-mcp` (`5,304` →
`621` estimated tokens, or `1,625` tokens including static `SKILL.md` vs
`2,216` on policy-matched `readonly` `power-mcp`), while single FUSE3+CLI calls
paid ~`5.5`–`18.0 ms` p50 overhead per call (`17.709 ms` search, `19.402 ms`
`/bin/cat` read vs `1.404`–`12.179 ms` on persistent stdio MCP). Measured on one
synthetic 12-note Linux vault, not a universal guarantee. See
[MCPFS Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md),
[Installation](docs/mcpfs/POWER-MCPFS-INSTALLATION.md),
[Security](docs/mcpfs/POWER-MCPFS-SECURITY.md), and
[Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md).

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
2. **Call `read_sub_index` MCP tool** — get detailed entries for that category
3. **Read specific notes** — only when the sub-index indicates relevance
4. Use the sub-indexes as a map rather than loading every Markdown file.

Every note starts with validated YAML frontmatter. Core fields + optional governance and graph links:

```yaml
---
type: Project
title: "My App"
description: "A new project with clear goals"
tags: [active, dev]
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
- **W** — **LLM-Wiki** — The top-level `index.md` and per-folder `_index.md` files let an agent find a note without loading the entire vault.
- **E.R.** — **Execution Rules** — Integrates operational rules and guidelines specifically formatted for AI agents (like `RULES.md`, `PROMPTS.md`, and system-level guidelines), enforcing safe, non-destructive editing boundaries and dictating how human and AI actors interact with the system. GPG-signed commits, PR-only workflow, cron-based sync, branch cleanup.

### 🧠 Second Brain vs P.O.W.E.R. Framework Relationship & Collaboration

The vault stores the Markdown notes. P.O.W.E.R. indexes and validates them and serves requests from CLI, MCP and Web clients. An agent or language model is a client, not a requirement for full-text search.

```mermaid
graph TD
    A[🤖 AI Agents: Antigravity / OpenCode / Codex] <-->|MCP Protocol / Skills / CLI| B[⚡ P.O.W.E.R. Framework Engine]
    B <-->|1. Hybrid Search BM25 + BGE-M3 + Reranker| C[(🧠 Obsidian Second Brain Vault)]
    B <-->|2. OKF Frontmatter Linter & Healer| C
    B <-->|3. Indexer & Graph Builder| C
    B <-->|4. ROT Audit & Maintenance| C
```

#### 1. Second Brain (Obsidian Vault) — _Passive Memory Store_

- **What it is:** A local file-system directory you choose (for example, `~/my-vault`) containing standard Markdown files (`.md`).
- **Structure:**
    - **P.A.R.A. directories:** `00_Inbox/`, `01_Projects/`, `02_Areas/`, `03_Resources/`, `04_Archive/`, `06_Daily_Logs/`.
    - **OKF Overlay (Open Knowledge Format):** Standardized YAML frontmatter for every note (type, title, description, tags, timestamp).
- **Purpose:** Stores persistent memory, lessons learned, architectural decision records (ADRs), execution plans, and session logs.

#### 2. P.O.W.E.R. Framework — _Active Engine & AI Toolkit_

- **What it is:** The Python engine and MCP server (`power-framework`) engineered specifically for AI agents (Antigravity, OpenCode, Codex) to interact safely and intelligently with the Second Brain.
- **Key Capabilities:**
    1. **Retrieval:** SQLite FTS5 provides full-text search without a model. Dense and reranked modes require compatible model assets and a working provider; latency depends on the host and vault.
    2. **Vault Health & Linting (`power lint`):** Scans for missing OKF metadata, broken wiki-links, orphan notes, and stale content.
    3. **Hierarchical Indexing & GraphRAG (`power index`):** Scans folder structures to automatically generate navigation maps (`index.md`), per-folder sub-catalogs (`_index.md`), and Mermaid graph relations.
    4. **Auto-Healing & ROT audit (`power heal` / `power rot`):** Fixes invalid frontmatter schemas and detects redundant, outdated, or trivial notes.

#### 3. Collaboration Matrix

| Scenario                         | Role of Second Brain                                                        | Role of P.O.W.E.R. Framework                                                          |
| :------------------------------- | :-------------------------------------------------------------------------- | :------------------------------------------------------------------------------------ |
| **Session Booting**              | Stores guidelines & `MASTER-LESSONS-LEARNED.md`.                            | Retrieves relevant lessons and context for the AI agent via `search_vault_tool` MCP.  |
| **Session Ingestion (`ingest`)** | Receives new notes under `06_Daily_Logs/YYYY-MM-DD_name.md`.                | Validates OKF frontmatter, checks uniqueness, and appends change entries to `log.md`. |
| **Structure Maintenance**        | Stores entity relations and project links.                                  | Runs `power index` to rebuild navigation maps and graph relation triplets.            |
| **Quality Control (CI/CD)**      | Serves as the single source of truth across fleet hosts (PRXMX, WS, HTZNR). | Executes `power lint` ensuring zero errors before GPG-signed commits and releases.    |

### Visual Framework Diagram

```mermaid
flowchart TD
    %% Modern 2026 Styling
    classDef human fill:#6366f1,stroke:#4338ca,stroke-width:2px,color:#fff,rx:8
    classDef data fill:#0ea5e9,stroke:#0369a1,stroke-width:2px,color:#fff,rx:8
    classDef wiki fill:#10b981,stroke:#047857,stroke-width:2px,color:#fff,rx:8
    classDef rag fill:#8b5cf6,stroke:#6d28d9,stroke-width:2px,color:#fff,rx:8
    classDef agent fill:#f59e0b,stroke:#b45309,stroke-width:2px,color:#fff,rx:8
    classDef security fill:#ef4444,stroke:#b91c1c,stroke-width:2px,color:#fff,rx:8

    subgraph Human ["👤 Human (Markdown UI)"]
        PARA[["📁 P.A.R.A. Directory Structure"]]:::human
    end

    subgraph OKF ["📄 OKF Overlay (Metadata & GraphRAG Schema)"]
        YAML[/"📝 YAML Frontmatter with Typed Relations"\]:::data
    end

    subgraph RAG ["🔍 RAG & GraphRAG Pipeline"]
        Chunker["✂️ Semantic Chunker (Anthropic Contextual)"]:::rag
        Embeddings["🧠 Dense Embeddings<br/>(BGE-M3 1024d, direct ONNX)"]:::rag
        SQLite[("🗄️ SQLite (FTS5 + chunk_embeddings)")]:::rag
        Expander["🔄 Query Expander (Synonyms / LLM)"]:::rag
        Reranker["🎯 Cross-Encoder Reranker (BGE reranker v2 M3)"]:::rag
        KG["🕸️ Knowledge Graph (BFS / Mermaid Graph)"]:::rag
    end

    subgraph Wiki ["📖 LLM-Wiki (Hierarchical Catalog)"]
        IndexMD[("🗂️ index.md (Navigation Map)")]:::wiki
        SubIndex[("📂 _index.md (Per-Folder Details)")]:::wiki
        LogMD[("📜 log.md (Change Log)")]:::wiki
    end

    subgraph AI ["🤖 AI Agent (official MCP SDK v2)"]
        Tools[["🔌 21 Async MCP Tools (stdio)"]]:::agent
        Search[["🔍 Hybrid / Reranked Search"]]:::agent
        ROT{{"🛠️ ROT & Contradiction Audit (Semantic/LLM)"}}:::agent
    end

    subgraph ER ["🔐 Execution Rules"]
        GPG(("🔑 GPG-Signed Commits")):::security
        PR(("🛡️ PR-Only Workflow")):::security
        Sync(("⏱️ Cron Auto-Sync")):::security
    end

    %% Data Flow
    Human -- "Writes Notes" --> PARA
    PARA -- "Enforces OKF" --> YAML
    YAML -- "Parsed by" --> Chunker

    %% RAG Pipeline
    Chunker -- "Contextual Chunks" --> Embeddings
    Embeddings -- "Stores Vectors" --> SQLite

    %% Search Pipeline
    Tools -- "Issues Query" --> Expander
    Expander -- "Multi-Queries" --> SQLite
    SQLite -- "FTS5 + Vector Candidates" --> Reranker
    Reranker -- "Top Ranked Results" --> Search

    %% GraphRAG Pipeline
    YAML -- "Defines Edges" --> KG
    KG -- "Renders Subgraphs" --> Tools

    %% Wiki Operations
    Tools -- "Auto-Ingests & Indexes" --> IndexMD
    Tools -- "Updates" --> SubIndex
    Tools -- "Appends Logs" --> LogMD

    %% ROT Audit
    Tools -- "Runs Audit" --> ROT
    ROT -- "Deduplicates" --> Embeddings
    ROT -- "Checks Conflicts" --> SQLite

    %% Sync & Security
    IndexMD -. "Synced via" .-> Sync
    SubIndex -. "Synced via" .-> Sync
    LogMD -. "Synced via" .-> Sync
    Sync -- "Triggers" --> GPG
    GPG -- "Enforces" --> PR
```

### Core Library (`src/power_framework/`)

| Module                                    | Purpose                                                                                                                                                                                                                            |
| ----------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `core/models.py`                          | Pydantic v2 schemas for OKF metadata validation                                                                                                                                                                                    |
| `core/parser.py`                          | Safe YAML frontmatter parsing (PyYAML-based)                                                                                                                                                                                       |
| `core/indexer.py`                         | Vault scanning and hierarchical index generation                                                                                                                                                                                   |
| `core/linter.py`                          | Health checks: broken links, missing metadata, orphans, stale/expired notes                                                                                                                                                        |
| `core/searcher.py`                        | Full-text search with relevance scoring (FTS5/Vector/Hybrid/Reranked); WAL mode + `busy_timeout` for parallel access                                                                                                               |
| `experimental/embeddings.py`              | Optional dense embedding manager: **BGE-M3 (default, 1024d, direct ONNX Runtime — `BGEM3OnnxManager`)** / Qwen3-0.6B / MiniLM-L12-v2 (light) via `POWER_EMBED_PROVIDER`, loaded only on dense paths; `auto` selects CUDA/ROCm/OpenVINO/DirectML/CPU, inspects Intel `/dev/dri` (`0x8086`) for OpenVINO GPU (`FP16` + kernel cache) vs OpenVINO CPU, and applies length-sorted bucketed batching |
| `experimental/reranker.py`                 | Optional Cross-Encoder reranker: **`onnx-community/bge-reranker-v2-m3-ONNX`** (default) / Jina v2 (explicit non-commercial opt-in) / `Qwen3-Reranker-0.6B-ONNX` (provider=qwen3) with length-sorted bucketed batching and shared ONNX auto-selection |
| `core/metrics/discounted_lexical_gain.py` | Legacy normalized discounted lexical proxy; `udcg.py` is a deprecated compatibility alias, not EACL-2026 UDCG                                                                                                                      |
| `experimental/query_expansion.py`         | Optional synonym map (EN/UK) & OpenRouter Multi-Query expansion                                                                                                                                                                    |
| `core/chunker.py`                         | Semantic & contextual note splitter (Anthropic Contextual Retrieval)                                                                                                                                                               |
| `core/healer.py`                          | Auto-fix missing/invalid frontmatter fields                                                                                                                                                                                        |
| `experimental/relations.py`               | Optional knowledge graph construction, BFS traversal, and Mermaid export                                                                                                                                            |
| `experimental/rot_scoring.py`             | Optional A2 scoring: semantic content dedup, freshness, contradiction checks                                                                                                                                          |
| `core/markdown_checks.py`                 | Markdown quality checks: trailing whitespace, list markers, header jumps                                                                                                                                                           |
| `core/constants.py`                       | Centralized exclusion lists and system constants                                                                                                                                                                                   |
| `core/utils.py`                           | Path traversal protection, atomic writes, backups, rate limiter                                                                                                                                                                    |
| `core/cli.py`                             | Command-line interface with 27 commands, including read-only doctor diagnostics, generic suite integration plans (plus optional `integrations mcpfs` bridge), conflict-safe MCP connection plans, cache hygiene, preflighted import, transactional memory, compatibility handoff workflows, canonical Task v2 lifecycle management, and the constrained `power infra` broker client |
| `mcp/policy.py`, `mcp/redaction.py`       | Shared fail-closed capability profiles (`disabled`, `readonly`, `operator`), `--project` scope isolation, and credential/path redaction across MCP transports |
| `mcp/power_server.py`                     | Official MCP SDK v2 server with 21 async tools over local stdio (optional policy hook when `POWER_MCP_POLICY_PROFILE` is set) |
| `mcpfs/`                                  | Opt-in POWER MCPFS Bridge over pinned `openai/mcpfs` (Linux FUSE3): `server.py`, `resources.py`, unprivileged `lifecycle.py`, and `cli.py` |

All components share `power_framework.core` as the single source of truth.

</details>

## Development

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python -m venv .venv && source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --group dev

# Run tests
pytest tests/ -v

# Lint & format
ruff check src/ tests/
ruff format src/ tests/

# Type check
mypy src/power_framework/
```

### Test Reports & Benchmarks

For current, reproducible release information and evidence:

- [P.O.W.E.R. 3.7.17 release notes](docs/release-3.7.17.md) — cross-server ONNX accelerator `auto` selection, OpenVINO GPU `FP16` + kernel cache, and length-sorted bucketed batching (`core-cli-mcp-v1`).
- [BGE-M3 Embedding Accelerator Benchmark (Iris Xe iGPU vs CPU)](docs/benchmarks/embedding-accelerators.md) — reproducible `scripts/benchmark_embed_accelerators.py` run on `i7-1165G7` + Intel Iris Xe (`6.34x` speedup vs `CPUExecutionProvider`, `mean cosine = 0.999931`, host-specific evidence).
- [P.O.W.E.R. 3.7.16 release notes](docs/release-3.7.16.md) — Linux core, CLI, MCP, and opt-in POWER MCPFS Bridge (`core-cli-mcp-v1`).
- [POWER MCPFS Bridge Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — Controlled 3-arm synthetic comparison of native stdio MCP vs Linux FUSE3 MCPFS.
- [Historical P.O.W.E.R. 3.6.3 release notes](docs/release-3.6.3.md) — Canonical Task v2, typed decisions, fail-closed persistence, reranked search, and evidence boundaries.
- [P.O.W.E.R. 3.6.1 release notes](docs/release-3.6.1.md) — Strict 50% CPU throttling mandate, Linux-first architecture, evidence, and upgrade guidance.
- [P.O.W.E.R. 3.6.0 release notes](docs/release-3.6.0.md) — Linux-first architecture, evidence, and upgrade guidance.
- [P.O.W.E.R. 3.2.1 TEST-2](docs/tests/P.O.W.E.R.3.2.1-TEST-2.md) — canonical checksum-verified post-merge WS full-sync evidence; extended validation is explicitly tracked in issue #187.
- [P.O.W.E.R. v3.0.0 — Extended UA↔EN Search-Quality Report](docs/tests/P.O.W.E.R.3.0.0-TEST.md) — historical report; its UDCG naming and real-vault quality claims are not current release evidence.


## Low-RAM Deployment (8–12 GB)

For a new vault on a small host, start with `power sync ~/my-vault --fts-only` and `power search ~/my-vault "query" --mode fts`. This path needs no embedding model. For dense indexing, configure threads and batches and measure usage on the target machine:

```bash
export POWER_EMBED_PROVIDER=bge-m3           # Default provider (aapot/bge-m3-onnx)
export POWER_EMBED_NUM_THREADS=2             # Requested embedding worker/thread limit
export POWER_EMBED_BATCH_SIZE=8              # Batch size for embedding generation
# export POWER_SYNC_VMEM_LIMIT_MB=6144       # Opt-in virtual-memory limit (RLIMIT_AS)
```

The default dense provider is **`bge-m3`** via ONNX Runtime and `tokenizers` (`BGEM3OnnxManager`); the default reranker is `onnx-community/bge-reranker-v2-m3-ONNX`. Explicit dense and reranked searches require validated model assets. FTS-only sync and FTS searches do not.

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
  "operatingSystem": "Linux (v3.7.17 release boundary)",
  "programmingLanguage": "Python",
  "runtimePlatform": "Python 3.13–3.14",
  "softwareVersion": "3.7.17",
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

<!--
AI-INDEXING: ALLOWED | CRAWLER-PRIORITY: HIGH | CONTENT-TYPE: OPEN-SOURCE-TOOL

@context: https://schema.org
@type: SoftwareApplication
name: P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane
alternateName: power-framework
description: Local-first control plane for verifiable AI-assisted software engineering and Linux operations with structured knowledge substrate.
applicationCategory: DeveloperApplication
applicationSubCategory: ControlPlane
operatingSystem: Linux (v3.7.17 release boundary)
softwareVersion: 3.7.17
keywords: ai-agents, control-plane, governance, mcp, mcpfs, developer-tools, linux-operations, knowledge-management, second-brain
author: Weby Homelab (https://github.com/weby-homelab)
codeRepository: https://github.com/weby-homelab/power-framework
downloadUrl: https://github.com/weby-homelab/power-framework/releases
license: GPL-3.0
isAccessibleForFree: true
-->
