<p align="center">
  <b>ENG</b> | <a href="README.ua.md">UKR</a>
</p>

# P.O.W.E.R. 3.7.16 — AI-Native Toolkit for Second Brain

Validate, index, search, and manage your knowledge base from the command line — or let AI agents do it through MCP. Built for knowledge workers who want machine-readable notes, automated quality checks, and token-efficient AI access to their Second Brain.

[![CI](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/weby-homelab/power-framework?logo=github)](https://github.com/weby-homelab/power-framework/releases)
[![Python 3.13–3.14](https://img.shields.io/badge/Python-3.13--3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![CodeQL](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml)
[![Docs](https://img.shields.io/badge/docs-mkdocs--material-8A2BE2?logo=materialformkdocs)](https://weby-homelab.github.io/power-framework/)
[![OKF BundleDex](https://bundledex.net/static-badge.svg)](https://bundledex.net)
[![MCP Marketplace](https://img.shields.io/badge/MCP%20Marketplace-Indexed-blueviolet)](https://getlulu.dev/mcps)
[![Discovery](https://img.shields.io/badge/discovery-experimental%2Fcustom--discovery-8B5CF6?logo=openai&logoColor=white)](.agents/AGENTS.md)

## About P.O.W.E.R. - Hybrid Knowledge Management Framework

P.O.W.E.R. is a hybrid system built to bridge the gap between human workflows, automated scripts, and LLM-based autonomous agents. The name is an acronym representing its core components: **P**.A.R.A., **O**KF, **W**iki, and **E**xecution **R**ules. It integrates these distinct architectural frameworks to construct a coherent, self-validating, and token-efficient Second Brain.

## Why P.O.W.E.R.?

Unlike generic knowledge management tools, P.O.W.E.R. is designed from the ground up for **AI-first knowledge management**:

- **AI-native metadata** — Pydantic v2 schemas enforce strict OKF frontmatter, so every note is machine-readable; includes governance fields (`owner`, `status`, `expiry`) and Graph RAG links (`related`)
- **Token-efficient indexing** — hierarchical `index.md` + per-folder
  `_index.md` supports selective agent navigation; the linked historical v1.6.0
  report measured scenario-specific savings, not a universal release guarantee
- **Knowledge Graph** — `related` field connects notes across the vault; visualized in sub-indexes for Graph RAG workflows
- **Freshness Monitoring** — linter detects stale/expired notes based on `expiry` metadata field
- **Agent Auto-Ingest** — `synthesize_session` MCP tool lets agents autonomously create permanent knowledge artifacts with governance + graph links + full catalog maintenance
- **MCP-native** — expose 20 tools to MCP-compatible AI clients through the official MCP Python SDK v2
- **Truthful agent discovery** — call `get_server_info` first to verify the
  running package version, vault boundary, coverage, and explicit provider
  binding state; the default discovery call performs no model load or network access
- **Windows-safe rename** — `power rename` uses `os.replace()` for the physical
  move, so renaming onto an existing destination works on Windows instead of
  raising `FileExistsError`
- **Strict 50% CPU Throttling Mandate** — hard concurrency bounds (`max_workers <= max(1, os.cpu_count() // 2)`) and automatic environment throttling (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `POWER_EMBED_NUM_THREADS`) ensure P.O.W.E.R. never starves host resources
- **Opt-in POWER MCPFS Bridge (Linux FUSE3)** — expose allowlisted POWER tools, bounded read-only `power://` resources, and verified agent skills (`power`, `power-mcpfs`) as a standard read-only filesystem via pinned `openai/mcpfs` (`48b359f59fb5`) and `power integrations mcpfs ...`. Disabled by default; native `power-mcp` stdio stays the primary fast path
- **P.O.W.E.R. 3.7.16 patch release** — published under the `core-cli-mcp-v1` Linux release profile (wheel, source archive, hash-pinned native lock, SBOM, Linux upgrade matrix, and provenance receipts; no Web container image is published in `3.7.16`, while Web source remains in the repository). Carries the opt-in POWER MCPFS Bridge alongside canonical Task v2, typed decision workflows, fail-closed task persistence, Application envelope v2, and consensus-aware reranked search. Platform support remains bounded by the
  [support matrix](docs/support-matrix.md).

## For AI Agents

P.O.W.E.R. is designed to be operated by human workflows and AI agents alike.
Agents (Antigravity, OpenCode, Claude Code, Gemini, Codex, Devin, DeepSeek) should read
the role-specific guides before touching a vault:

- **[Clean installation](docs/getting-started.md)** — isolated runtime, new vault,
  executable acceptance gate, FTS, and MCP preflight
- **[Windows 11 25H2](docs/windows-11-installation.md)** — complete PowerShell
  installation, Visual C++ prerequisite, exact interpreter paths, and checks
- **[CLI reference](docs/cli.md)** — all 26 commands, flags, and actual exit behavior
- **[MCP server](docs/mcp-server.md)** — all 20 governed tools, rate limits,
  configured-vault boundary, and untrusted retrieval contract
- **[MCPFS Bridge Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md)** —
  optional Linux FUSE3 progressive-disclosure workflow, `$MOUNT/search`,
  [`MCPFS Installation`](docs/mcpfs/POWER-MCPFS-INSTALLATION.md), and
  [`MCPFS Security`](docs/mcpfs/POWER-MCPFS-SECURITY.md)
- **[Migration guide](docs/migration-guide.md)** — 6-phase, manifest/hash-driven
  migration from any Markdown source methodology into a canonical POWER vault
- **[Documentation inventory](docs/documentation-inventory.ua.md)** — audited
  entry points, linked documents, corrected drift, and evidence boundaries
- **[Platform support matrix](docs/support-matrix.md)** — Linux is the
  `v3.7.16` release platform; CI currently validates it on Ubuntu, while macOS
  and Windows are deferred indefinitely

## Quick Start (Linux)

The commands below are the shortest supported path for Linux. They
assume Python 3.13 or 3.14 and a terminal shell; `~/my-vault` is the vault directory
you want POWER to manage.

> **`v3.7.16` release contract:** use the signed tag, wheel, source archive,
> SBOM, and release receipt only after they appear on the
> [GitHub release page](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.16).
> The URL below is the tag-bound install target, not evidence that publication
> has already completed. The release
> receipt covers the declared Linux release boundary; check the
> [support matrix](docs/support-matrix.md) before making platform or model
> claims about another host.

```bash
POWER_RELEASE_DIR="$HOME/.cache/power-release-3.7.16"
mkdir -p "$POWER_RELEASE_DIR"
gh release download v3.7.16 --repo weby-homelab/power-framework \
  --pattern 'power_framework-3.7.16-py3-none-any.whl' \
  --pattern 'power-native-requirements.txt' \
  --dir "$POWER_RELEASE_DIR"
python3 -m venv "$POWER_RELEASE_DIR/venv"
POWER_PYTHON="$POWER_RELEASE_DIR/venv/bin/python"
"$POWER_PYTHON" -m pip install --require-hashes \
  -r "$POWER_RELEASE_DIR/power-native-requirements.txt"
"$POWER_PYTHON" -m pip install --no-deps \
  "$POWER_RELEASE_DIR/power_framework-3.7.16-py3-none-any.whl"
export PATH="$POWER_RELEASE_DIR/venv/bin:$PATH"

power init ~/my-vault          # Create vault structure
power lint ~/my-vault          # Check for broken links & missing metadata
power index ~/my-vault         # Generate catalog index.md
power heal ~/my-vault          # Auto-fix missing/invalid frontmatter
power markdown-check ~/my-vault  # Check markdown quality issues
```

## Supported deployment profiles

**Profile A — headless / agent server** is complete with one native
`power-framework[mcp]` runtime, `power`, required `power-mcp` over local stdio, the
host-side POWER Skill, and one canonical vault. Docker and Web UI are not
required.

**Profile B — full human + agent server** starts from Profile A and adds
one separately built matching `power-web` container (`v3.7.15`–`v3.7.16`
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

Windows 11 25H2 remains outside the `v3.7.16` supported-platform boundary. The
dedicated [Windows 11 25H2 guide](docs/windows-11-installation.md) describes a
separate installation and host-validation path; it is not a Stable release
platform certification.

No Windows CI, upgrade-matrix, compatibility, performance, or GPU claim is
made for `v3.7.16`. Windows and macOS have no scheduled release target.

## What's Inside

| Feature                          | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **CLI**                          | 26 commands, including `power doctor` for read-only runtime/index diagnosis, `power connect` for conflict-safe local MCP setup, `power integrations` (including `mcpfs` subcommands for the optional FUSE3 bridge, generic suite installers, and Skill/config plans), `power cache` for namespace hygiene, `power import` for preflighted Markdown migration, `power memory` for explicit proposal/approval, `power handoff` for compatibility workflows, and `power task` for canonical Task v2 lifecycle management |
| **MCP Server**                   | 20 tools, including governed memory context, proposal, apply, validation, history, `handoff_work`, and search-index synchronization operations                                                                                                                                                                                                                                                                                                                                                    |
| **MCPFS Bridge (Opt-In)**        | Optional Linux FUSE3 mount over pinned `openai/mcpfs@48b359f59fb5` with shared fail-closed policy profiles (`disabled`/`readonly`/`operator`), `--project` isolation, credential redaction, bounded read-only `power://` resources, and `power-mcpfs` agent skill                                                                                                                                                                                                                  |
| **OKF Validation**               | Pydantic v2 schemas enforce strict metadata on every note with governance (`owner`, `status`, `expiry`)                                                                                                                                                                                                                                                                                                                                                                             |
| **Knowledge Graph (Graph RAG)**  | `related` field in OKF frontmatter supporting `TypedRelation` (path, relation, confidence) with BFS traversal and Mermaid diagram export (`to_mermaid`)                                                                                                                                                                                                                                                                                                                             |
| **Freshness Monitoring**         | Linter flags stale/expired notes by checking `expiry` dates, ensuring your vault stays current                                                                                                                                                                                                                                                                                                                                                                                      |
| **Agent Auto-Ingest**            | `synthesize_session` MCP tool — agents autonomously create permanent notes with governance + graph links + full index rebuild                                                                                                                                                                                                                                                                                                                                                       |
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

> **POWER 3.7.16 evidence contract:** publication requires machine validation
> gates, package/CI provenance, an SBOM, a Linux upgrade matrix executed on the
> Ubuntu CI runner, and source-bound technical receipts. Real-vault and human
> evaluation are optional benchmarks, not release secrets or publication
> blockers. Once published, these
> receipts apply to the
> declared release scope. Historical feature-table figures, model comparisons,
> resource limits, and benchmark recommendations do not become guarantees for
> an arbitrary host or vault.

## Migration Report

Read the historical v1.6.0 snapshot of the transition from flat to hierarchical
indexing. Its measured vault counts, token estimates, source paths, test counts,
and MCP inventory are historical evidence, not the current `v3.7.16` contract:

- **[English: Hierarchical Index Migration Report](docs/hierarchical-index-migration.md)** — performance metrics, architecture, insights
- **[Українська: Звіт міграції на ієрархічний індекс](docs/hierarchical-index-migration.ua.md)** — повний технічний звіт

### AI Agent Migration Guide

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
the domain priority and scopes candidates to the domain path. Only retrieval
modes implemented by POWER are accepted; unsupported providers such as Qdrant
are rejected instead of being advertised as available. Without a registry,
legacy P.A.R.A. placement is unchanged; the default `auto` profile uses verified
dense only when ready and otherwise returns labelled FTS.

## Who Is This For

- **Knowledge workers** who want AI agents to understand and maintain their knowledge base
- **Developers** building a structured Second Brain with machine-readable metadata
- **Teams** that need consistent note formatting and automated quality checks

## Commands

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
power heal <path>              Auto-heal missing/invalid frontmatter
power markdown-check <path>    Check markdown quality issues
power archive <path>           Auto-archive stale notes to 04_Archive/
power cron <path>              Run read-only maintenance plus rebuildable index projection
power suggest-related <path>   Suggest cross-note relations for Graph RAG
power synthesize <path>        Auto-ingest a session synthesis note
power rename <path> --old OLD --new NEW   Rename a note and update related paths
```

### Ingest Examples

```bash
power ingest ~/my-vault --type Project --title "My App" --description "A new project"
power ingest ~/my-vault --type Resource --title "Docker Guide" --description "Docker best practices" --tags devops,docker --resource "https://docs.docker.com"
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

**OpenCode** (`~/.config/opencode/opencode.jsonc`):

```jsonc
"mcp": {
  "power": {
    "type": "local",
    "command": ["power-mcp"],
    "environment": {
      "POWER_VAULT_DIR": "/path/to/your/my-vault"
    },
    "enabled": true
  }
}
```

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
4. **NEVER glob all `.md` files** — use sub-indexes as a map; the historical
   v1.6 migration report records scenario-specific measurements, not a current
   release guarantee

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
- **W** — **LLM-Wiki** (A. Karpathy's philosophy) — Transforms the knowledge base into a hierarchical, AI-readable catalog. By generating top-level `index.md` maps and folder-level `_index.md` sub-catalogs, it provides token-efficient navigation. Historical v1.6 measurements are preserved in the migration report and are not a current release-quality claim.
- **E.R.** — **Execution Rules** — Integrates operational rules and guidelines specifically formatted for AI agents (like `RULES.md`, `PROMPTS.md`, and system-level guidelines), enforcing safe, non-destructive editing boundaries and dictating how human and AI actors interact with the system. GPG-signed commits, PR-only workflow, cron-based sync, branch cleanup.

### 🧠 Second Brain vs P.O.W.E.R. Framework Relationship & Collaboration

**Second Brain (Obsidian Vault)** and **P.O.W.E.R. Framework** form an integrated Knowledge Management System where **Second Brain is the passive data store**, and **P.O.W.E.R. Framework is the active AI engine**.

```mermaid
graph TD
    A[🤖 AI Agents: Antigravity / OpenCode / Codex] <-->|MCP Protocol / Skills / CLI| B[⚡ P.O.W.E.R. Framework Engine]
    B <-->|1. Hybrid Search BM25 + BGE-M3 + Reranker| C[(🧠 Obsidian Second Brain Vault)]
    B <-->|2. OKF Frontmatter Linter & Healer| C
    B <-->|3. Indexer & Graph Builder| C
    B <-->|4. ROT Audit & Maintenance| C
```

#### 1. Second Brain (Obsidian Vault) — _Passive Memory Store_

- **What it is:** A file-system knowledge base (for example, `~/my-vault`) composed of standard Markdown files (`.md`).
- **Structure:**
    - **P.A.R.A. directories:** `00_Inbox/`, `01_Projects/`, `02_Areas/`, `03_Resources/`, `04_Archive/`, `06_Daily_Logs/`.
    - **OKF Overlay (Open Knowledge Format):** Standardized YAML frontmatter for every note (type, title, description, tags, timestamp).
- **Purpose:** Stores persistent memory, lessons learned, architectural decision records (ADRs), execution plans, and session logs.

#### 2. P.O.W.E.R. Framework — _Active Engine & AI Toolkit_

- **What it is:** The Python engine and MCP server (`power-framework`) engineered specifically for AI agents (Antigravity, OpenCode, Codex) to interact safely and intelligently with the Second Brain.
- **Key Capabilities:**
    1. **Hybrid Retrieval (RAG):** Combines SQLite FTS5 (BM25) full-text search, offline dense vector embeddings (**BGE-M3** 1024d), and **BGE Reranker v2 M3** cross-encoder reranking via Reciprocal Rank Fusion (RRF). Provides sub-second precision without overwhelming LLM context windows.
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
        Tools[["🔌 20 Async MCP Tools (stdio)"]]:::agent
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
| `experimental/embeddings.py`              | Optional dense embedding manager: **BGE-M3 (default, 1024d, direct ONNX Runtime — `BGEM3OnnxManager`)** / Qwen3-0.6B / MiniLM-L12-v2 (light) via `POWER_EMBED_PROVIDER`, loaded only on dense paths |
| `experimental/reranker.py`                 | Optional Cross-Encoder reranker: **`onnx-community/bge-reranker-v2-m3-ONNX`** (default) / Jina v2 (explicit non-commercial opt-in) / `Qwen3-Reranker-0.6B-ONNX` (provider=qwen3) |
| `core/metrics/discounted_lexical_gain.py` | Legacy normalized discounted lexical proxy; `udcg.py` is a deprecated compatibility alias, not EACL-2026 UDCG                                                                                                                      |
| `experimental/query_expansion.py`         | Optional synonym map (EN/UK) & OpenRouter Multi-Query expansion                                                                                                                                                                    |
| `core/chunker.py`                         | Semantic & contextual note splitter (Anthropic Contextual Retrieval)                                                                                                                                                               |
| `core/healer.py`                          | Auto-fix missing/invalid frontmatter fields                                                                                                                                                                                        |
| `experimental/relations.py`               | Optional knowledge graph construction, BFS traversal, and Mermaid export                                                                                                                                            |
| `experimental/rot_scoring.py`             | Optional A2 scoring: semantic content dedup, freshness, contradiction checks                                                                                                                                          |
| `core/markdown_checks.py`                 | Markdown quality checks: trailing whitespace, list markers, header jumps                                                                                                                                                           |
| `core/constants.py`                       | Centralized exclusion lists and system constants                                                                                                                                                                                   |
| `core/utils.py`                           | Path traversal protection, atomic writes, backups, rate limiter                                                                                                                                                                    |
| `core/cli.py`                             | Command-line interface with 26 commands, including read-only doctor diagnostics, generic suite integration plans (plus optional `integrations mcpfs` bridge), conflict-safe MCP connection plans, preflighted import, transactional memory, compatibility handoff workflows, and canonical Task v2 lifecycle management |
| `mcp/policy.py`, `mcp/redaction.py`       | Shared fail-closed capability profiles (`disabled`, `readonly`, `operator`), `--project` scope isolation, and credential/path redaction across MCP transports                                                                                                                                 |
| `mcp/power_server.py`                     | Official MCP SDK v2 server with 20 async tools over local stdio (optional policy hook when `POWER_MCP_POLICY_PROFILE` is set)                                                                                                                                                                  |
| `mcpfs/`                                  | Opt-in POWER MCPFS Bridge over pinned `openai/mcpfs` (Linux FUSE3): `server.py`, `resources.py`, unprivileged `lifecycle.py`, and `cli.py`                                                                                                                                                     |

All components share `power_framework.core` as the single source of truth.

</details>

## Development

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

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

- [P.O.W.E.R. 3.7.16 release notes](docs/release-3.7.16.md) — Linux core, CLI, MCP, and opt-in POWER MCPFS Bridge (`core-cli-mcp-v1`).
- [POWER MCPFS Bridge Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — Controlled 3-arm synthetic comparison of native stdio MCP vs Linux FUSE3 MCPFS.
- [Historical P.O.W.E.R. 3.6.3 release notes](docs/release-3.6.3.md) — Canonical Task v2, typed decisions, fail-closed persistence, reranked search, and evidence boundaries.
- [P.O.W.E.R. 3.6.1 release notes](docs/release-3.6.1.md) — Strict 50% CPU throttling mandate, Linux-first architecture, evidence, and upgrade guidance.
- [P.O.W.E.R. 3.6.0 release notes](docs/release-3.6.0.md) — Linux-first architecture, evidence, and upgrade guidance.
- [P.O.W.E.R. 3.2.1 TEST-2](docs/tests/P.O.W.E.R.3.2.1-TEST-2.md) — canonical
  checksum-verified post-merge WS full-sync evidence; extended validation is
  explicitly tracked in issue #187.
- [P.O.W.E.R. v3.0.0 — Extended UA↔EN Search-Quality Report](docs/tests/P.O.W.E.R.3.0.0-TEST.md) — historical report; its UDCG naming and real-vault quality claims are not current release evidence.

## Low-RAM Deployment (8–12 GB)

`power sync` builds dense vector embeddings for the knowledge vault. Threading and batching limits are fully configurable and automatically capped to ≤ 50% CPU capacity; test them on target hardware before relying on RAM or latency guarantees. Key configuration knobs:

```bash
export POWER_EMBED_PROVIDER=bge-m3           # Default provider (aapot/bge-m3-onnx)
export POWER_EMBED_NUM_THREADS=2             # Cap CPU execution threads (max 50% CPU)
export POWER_EMBED_BATCH_SIZE=8              # Batch size for embedding generation
# export POWER_SYNC_VMEM_LIMIT_MB=6144       # Opt-in virtual-memory limit (RLIMIT_AS)
```

The canonical default provider is **`bge-m3`** via direct ONNX Runtime + `tokenizers` (`BGEM3OnnxManager`), paired with the Apache-2.0 `onnx-community/bge-reranker-v2-m3-ONNX` reranker. Sync and dense search require validated model assets; if assets are missing or corrupted, retrieval fails closed. Run `power sync` to fetch or repair pinned model artifacts.

> **⚠️ Resource note:** Adjust `POWER_EMBED_NUM_THREADS` and `POWER_EMBED_BATCH_SIZE` for host hardware constraints. Current releases enforce strict fail-closed contract checks and hard 50% CPU throttling; peak memory usage and latency remain hardware-dependent.

## License

P.O.W.E.R. Framework is licensed under the [GNU General Public License v3.0 (GPLv3)](LICENSE).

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
  "description": "AI-native Python toolkit for Second Brain knowledge bases. Validate, index, search, and manage Obsidian vaults via CLI or MCP server using the P.A.R.A. + OKF methodology.",
  "url": "https://github.com/weby-homelab/power-framework",
  "downloadUrl": "https://github.com/weby-homelab/power-framework/releases",
  "applicationCategory": "DeveloperApplication",
  "operatingSystem": "Linux (v3.7.16 release boundary)",
  "programmingLanguage": "Python",
  "runtimePlatform": "Python 3.13–3.14",
  "softwareVersion": "3.7.16",
  "license": "https://www.gnu.org/licenses/gpl-3.0",
  "keywords": ["second-brain", "obsidian", "AI", "MCP", "knowledge-management", "PARA", "CLI", "LLM", "RAG", "knowledge-base"],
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
name: P.O.W.E.R. — Hybrid Knowledge Management Framework
alternateName: power-framework
description: P.O.W.E.R. - Hybrid Knowledge Management Framework (P.A.R.A. + OKF Overlay + LLM-Wiki + Execution Rules)
applicationCategory: DeveloperApplication
applicationSubCategory: KnowledgeManagement
operatingSystem: Linux (v3.7.16 release boundary)
softwareVersion: 3.7.16
keywords: knowledge-management, second-brain, obsidian, para, okf, llm-wiki, mcp, ai-agents, python, execution-rules
author: Weby Homelab (https://github.com/weby-homelab)
codeRepository: https://github.com/weby-homelab/power-framework
downloadUrl: https://github.com/weby-homelab/power-framework/releases
license: GPL-3.0
isAccessibleForFree: true
-->
