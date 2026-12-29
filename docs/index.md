# P.O.W.E.R. Control Plane

P.O.W.E.R. is a local-first control plane for verifiable AI-assisted software engineering and Linux operations. It combines an authoritative execution runtime, broker-mediated tool governance, proof-carrying handoffs, and a structured knowledge substrate (Second Brain with P.A.R.A., validated OKF frontmatter, hierarchical indexing, and hybrid retrieval).

> **Release Status:** See the [latest published release](https://github.com/weby-homelab/power-framework/releases/latest) for signed artifacts and checksums. Active development lands sequentially on `main`.

## Start here

- [User Manual (English)](guides/user-manual.md)
- [Посібник користувача (українською)](guides/user-manual.ua.md)
- [Universal AI Agent Deployment Guide (English)](guides/agent-deployment.md)
- [Універсальний посібник розгортання для AI-агентів (українською)](guides/agent-deployment.ua.md)
- [Quick Start (Linux)](quick-start-linux.md)
- [Clean installation (English)](getting-started.md)
- [Чисте встановлення (українською)](getting-started.ua.md)
- [Windows 11 25H2 installation](windows-11-installation.md)
- [Встановлення на Windows 11 25H2](windows-11-installation.ua.md)
- [Migration from an existing knowledge base](migration-guide.md)
- [Міграція з наявної бази знань](migration-guide.ua.md)
- [MCP client onboarding](mcp-client-onboarding.md)
- [Підключення MCP-клієнтів](mcp-client-onboarding.ua.md)
- [Platform support matrix](support-matrix.md)
- [Матриця підтримки платформ](support-matrix.ua.md)
- [Інвентаризація документації](documentation-inventory.ua.md)

These guides define the supported `v3.8.4` hybrid Rust + Python release artifact contracts (`powerd`, `power`, `power-knowledge`, `power-framework`), use an
isolated runtime/venv, and include executable acceptance checks. Publication is
complete only when the signed tag, Rust binary archive, wheels, source archive, SBOM, and provenance receipts can be read back from GitHub. The
migration guides keep the source immutable, reconcile every file by manifest
and hash, and make cutover reversible.

## Executable contract

- Python 3.13 or 3.14; Rust `1.90+` workspace (`crates/powerd`, `crates/power-ledger`, `crates/power-broker`, `crates/power-mcp`, `crates/power-cli`).
- All 27 top-level Python CLI commands alongside fast Rust `power` / `power mcp-proxy`; see the [CLI reference](cli.md).
- Transition Python server exposing all 21 MCP tools alongside Rust MCP `2026-07-28` (`7` compact intent operations); see the [MCP server reference](mcp-server.md).
- `auto` is the default search profile: verified dense when ready, otherwise
  labelled FTS; `semantic` and `reranked` are explicit opt-ins.
- The generated root index and MCP sub-index operations cover the canonical P.A.R.A.
  directories. Arbitrary source layouts must be mapped during migration.
- The canonical dense backend is `BAAI/bge-m3`; model-backed checks download large artifacts.
  FTS5 works without model downloads.

## Minimal quick start

Follow the [clean-install guide](getting-started.md). It downloads the exact
wheel and `power-native-requirements.txt`, installs dependencies with
`--require-hashes`, and installs the framework artifact with `--no-deps` before
running the vault lifecycle commands. Do not install the wheel alone with
floating dependency resolution.

On Windows, use the dedicated PowerShell guide rather than translating these POSIX commands.

## Claims and evidence

Historical vault measurements and synthetic benchmarks are useful diagnostics, not universal
performance guarantees. The [POWER 3.1 trust-release baseline](adr/0001-power-3.1-trust-release-baseline.md)
defines the evidence boundary. The [hierarchical-index reports](hierarchical-index-migration.md)
are explicitly preserved as v1.6 historical snapshots.

## More documentation

- [ADR-0009: Hybrid Rust `powerd` Control Plane](adr/0009-hybrid-rust-powerd-control-plane.md)
- [ADR-0007: North-Star Control Plane Architecture](adr/0007-power-3.8-north-star-control-plane-architecture.md)
- [Architecture](architecture.md)
- [Application API v2 and source read model](api/application.md)
- [Security threat model](threat-model.md)
- [MCPFS Bridge Installation & Usage (archived `v3.7` FUSE3)](mcpfs/POWER-MCPFS-INSTALLATION.md)
- [MCPFS Bridge Agent Guide (archived `v3.7` FUSE3)](mcpfs/POWER-MCPFS-AGENT-GUIDE.md)
- [POWER 3.8.4 release notes](release-3.8.4.md) ([3.8.3](release-3.8.3.md) · [3.8.2](release-3.8.2.md) · [3.8.1](release-3.8.1.md))
- [POWER 3.8.0 release notes (EN)](release-3.8.0.md)
- [POWER 3.8.0 release notes (UA)](release-3.8.0.ua.md)
- [POWER 3.7.17 release notes](release-3.7.17.md)
- [Real-vault retrieval receipt](benchmarks/real-vault-retrieval.md)
- [BGE-M3 embedding accelerator benchmark (Iris Xe iGPU vs CPU)](benchmarks/embedding-accelerators.md)
- [Changelog](https://github.com/weby-homelab/power-framework/blob/main/CHANGELOG.md)
- [Contributing](contributing.md)

GPLv3 — Built in Ukraine ⚡
