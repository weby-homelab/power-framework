# Changelog

All notable changes to the P.O.W.E.R. Framework will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.8.5] - 2026-12-30

### Fixed
- **Remove `systemd` ordering cycle and preserve shared runtime dir in `powerd.service` ([#574](https://github.com/weby-homelab/power-framework/pull/574)):**
  - Removed `After=default.target` from `packaging/systemd/powerd.service` to eliminate the user-session ordering cycle (`default.target → power-knowledge.service → powerd.service → default.target`) that caused `systemd` to delete `power-knowledge.service/start` on boot.
  - Added `RuntimeDirectoryPreserve=yes` so restarting `powerd.service` does not remove `%t/power/knowledge.sock`.
  - Added regression test `test_powerd_systemd_unit_has_no_default_target_cycle_and_preserves_runtime_dir` in `tests/test_release_contract.py`.
- **CI `pip-audit` temporary waivers ([#573](https://github.com/weby-homelab/power-framework/pull/573), [#574](https://github.com/weby-homelab/power-framework/pull/574)):**
  - Temporarily ignore unpatched `pillow==13.0.0` (`CVE-2026-137940`, tracked in [#572](https://github.com/weby-homelab/power-framework/issues/572)) and `bleach==6.4.0` (`GHSA-g75f-g53v-794x`, tracked in [#575](https://github.com/weby-homelab/power-framework/issues/575)).

### Changed & Testing
- **Lean Testing v2.0 pilot & hermetic test isolation ([#576](https://github.com/weby-homelab/power-framework/pull/576)):**
  - Added `.agents/testing-profile.yaml` and updated `.agents/AGENTS.md` with tiered verification (`T1–T4` dev loop, `tach check --exact`, conservative `T6` fallback).
  - Added autouse `_isolate_hf_hub_cache` fixture in `tests/conftest.py` to isolate non-`real_neural` tests from host model caches and LLM API keys.
  - Added `-p no:tach` in `pyproject.toml` `addopts` (keeping explicit `tach check --exact` gate), deduplicated single-version CI jobs to Python `3.13`, and parallelized `benchmarks/power35/scripts/run_continuity_benchmark.py`.
  - Closed mutation audit gap `M8` in `crates/power-ledger/tests/golden_parity.rs` (`import_batch` rejects `prev_event_hash` gaps even with valid `event_hash`).
- **Documentation drift alignment ([#571](https://github.com/weby-homelab/power-framework/pull/571)):** Aligned `README.md`, `README.ua.md`, and linked docs with the `v3.8.x` contract.

## [3.8.4](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.4) - 2026-12-17

### Fixed

- Stop re-verifying the active SQLite generation on every read by excluding `-shm`, `-wal` `ctime`, and empty `-wal` files from `_state_fingerprint` in `power_framework.core.generation_index` ([#561](https://github.com/weby-homelab/power-framework/issues/561), [#562](https://github.com/weby-homelab/power-framework/pull/562), [#564](https://github.com/weby-homelab/power-framework/pull/564), thanks to [@Turdus-M](https://github.com/Turdus-M)).
- Skip corrupt `tf_vectors.tf_data` payloads safely in `_vector_search` and return `[]` immediately when `max_results <= 0` ([#565](https://github.com/weby-homelab/power-framework/pull/565)).

### Performance

- Rank stored TF vectors in `_vector_search` before calling `_read_indexed_source` and `validate_metadata`, keeping cutoff ties for identical `(-score, title)` ordering and trimming unused `fts_notes` columns from the SQL `SELECT` ([#563](https://github.com/weby-homelab/power-framework/pull/563), [#565](https://github.com/weby-homelab/power-framework/pull/565), thanks to [@Turdus-M](https://github.com/Turdus-M)).

## [3.8.3](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.3) - 2026-12-10

### Added

- Add a read-only `power doctor PATH --verify-index-freshness` receipt comparing in-scope vault Markdown with both Python and native FTS indexes, with a versioned content-free JSON schema and exit codes `0/1/2` ([#555](https://github.com/weby-homelab/power-framework/pull/555)).

### Fixed

- Reject non-boolean `approved` values at the MCP wire boundary, including SDK-coerced numbers and strings, before any state-changing tool executes ([#555](https://github.com/weby-homelab/power-framework/pull/555)).
- Align native sidecar OKF auditing with the transition schema: `tags` is optional, while an explicit value must be a list of strings ([#555](https://github.com/weby-homelab/power-framework/pull/555)).

### Documentation

- Record the proposed server-enforced read-only native MCP profile and its verification gates for the 3.9 line. No native Rust behavior changed in this entry ([#555](https://github.com/weby-homelab/power-framework/pull/555)).

## [3.8.2](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.2) - 2026-12-08

### Added

- Add bilingual EN/UA user manuals (`docs/guides/user-manual.md`, `docs/guides/user-manual.ua.md`) ([#551](https://github.com/weby-homelab/power-framework/pull/551)).

### Fixed

- Negotiate `protocolVersion` and suppress replies to notifications in stdio `power mcp-proxy`, and pin HTTP `initialize` `protocolVersion` to `2026-07-28` ([#552](https://github.com/weby-homelab/power-framework/pull/552)).
- Fix version, MCPFS plugin capability, `power` CLI binary-collision, CI/development command, and hierarchical index protocol drift in `README.md` and `README.ua.md`.

## [3.8.1](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.1)

### Fixed

- Align the bundled agent skills with the native seven-tool MCP and five-command Rust CLI.
- Require an explicit existing vault for the bundled index generator instead of silently
  indexing a different directory.
- Add skill contract drift checks and clarify service persistence, first indexing, and
  safe MCP configuration updates in the deployment guides.

### Security boundary

- HTTP `/api/v1/exec` enforces `readonly` and returns HTTP 403 for write profiles.
  Local UDS MCP relies on the local-user trust boundary (`0600`, `SO_PEERCRED`):
  it does not independently authenticate human approval for `broker_exec`,
  `vault_audit`, or `task_transition`. Authenticated Streamable HTTP MCP is a
  separate surface and must not be assumed to inherit the REST exec restriction.
  Independent out-of-band human approval is planned for
  [v3.9.0](https://github.com/weby-homelab/power-framework/issues/550).

## [3.8.0](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.0) - 2026-12-06

### Added

- **Hybrid Rust + Python Control Plane (`ADR-0009`):** Decomposed monolithic runtime into a bounded-context Rust control plane (`powerd` single-writer daemon, `crates/power-ledger`, `crates/power-broker`, `crates/power-mcp`, `crates/power-cli`), optional Python `power-knowledge` sidecar, detached `plugins/power-plugin-mcpfs/`, and thin static SPA `web/`, governed by Draft 2020-12 JSON Schemas (`contracts/`) and `tach` module boundaries (`tach check --exact`).
- **Single-Writer Daemon & IPC (`crates/powerd`):** Single-writer `LedgerHandle` SQLite WAL actor, `0600` Unix Domain Socket (`powerd.sock`) with Linux `SO_PEERCRED` peer UID verification, loopback Axum HTTP/WebSocket `/api/v1/*` + `/ws/events` + `/mcp`, constant-time SHA-256 capability bearer tokens, W3C `trace_id` propagation, and `packaging/systemd/powerd.service`.
- **Cryptographic Ledger (`crates/power-ledger`, `#![forbid(unsafe_code)]`):** Byte-exact JCS canonical JSON and SHA-256 hash-chain parity with Python `v3.7.17` golden vectors, `proptest` invariants, `TrustedReplayReceipt` verification, and Phase-4 temporal authority / federated overlay separation.
- **Linux Execution Broker (`crates/power-broker`):** Landlock (`CompatLevel::BestEffort` targeting ABI v5 filesystem + ABI v4 TCP denial), `RLIMIT_AS`/`RLIMIT_CPU`/`RLIMIT_NOFILE`/`RLIMIT_FSIZE`, `setsid()` + PGID timeout kills, `env_clear()`, JSON-aware secret redaction, and DNS-pinned SSRF guards.
- **MCP `2026-07-28` & Fast CLI (`crates/power-mcp`, `crates/power-cli`):** Streamable HTTP (`POST /mcp`, `Origin`, `MCP-Protocol-Version`, `Mcp-Method`), 7 compact intent tools (>60% schema footprint reduction vs legacy 21-tool baseline), SEP-2133 Skills, SEP-2663 Tasks + `Resolve`, and `<15 ms` Rust `power` CLI + `power mcp-proxy`.
- **Knowledge Sidecar (`python/power-knowledge`):** Incremental chunk-hash SQLite FTS5 indexing, external OpenAI-compatible `/v1/embeddings` & `/v1/rerank` HTTP SPI (`Qwen/Qwen3-Embedding-0.6B`, `Qwen/Qwen3-Reranker-0.6B`), OKF/ROT/heal checks reporting over `powerd.sock`, and atomic `0o400` read-only projections (`POWER_STATUS.md`, `POWER Control.base`), with graceful `powerd` degradation when offline.
- **Static Web Cockpit (`web/`):** CSP-restricted SPA + `/healthz` + same-origin proxy (`web/server.py`) replacing direct container vault/SQLite access.
- **Project State Engine (PSE) & Retrieval Hardening (from Unreleased):** `power.project-event.v1` and `semantic-entity-schema-v1.json` contracts, 44-event deterministic semantic compiler, fail-closed authoritative replay boundary, FTS/dense regression benchmarks ([#519](https://github.com/weby-homelab/power-framework/pull/519), [#520](https://github.com/weby-homelab/power-framework/pull/520), [#522](https://github.com/weby-homelab/power-framework/pull/522)).

### Changed & Breaking

- **Detached `mcpfs` & Retired `models.lock.json`:** Extracted `src/power_framework/mcpfs/` and `tests/mcpfs/` out of core into `plugins/power-plugin-mcpfs/`; removed `release/models.lock.json` and `scripts/benchmark_mcpfs_vs_mcp.py`, decouples control-plane releases from bundled ONNX model weight hashes.
- **Zero-Vault-Mount Web Container:** Removed `:/brain:rw` and `power-web-cache` SQLite/vault mounts from `deploy/web/compose.yaml` and `deploy/web/Dockerfile`; Web UI now proxies strictly to `powerd` (`POWERD_API_URL`).
- **HTTP Exec Hardening:** `POST /api/v1/exec` over HTTP permits only `"readonly"` (`"workspace_write"` returns HTTP `403 Forbidden`).

### Migration Notes (`v3.7.x -> v3.8.0`)

- Run `powerd` as the single local writer (`powerd.sock` / `127.0.0.1:7420`), switch stdio MCP clients to `power --socket <POWERD_SOCK> mcp-proxy` (or direct Streamable HTTP `2026-07-28` at `POST /mcp`), and launch `python -m power_knowledge --socket <KNOWLEDGE_SOCK> --allowed-root <VAULT_ROOT> --powerd-socket <POWERD_SOCK>` with `POWER_EMBED_BASE_URL` / `POWER_RERANK_BASE_URL` (`POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` for local loopback SPI servers) when semantic/rerank retrieval is desired. Legacy Python `power`, `power-mcp`, and `power-web` entrypoints remain intact during the `v3.7 -> v3.8` transition window per `ADR-0009`.

## [3.7.17](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.17) - 2026-12-06

### Added

- Cross-server ONNX `auto` accelerator selection and graceful fallback via
  `create_onnx_session` and `_openvino_gpu_accessible()` (inspects Linux
  `/dev/dri/renderD*` access and Intel PCI vendor `0x8086`), automatically
  routing OpenVINO to `GPU` (`FP16` + persistent `cache_dir`) on Intel GPU hosts
  and to OpenVINO `CPU` (bounded `num_of_threads`) on headless CPU servers, with
  `auto` fallback to OpenVINO `CPU` and `CPUExecutionProvider`.
- Environment overrides `POWER_OPENVINO_PRECISION`, `POWER_OPENVINO_CACHE_DIR`,
  and `POWER_EMBED_PAD_MULTIPLE` (default `64`).
- Reproducible content-free BGE-M3 accelerator benchmark script
  `scripts/benchmark_embed_accelerators.py` and bilingual evidence reports
  (`docs/benchmarks/embedding-accelerators.md` and `.ua.md`).

### Changed & Fixed

- Enabled length-sorted batching with bucketed padding (`pad_to_multiple_of=64`)
  in `BGEM3OnnxManager.embed_batch`, `BGEM3Reranker.rerank`, and
  `index_sync._embed_and_store`, preserving exact output order;
  `BGEM3OnnxManager.embed_batch` also skips empty/whitespace inputs before
  inference.
- Synced `README.md`, `README.ua.md` (fixed `Codex` agent list parity,
  `src/power_framework/web/NOTICE.md` attribution link, and CLI description),
  OpenVINO guides, API docs, skills, and release manifests to `v3.7.17`.

## [3.7.16](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.16) - 2026-12-06

### Added

- Opt-in **POWER MCPFS Bridge** (`power integrations mcpfs ...` and
  `power_framework.mcpfs`), exposing governed POWER tools, bounded read-only
  `power://` resources, and `io.modelcontextprotocol/skills` over unprivileged
  Linux FUSE3 backed by pinned `openai/mcpfs@48b359f59fb58b7d679594d42dadaa205fd2e62c`
  (Apache-2.0). Disabled by default (`POWER_MCPFS_ENABLED=0`); native
  `power-mcp` stdio behavior is unchanged.
- Shared fail-closed MCP policy and credential redaction boundary in
  `power_framework.mcp.policy` and `power_framework.mcp.redaction` with explicit
  `disabled` / `readonly` / `operator` profiles, optional
  `POWER_MCP_POLICY_PROFILE` / `POWER_MCPFS_PROFILE` enforcement, `--project`
  scope isolation, runtime revocation, strict boolean argument guards, and
  hard denial of `apply_memory_change`, `archive_notes`, and
  `heal_frontmatter_tool` across MCPFS mounts.
- Portable `power-mcpfs` agent skill (`skills/power-mcpfs/SKILL.md`), ADR 0006,
  MCPFS architecture/installation/security/agent-guide/benchmark/rollback docs,
  and 3-arm benchmark harness (`scripts/benchmark_mcpfs_vs_mcp.py`).

### Changed & Fixed

- Unified `release/3.7` (`v3.7.16`) into sequential `main` development (`27` CLI
  commands, `21` MCP tools, plus opt-in POWER MCPFS Bridge) and synced
  `README.md`, `README.ua.md`, agent instructions/skills, and canonical
  documentation.
- Upgraded `filelock` dependency lock to `4.3.3` and refreshed `release/web-runtime.requirements.txt`.

## [3.7.15](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.15) - 2026-11-23

- Publish the native Linux package, CLI and MCP without building or publishing
  a Web image. This includes the fixes prepared for the unpublished 3.7.14 tag.

## [3.7.14] - Unreleased

### Fixed

- Preserve doctor diagnostics for FTS-only indexes without dense tables and
  correctly open relative index paths containing SQLite URI special characters.
  Reject missing or ordinary `fts_notes` tables when dense data is absent.

### Security

- Refresh security-relevant `uv.lock` pins, including MCP/mcp-types 2.2.0 and
  optional fastembed 0.9.1 / Pillow 13.0.0. Unlocked wheel installations can
  resolve different versions and require their own audit.

## [3.7.13](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.13) - 2026-09-15

### Fixed

- Task mutations stop when the event journal is missing, corrupt or inconsistent
  with the task. The Web UI still shows the snapshot with an integrity warning
  and disables mutation controls; direct mutation attempts return HTTP 409
  (`task_journal_integrity`). See the linked release for artifacts and checksums.

## [3.7.11] - 2026-09-02

### Fixed

- Hardened MCP, vault, search-index, control-state, native-installer, and
  launcher boundaries against path traversal, symlink escapes, stale plans, and
  unmanaged executable replacement.
- Added explicit `POWER_VAULT_DIR` enforcement, modern/legacy stdio MCP
  interoperability checks, deterministic tool-catalog metadata, and fail-closed
  CSRF settings validation.
- Added exact SSRF endpoint policy for external ROT/LLM calls, including
  IPv4/IPv6 resolution, redirect revalidation, DNS-rebinding resistance, and
  credential-origin restrictions; Ollama remains loopback-only because its
  client cannot safely pin remote connections.
- Made extended ROT usage reads side-effect-free, rejected invalid Web CSRF
  cookie names, and made Web image builds require an exact staged release wheel.

### Changed

- Native installation now uses a hash-pinned dependency lock, deterministic
  release slots, atomic activation, rollback checks, and managed public
  launchers.
- Release manifests, receipts, public readback, package attestations, and Web
  image provenance are bound to the same immutable source and workflow context.
- Synchronized the active package, runtime, Web, Skill, onboarding, migration,
  support, and release documentation surfaces to `3.7.11`.

## [3.7.10] - 2026-08-31

### Fixed

- Added immutable signed-tag admission, exact commit/tag binding, and safe
  recovery controls to the release workflow.
- Preserved the Web image digest through staging, attestation, and final GHCR
  promotion, with authenticated absence checks and public readback.
- Made release validation and public asset verification fail closed on
  incomplete Profile A/B, receipt, manifest, or attestation evidence.

### Changed

- Synchronized the active package, runtime, Web defaults, Skill, upgrade matrix,
  support, onboarding, migration, and release documentation to `3.7.10`.
- Kept `v3.7.9` and `v3.7.8` immutable historical boundaries.

## [3.7.9] - 2026-08-30

### Fixed

- Added one fail-closed verifier for downloaded release bytes, `SHA256SUMS`,
  the published manifest, release receipt, Profile A/B image identity, and
  attestation subjects.
- Made the GitHub Release manifest asset authoritative for runtime audits;
  checked-in `release/power-release-manifest.json` is now an explicit
  candidate-only template and cannot bind final artifact identities.
- Bound package and Web attestation IDs to their exact wheel/sdist and OCI
  subjects, and moved receipt generation plus local binding verification before
  the first GitHub Release upload.
- Added strict signed-tag/fingerprint and remote peeled-tag checks, deterministic
  ref validation, bounded release metadata downloads, and fail-closed manual
  recovery behavior.

### Changed

- Synchronized the active `3.7.9` package, runtime, Skill, Web, upgrade-matrix,
  support, onboarding, and migration documentation surfaces.
- Preserved `v3.7.8` as immutable historical evidence; this entry does not
  rewrite its tag, assets, manifest, baseline, receipt, or release notes.

## [3.7.8] - 2026-08-28

### Fixed

- Aligned generation and source-projection snapshot digests on one
  lexicographic relative-path order, so promotion succeeds when a directory
  and a sibling file share a name prefix (issue #360).
- Passed the packaged wheel to `anchore/sbom-action` through its file input,
  restoring the failed package SBOM release gate.
- Salted dense chunk IDs with their ordinal and automatically rebuilds stale
  dense manifests, so repeated identical sections cannot overwrite embeddings.
- Documented pausing live-vault writers while `power sync` captures and verifies
  its source snapshot.
- Corrected the locked dependency graph for MCP, filelock, fsspec, charset-
  normalizer, and the compatible stable `pydantic==2.13.5` /
  `pydantic-core==2.46.5` pair.

### Changed

- Updated the unified runtime, deployment defaults, release metadata, tests,
  onboarding guides, and both bundled POWER skills to the `v3.7.8` boundary.

## [3.7.7] - 2026-08-23

### Changed

- Advanced the unified release to a new immutable patch after the `v3.7.6`
  publication hit its mandatory validation gate; `v3.7.6` remains immutable
  historical evidence and is not rewritten.
- Added the missing mandatory Profile A MCP, Profile B Web, semantic, rerank,
  and public-readback gate declarations required by the release contract.

## [3.7.5] - 2026-08-23

### Historical / superseded

- The immutable `v3.7.5` tag and GitHub Release were created before the v6
  corrective release design was complete. They remain historical evidence and
  are superseded by the corrected `3.7.7` target; no `v3.7.5` identity is
  rewritten.

### Original migration changes (historical)

- Unified the Web UI into the `power-framework` distribution under
  `power_framework.web`; native and Web runtimes now share one versioned wheel.
- Made `~/.local/bin/power-mcp` over stdio the only native MCP registration and
  retired the Docker MCP service and `power-gui` launcher.
- Added the Web-only, non-root Docker runtime on port `8080` with a read-only
  vault mount, dropped capabilities, and `/healthz` healthcheck.
- Replaced Suite-era installer/release artifacts with the hash-bound
  `power.release.manifest.v1` contract and unified release receipt.

## [3.7.6] - 2026-08-23

### Changed

- Corrected the unified release identity to a new immutable patch after the
  pre-merge `v3.7.5` publication path.
- Marked Profile A MCP/stdio as required and made the canonical Profile B Web
  image install locked `web`, `semantic`, and `rerank` extras.
- Bound publication to a signed tag push, least-privilege job permissions,
  deterministic OCI metadata, artifact-bound SBOMs, and public readback.

## [3.6.7] - 2026-08-21

### Changed

- Narrowed the supported Python contract and CI matrix to the two latest stable
  feature releases, Python 3.13 and Python 3.14 (`>=3.13,<3.15`).
- Updated the GUI Docker runtime and active installation documentation to match
  the two-version support boundary.
- Carried the 3.6.6 machine-only evidence boundary forward without claiming
  real-vault quality or human-annotated retrieval quality.

## [3.6.6] - 2026-08-20

### Changed

- Published the machine-only retrieval/runtime evidence release boundary.
- Updated the clean-install, upgrade-matrix, and release receipts from 3.6.5
  to 3.6.6 while preserving Linux-first support and fail-closed contracts.
- Human-annotated retrieval evaluation is excluded from this release; no
  human-quality or real-vault quality claim is made.

## [3.6.5] - 2026-08-20

### Added

- Added the immutable source read-model projection for `source.list`, `source.stats`,
  `source.read`, and `source.graph`, with generation-bound revision and coverage
  validation.

### Changed

- Hardened generation activation and readback metadata for the POWER Application
  API v2 contract.
- Kept the public release boundary Linux-only; dense and reranked providers remain
  conditional on a verified local model snapshot and provider binding.

## [3.6.4] - 2026-08-19

### Added

- **Crash-consistent multi-artifact transactions**: `TaskStore` now wraps
  snapshot, event, checkpoint, completion-receipt, decision, decision-receipt,
  and memory-history writes in a recoverable transaction manifest (WAL)
  under the per-vault writer lock. A hard process kill between writes leaves a
  `prepared` manifest; the next `lock()` runs `recover()`, which deterministically
  reconciles to `committed`, `rolled_back`, `reconciled_rollback`, or `fail_closed`.
- **Deterministic fault-injection harness** (`power_framework.core.fault_injection`):
  opt-in, inert by default, lets tests arm named crash points (e.g.
  `task.create`, `decision.resolve`, `memory.apply`) to reproduce the hard-kill
  scenarios the manifest recovers from.
- **Reversible v1 → v2 migration**: `migrate_v1_work_packets` now writes a
  content-free manifest, retains the original v1 bytes in `.power/migration/v1-backup/`,
  is idempotent and interrupt-safe, and ships `rollback_v1_migration()` which never
  destroys the original evidence.
- **Observability**: `recover()` appends redacted recovery records (tx id, op,
  stage, affected IDs) to `.power/tasks/recovery.log`.

### Changed

- Documents now clearly distinguish **atomic single-file writes** (per-artifact
  replace + exception-time rollback) from **crash-consistent multi-artifact
  transactions** (manifest/WAL with automatic reconciliation). The latter is the
  guarantee added in 3.6.4.

## [3.6.3] - 2026-08-19

See the [3.6.3 release notes](https://github.com/weby-homelab/power-framework/blob/v3.6.3/docs/release-3.6.3.md) for the task and decision contracts.

### Fixed

- Separated Task revision from event sequence and validated hash-linked event journals.
- Hardened bounded Task mutation and deterministic Decision expiry semantics.
- Added durable proposal apply-by-ID boundary.

## [3.6.1] - 2026-08-17

See the [3.6.1 release notes](https://github.com/weby-homelab/power-framework/blob/v3.6.1/docs/release-3.6.1.md) for the concurrency changes.

### Added

- **Strict 50% CPU Throttling Mandate & Concurrency Guard**:
  - Implemented `get_cpu_worker_limit()` and `enforce_cpu_throttling_env()` in `power_framework.core.utils`.
  - Enforced a hard upper bound of ≤ 50% CPU capacity: `max(1, (os.cpu_count() or 4) // 2)` across all worker pools, `ThreadPoolExecutor`, ONNX Runtime sessions (`intra_op_num_threads`), fastembed, and native threading libraries.
  - Automatically enforce `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `VECLIB_MAXIMUM_THREADS`, `NUMEXPR_NUM_THREADS`, and `POWER_EMBED_NUM_THREADS` on package import, CLI invocation, and FastMCP server startup.
  - Added comprehensive unit tests in `tests/test_cpu_throttling.py`.

### Changed

- Updated `LinkRotChecker` to strictly use `get_cpu_worker_limit()`.
- Clamped ONNX session and embedding engine threads in `embeddings.py` and `reranker.py` to `get_cpu_worker_limit()`.
- Updated release version across `pyproject.toml`, `models.lock.json`, `SKILL.md`, runtime contracts, and agent guides.

## [3.6.0] - 2026-08-13

See the [3.6.0 release notes](https://github.com/weby-homelab/power-framework/blob/v3.6.0/docs/release-3.6.0.md) for the Linux release scope.

### Changed

- Extracted atomic index synchronization from `core.searcher` into the dedicated
  `core.index_sync` module while preserving compatibility exports and the
  generation, crash-recovery, maintenance, and low-memory contracts.
- Audited installation, migration, MCP onboarding, support-matrix, and launcher
  metadata against the executable package contract.
- Scoped release evidence to the `3.5.0 -> 3.6.0` Linux upgrade path, executed
  on the Ubuntu CI runner.
  macOS and Windows are deferred without a scheduled target and are not part of
  this release's CI, upgrade, compatibility, performance, or quality claims.

### Fixed

- Cleared CodeQL Python quality findings without changing the public inventory
  of 24 CLI commands and 20 MCP tools.
- Prevented historical source-bound 3.5.0 evidence from being reused as 3.6.0
  evidence by assigning the release workflow a fresh `power36-*` namespace.
- Upgraded synthetic Phase 8 receipts to v2 with exact release, commit, tree,
  clean-state, and worktree-hash binding; candidate and final generators now
  reject stale receipts from another checkout.
- Removed the private real-vault/sealed-human GitHub Secrets gate from normal
  publication. Those evaluations remain optional and do not block the Linux
  release.

## [3.5.0] - 2026-08-12

### Added

- Added the bounded read-only doctor/bootstrap contract, transactional memory
  and maintenance receipts, durable handoff, visible control-plane views,
  FTS-first packaging, retention controls, and Phase 8 technical evidence.
- Added tag-bound package, SBOM, upgrade-matrix, provenance, and GitHub release
  readback gates.

### Changed

- Reduced the supported release boundary to Ubuntu/Linux. macOS and Windows
  were explicitly deferred and were not certified by the 3.5.0 release.
- Isolated neural, graph, reranking, expansion, and ROT implementations behind
  optional or experimental boundaries so the base path remains offline FTS.

## [3.4.5] - 2026-08-10

All POWER 3.4+ phases completed (Milestone 3.4.5 — DONE):

• 3.4.0 (Restore Truth): Signed v3.4.0 release, removed false configuration statements.

• 3.4.1 (One Truthful Contract): Single power doctor --json, 20 MCP tools, risk annotations, bilingual documentation.

• 3.4.2 (Closed Mutation Workflow): Atomic write transactions with post-condition checking and rollback scheme.

• 3.4.3 (Durable Handoff): Work packets in Markdown, checkpoints, prompt injection protection.

• 3.4.4 (Fast and Useful Retrieval): Generational caching, matrix vector multiplication, exact dense matrix cache, synthetic quality oracle power31-quality-comparison-v1. Semantic Search (BGE-M3 1024d) is fixed as the only default.

• 3.4.5 (Cross-Platform Release): [DONE] - full coverage of Linux, Windows 11 25H2 (Codex validation) and macOS (CI smoke). Bilingual Support Matrix integrated into CI/drift gates.

### Added

- Added Cross-Platform Supported Release baseline with verified Linux, macOS (`macos-latest` Python 3.13 CI smoke), hosted Windows Server, and physical Windows 11 25H2 GPU boundaries (`docs/support-matrix.md`).
- Added synthetic quality oracle harness `benchmarks/power31/scripts/evaluation/run_quality_comparison.py` evaluating `semantic` vs `reranked` retrieval over dataset v1 (228 queries) with paired statistics and latency tracking.
- Added CUDA ONNX Runtime binding verification on GPU host WS (`192.168.2.24`, RTX 2080 Ti).

### Changed

- Confirmed Semantic Search (BGE-M3 1024d) as sole canonical default retrieval engine. Reranker is rejected as default due to statistically significant degradation on English notes and latency/VRAM overhead.
- Updated FastMCP package version readback in `get_server_info` tool and doctor report JSON.

## [3.4.0] - 2026-08-09

### Added

- Added a reproducible, hermetic FTS operator A/B benchmark comparing SQLite
  FTS5 `OR` vs `AND` (`POWER_FTS_OPERATOR`) over the frozen synthetic
  `power31/dataset/v1` corpus (228 paired queries, independent graded qrels,
  paired bootstrap 10,000 resamples, zero-result diagnostics). Harness lives in
  `benchmarks/fts_operator/` with 36 hermetic regression tests; canonical run
  artifacts are committed under `benchmarks/fts_operator/results/run-20260806/`.
  Result: OR preferred (Recall@10 0.625 vs 0.057; AND returns zero results for
  82.5% of queries). `DEFAULT_FTS_OPERATOR = "OR"` is unchanged — no code
  change is recommended by this evidence. See
  `docs/benchmarks/fts-or-vs-and.md`.
- Added `power doctor`, a read-only, machine-readable diagnostic that reports
  package/runtime state, active search generation, index coverage, model cache,
  and the provider bound by a real ONNX Runtime session.
- Added a fail-closed `power import --dry-run` migration planner that reports
  foreign frontmatter, collisions, and quarantine changes before writing.
- Added cache namespace provenance plus `power cache list` and
  `power cache prune` for inspectable, scoped cache hygiene.

### Changed

- Made hierarchical catalogs recursive, explicitly linked, and bounded to
  32 KiB UTF-8 pages with deterministic pagination.
- Closed the MCP ingest-to-search loop so a successful agent write can be
  synchronized and retrieved through the same governed surface.
- Made dense-loss policy explicit across sync interfaces; an explicit device
  request now fails closed when the requested provider cannot actually bind.
- Refreshed both bundled agent skill copies and made their CLI/MCP/version
  contract part of the documentation-drift gate.

### Fixed

- Isolated healer failures per note, quarantined foreign frontmatter, and
  normalized failure paths on Windows so one malformed note cannot abort a
  whole batch or leak machine-specific paths.
- Made sync coverage an explicit invariant instead of allowing excluded notes
  to disappear silently.

## [3.3.2] - 2026-08-05

### Fixed

- Fixed the Windows-incompatible destination overwrite path in `power rename`:
  the physical file move now uses `os.replace()` instead of `os.rename()`, which
  would raise `FileExistsError` on Windows when the destination already exists.
- Added regression coverage proving the existing-destination overwrite contract
  and asserting the implementation calls `os.replace` directly, so the fix
  cannot silently regress on POSIX-only CI.

## [3.3.1] - 2026-08-03

### Added

- Added the fail-closed machine-only M2–M5 technical gate over synthetic M2/M3,
  transactional M4, and tag-bound M5 release checks.
- Added a regression test for file-backed async mutation completion on Python
  3.13 runtimes.

### Changed

- Release evidence explicitly records `human_quality_certification=false`,
  `production_quality_claim=false`, and `sealed_holdout=do_not_open`.

## [3.3.0] - 2026-08-02

### Added

- Added a transparent M2 remediation readback with the curator-set `recall@10`
  threshold of `0.75`; the original `0.80` receipt remains immutable.
- Preserved the historical evaluator's `0.80` default; the lower threshold is
  bound to the explicit v2.1 policy/readback profile.
- Recorded the independent architecture-test fixes and portable retrieval/indexing gates.
- Added regression coverage proving the historical v2 and explicit v2.1 threshold profiles cannot be conflated.

### Changed

- Kept the sealed holdout closed and made no human-quality or production-certification claim.

## [3.2.7] - 2026-07-29

### Added

- Added governed candidate graph decisions, temporal retrieval semantics, and
  a transactional memory API shared by library, CLI, and MCP clients.
- Added a fail-closed remote egress policy and negative regression coverage.
- Added a repository-scoped security threat model and a regression test for
  its M1 control references.

### Changed

- Added `power memory` and five MCP memory tools, bringing the public command
  and tool counts to 16 and 17.
- Updated current installation and release documentation to 3.2.7.

## [3.2.6] - 2026-07-28

### Added

- Added a shared per-vault mutation boundary for CLI and MCP writers.
- Added in-process reentrant locking plus a cross-process file lock so writers
  cannot publish conflicting vault mutations concurrently.
- Added resource-safe coverage helpers and regression tests for multi-vault
  isolation, lock ordering, cancellation, and failure cleanup.

### Removed

- Removed the daemon index worker and process-global active-vault state.

### Fixed

- Routed all supported vault mutations through the same lifecycle and locking
  contract, preserving legacy write aliases without retaining an unmanaged
  asyncio worker.

## [3.2.5] - 2026-07-28

### Added

- Immutable per-vault SQLite search generations with an authoritative active
  state pointer, integrity-checked read-only resolution, current/previous
  retention, and verified legacy-index migration.
- Fault coverage and versioned failure receipts for OOM, `ENOSPC`, SQLite lock,
  corrupt staging DB, source races and process-kill publication checkpoints.

### Changed

- Raised the supported Python runtime and CI matrix to Python 3.11–3.14.
- Switched Ruff's target version to Python 3.11 and removed Python 3.10 from
  active release evidence.

## [3.2.4] - 2026-07-27

### Fixed

- Made `related` metadata accept YAML mappings for typed `TypedRelation` values
  while preserving plain-string backward compatibility.
- Made vault link resolution path-aware for GFM links and duplicate-basename
  safe; ambiguous links now fail the health gate instead of being guessed.
- Ignored illustrative links inside fenced and inline code when building the
  knowledge graph and lint report.

### Added

- Hierarchical indexing now catalogs `PROTOCOLS/` and valid root-level daily
  logs in addition to the PARA folders.
- Added regression coverage for typed YAML relations, relative GFM links,
  duplicate basenames, code examples, and the expanded index scope.

### Documentation

- Synchronized the 3.2.4 version across the package metadata, CLI/MCP entry
  points, Skills, installation guides, migration guides, and release docs.

## [3.2.3] - 2026-07-27

### Added

- Optional OKF Memory Contract v0.2 metadata: typed memory kind, confidence,
  validity dates, provenance, write policy, sensitivity, and supersession
  fields. Existing v0.1 notes remain valid.
- Provenance source and SHA-256 content evidence for notes written by
  `power synthesize` and MCP `ingest_note`.
- Regression coverage for the memory contract, provenance validation, parser
  round-trips, healer preservation, and source changes during index sync.

### Changed

- `power sync` rechecks the BLAKE2 source snapshot before promotion. A source
  that changes while staging is in progress fails the generation and leaves the
  prior active index searchable.
- Parser and healer preserve unknown, including nested, frontmatter extensions
  rather than silently dropping them.

### Documentation

- Added [3.2.3 release notes](https://github.com/weby-homelab/power-framework/blob/v3.2.3/docs/release-3.2.3.md). Release assets include a
  wheel, source distribution, SPDX SBOM, and GitHub provenance attestation.
- Retired the incomplete pre-merge 3.2.1 evidence set in favor of the canonical
  checksum-verified post-merge WS evidence package.

## [3.2.2] - 2026-07-27

### Added

- Stable vault identities and isolated per-vault SQLite search databases.
- Staged, integrity-checked index generations with atomic publication and
  rollback to the previous active database on failure.

### Documentation

- Added [3.2.2 release notes](https://github.com/weby-homelab/power-framework/blob/v3.2.2/docs/release-3.2.2.md) and a machine-checkable
  documentation-drift gate.

## [3.2.1] - 2026-07-24

Historical evidence: [full-sync test report](https://github.com/weby-homelab/power-framework/blob/v3.2.1/docs/tests/P.O.W.E.R.3.2.1-TEST-2.md).

### Fixed

- Handled structured dictionary targets and section anchors in Second Brain graph builder.
- Refined Low-RAM deployment guidance in English and Ukrainian documentation.
- Decoupled license badge formatting in footer and ensured ruff format compliance.

### Added

- Added P.O.W.E.R. 3.2.0 test evidence report.

## [3.2.0] - 2026-07-23

### Added

- Curated bilingual semantic ground truth and graded ranking evaluation.
- Deterministic local triplet extraction persisted in the SQLite `relations`
  table, plus semantic related-note suggestions.
- A serialized MCP write queue and regression coverage for concurrent writes.

### Changed

- Removed the OKF `description` schema cap; catalog rendering remains compact.
- Dense retrieval is fail-closed by default and marks an explicitly allowed FTS
  downgrade in result metadata.
- The default reranker uses the SHA-pinned Apache-2.0
  `onnx-community/bge-reranker-v2-m3-ONNX` snapshot; CC-BY-NC Jina remains an
  explicit opt-in.

### Release status

- This is a beta/research release. A target-hardware RSS measurement and a
  validated EACL-2026 UDCG implementation remain required for production claims.

## [2.3.0] - 2026-07-20

### Changed

- **Embedding default reverted to fastembed Granite**: `POWER_EMBED_PROVIDER`
  default is now `fastembed` with
  `ibm-granite/granite-embedding-97m-multilingual-r2` (384d, ~90 MB, 200+
  languages incl. Ukrainian, 32K context). This **reverts** the v2.2.3 default
  (`Qwen3-Embedding-0.6B-ONNX`, 1024d) because Qwen3 has a known CPU
  memory-spike / segfault bug on documents >8K tokens
  (QwenLM/Qwen3-Embedding#154, text-embeddings-inference#667) — common in this
  vault. Qwen3-0.6B-Q4F16 remains OPT-IN for hosts >32 GB RAM.
- Default reranker falls back to `jina-reranker-v2-base-multilingual` when the
  embed provider is not `qwen3`.

### Added

- **Comparative UA↔EN search-quality benchmark** (`bench_230.py` /
  `bench_230_ip.py`) and validated ground truth (`search_gt_uaeu.json`,
  grep-verified against the live vault) — extends the 2.2.3 quality test, fixes
  the B5 (hand-written GT) failure.

### Known Issues (measured, 2.3.0-TEST.md)

- **RAM contract violated**: Granite peaks at **38.6 GB** during sync of a
  132-file sub-vault (code comment claims "well under 1 GB"). Qwen3-opt-in
  attempts a **~400 GB** MatMul allocation and hangs on CPU. Neither backend
  honors the ≤12 GB target on constrained hosts.
- **Dense semantic search contributes ~0 on UA↔EN**: `semantic` recall@5 = 0.000
  on the validated GT; `hybrid` is identical to `fts` (RRF fuses an empty dense
  path). All useful signal comes from FTS + the Jina reranker (`hybrid_reranked`
  reaches recall@5 0.492 / nDCG@5 0.597).
- **Silent failures (FP-7)**: `semantic` / `hybrid_reranked` sync embeddings
  asynchronously in the background and return empty results (no error) when
  vectors are absent. A concurrent `disk I/O error` during background sync
  silently corrupts the `chunk_embeddings` table.
- **Documentation drift**: README / CHANGELOG still state Qwen3 as the default;
  the code default is Granite. Must be corrected.

### Evolution Summary (1.8.0 → 2.3.0)

- **Improved (engineering)**: search grew from a single mode (1.8) to **5 modes**
  (FTS5/BM25, Dense, Hybrid-RRF, Semantic, Hybrid-Reranked); FTS latency cut from
  46 s spikes to 14–17 ms; test suite grew **198 → 413 tests** (75%+ coverage);
  critical bugs BUG-01..04 fixed; UDCG metric (EACL 2026) added; SSRF / path-
  traversal / Docker hardening shipped in 1.8.
- **Regressed / unresolved (search quality)**: cross-lingual UA↔EN retrieval is
  **not solved**. MiniLM (2.2.x) scored MRR_S 0.298; Granite default (2.3.0)
  scores **0.000** semantic — a quality regression. The embedding stack was
  rewritten three times (MiniLM → Qwen3 → Granite) yet the only real quality gain
  comes from the **reranker**, not the dense encoder. **v2.3.0 is NOT recommended
  for production on UA↔EN vaults without an FTS + reranker fallback.**

## [2.2.3] - 2026-07-19

### Added

- **Qwen3 embedding backend as default provider**: `power sync` now defaults to
  `POWER_EMBED_PROVIDER=qwen3` (`Qwen3-Embedding-0.6B-ONNX`, 1024d, ONNX
  Runtime, no PyTorch). Resolves FP-3/FP-4 (MiniLM 384d was cross-lingual
  blind: UA→EN MAR@5=0.208). Verified on `ws` (123 GB RAM): full vault sync
  completes with peak RSS ~14 GB; VMEM cap is opt-in via
  `POWER_SYNC_VMEM_LIMIT_MB` (0 = disabled, recommended on large hosts).
- **`power sync --force`**: full rebuild of dense-embedding tables. Required after
  a provider / dimension change so stale 384d vectors are not kept alongside
  1024d ones (incremental sync only revisits files whose `mtime` changed).
- **Multilingual Qwen3 reranker**: `RerankerManager` now prefers
  `Qwen3-Reranker-0.6B-ONNX` (via `qwen3-embed`) whenever the embed provider
  is `qwen3`, eliminating the PyTorch/Jina dependency and fixing FP-5
  (reranker degraded quality on cross-lingual queries).
- **`power heal --limit N`**: cap the number of healed notes per run for large
  vaults / batch processing.
- **UDCG retrieval metric (EACL 2026)**: `power_framework.core.metrics.udcg`
  computes Utility-Discounted Cumulative Gain — a utility-aware replacement for
  MRR/nDCG that predicts LLM RAG usefulness. Includes `normalized_udcg` and
  `utilities_from_relevance`.
- **Frozen ground-truth fixture**: `tests/fixtures/search_gt.json` with
  `GT-LEXICAL` / `GT-SEMANTIC` / `GT-RAG` query sets to make benchmark results
  reproducible and fix FP-6 (GT instability).

### Changed

- Default reranker model constant documented as `QWEN3_RERANKER_MODEL` env
  override; `DEFAULT_RERANKER_MODEL` retained as fallback for non-qwen3 hosts.
- `heal_vault` accepts an optional `limit` parameter.

## [2.2.2] - 2026-07-18

### Fixed

- **Critical silent failure in dense/hybrid search modes (BUG-01)**: passing a
  string `vault_dir` (as the CLI, tests, FastAPI and MCP integrations do)
  crashed `vector`, `semantic` and `hybrid_reranked` modes via
  `TypeError: unsupported operand type(s) for /: 'str' and 'str'`. The error was
  swallowed by a per-row `try/except`, so the modes returned **0 results with no
  error**. `search_vault` now coerces `vault_dir` to a resolved `Path` on entry.
- **Reranker reloaded on every query (BUG-03)**: `_hybrid_reranked_search`
  instantiated a fresh `RerankerManager` per call, re-loading the cross-encoder
  model (up to 40 s first call). The model is now cached as a module-level
  singleton (`_get_reranker()`), so only the first call pays the load cost.
- **Semantic single-query latency spikes (BUG-04)**: `FastEmbedManager.embed()`
  used fastembed's default `parallel=0`, spawning ONNX subprocess pools on every
  call (intermittent 10–30 s latency). It now bounds `parallel` to
  `POWER_EMBED_NUM_THREADS`, dropping warm latency to ~2 s.
- **Pre-existing CI blockers**: fixed Ruff (S112/SIM105/TC003/PT022) and MyPy
  strict errors (healer/reranker/searcher type annotations) that prevented the
  required lint/type checks from passing.

### Added

- **IR benchmark report:** a historical comparative evaluation of all five
  search modes on a real vault. Its measured results were specific to that
  retired benchmark corpus and are not current release evidence.

## [2.2.1] - 2026-07-18

### Fixed

- **Critical RAM blowup on multi-core hosts**: `FastEmbedManager.embed_batch`
  passed `parallel=0` to fastembed, which spawns **one model subprocess per
  CPU core**. On a 20-core host this loaded 20 copies of the MiniLM ONNX model
    - ONNXRuntime arena, ballooning RSS to **~32 GB** (observed on `ws`). Now
      `parallel` is bounded to `POWER_EMBED_NUM_THREADS` (default 2), so peak RSS
      drops to **~700 MB** regardless of core count.
- Added regression test `test_fastembed_parallel_is_bounded_not_all_cores`.

## [2.2.0] - 2026-07-18

### Added

- **Low-RAM sync (OOM fix)**: `_sync_vault_to_db` now embeds documents and chunks
  in **batches** via `embed_batch` instead of one `embed()` call per item. Peak
  RAM is bounded by `POWER_EMBED_BATCH_SIZE` (default `32`), not vault size.
- **Adaptive batch shrinking**: on `MemoryError` the batch size halves and the
  batch is retried, so a sync survives memory pressure instead of crashing.
- **Thread capping**: the embedding engine is pinned to `POWER_EMBED_NUM_THREADS`
  (default `2`) via `OMP_NUM_THREADS` / `OPENBLAS_NUM_THREADS` to keep low-core
  CPUs responsive.
- **Process vmem backstop (opt-in)**: `power sync` can apply an `RLIMIT_AS` cap
  via `POWER_SYNC_VMEM_LIMIT_MB` (default `0` = disabled) so a runaway batch
  cannot trigger the kernel OOM-killer. Disabled by default because some backends
  (e.g. Qwen3-0.6B ONNX) need >6 GB for their inference arena.
- **Streamed DB commits**: vectors are committed every `POWER_EMBED_COMMIT_EVERY`
  items (default `50`), preventing the SQLite WAL from buffering the whole vault
  (which previously spiked ZFS write interrupts).
- **Graceful degradation**: if even `batch_size=1` cannot be allocated (backend
  arena exceeds RAM), the item is **skipped and logged** instead of aborting the
  whole sync.
- **Low-RAM model matrix** documented in `OOM_RECOVERY_PROTOCOL.md`: default
  `fastembed` MiniLM-L12 (~470 MB, safe on 8 GB) vs opt-in `qwen3` 0.6B ONNX
  (needs >=12 GB).
- **`OOM_RECOVERY_PROTOCOL.md`** with low-RAM deployment guidance and a
  centralized `remote-embedding` server option.
- **`tests/test_low_ram_sync.py`** regression guard: asserts batch embedding is
  used, survives simulated allocation failure, and skips embedding in FTS-only mode.

### Changed

- Default `POWER_EMBED_BATCH_SIZE` lowered to `8` (was per-item) and the sync path
  now batches doc + chunk embeddings instead of one `embed()` call per item.
- Background `index_worker` and `power sync` inherit the same bounded-memory
  embedding path.

## [2.1.2] - 2026-07-17

### Fixed

- **Vault Path Resolution Fallback**: Fixed path resolution to search for `POWER_VAULT_PATH` environment variable in addition to `POWER_VAULT_DIR` before falling back to current working directory (`os.getcwd()`). This prevents misplaced folder creation when MCP servers run with `POWER_VAULT_PATH` configured.

## [2.1.1] - 2026-07-17

### Added

- **Rename Propagation**: Added `power rename` CLI command to physically rename a note and automatically update all its GraphRAG references (`related` field) in other notes' frontmatter.
- **SQLite Auto-Vacuum**: Added `auto_vacuum=INCREMENTAL` to SQLite database and automatic database `VACUUM` on file deletions to prevent DB size bloat.

### Changed

- **Multilingual Reranker**: Upgraded default cross-encoder model to `jinaai/jina-reranker-v2-base-multilingual` for superior mix-lingual UA+EN ranking quality.

## [2.1.0] - 2026-07-17

### Added

- **TF-Vector Caching**: Added `tf_vectors` table in SQLite to cache pre-computed sparse TF-vectors of notes. This accelerates vector search to sub-10ms and eliminates disk I/O of reading and tokenizing all files during search.

### Fixed

- **Query Expansion RRF Fusion Bug**: Redesigned `search_vault` to run database sync exactly once per search session and merge query expansion results in a single-pass RRF fusion, resolving the bug where highly-relevant results were demoted (RRF TC-11).
- **SQLite Latency Spikes**: Decoupled database sync from individual searches. DB sync now runs once globally at the start of search session, preventing redundant disk scans.

## [2.0.5] - 2026-07-17

### Documentation

- **README / README.ua.md accuracy pass** — aligned docs with actual v2.0.4 behavior and TEST-2/3/4 results:
    - Coverage badge and test count corrected to **377 tests, 73%+ coverage** (was "360+, 80%").
    - Embeddings documented as **pluggable** (`MiniLM-L12-v2` default / `BGE-M3` / `Qwen3-0.6B`) instead of hardcoded MiniLM.
    - Added **reranker caveat**: `hybrid_reranked` (MiniLM ms-marco) degrades mix-lingual UA+EN quality (MAR@5 −22%, ×8 latency); use `hybrid` without reranker.
    - Added **Known Issues** section: RRF fusion edge case (TEST-2 TC-11), FTS5 ~46 s latency spikes, reranker mix-lingual regression.
    - Test Reports section now links TEST-2 (IR), TEST-3 (cross-lingual), TEST-4 (BGE-M3 vs Qwen3 + reranker).
    - Install/pin references bumped to `v2.0.4`; JSON-LD `softwareVersion` updated.

## [2.0.4] - 2026-07-17

### Fixed

- **Parallel-access "database is locked"**: WAL mode (`PRAGMA journal_mode=WAL`) and `busy_timeout=30000` are now applied on **every** SQLite connection in `searcher.py`, not only inside `_init_db`. Previously a fresh connect opened in `DELETE` journal mode and could collide with the long-lived MCP server connection, raising `SQLITE_BUSY` under concurrent FTS/vector calls.
- **Unnecessary embedding-model load on FTS**: `_sync_vault_to_db` no longer instantiates `EmbeddingManager` and re-embeds every changed file during a plain full-text search. FTS sync (`sync_embeddings=False`) now refreshes only the FTS5 index and file metadata; dense embeddings are synced **only** when vector/semantic search is actually requested (`sync_embeddings=True`). This removes the ~6 GB bge-m3 spike from every FTS `power search` / `power index` run on memory-constrained hosts (e.g. PRXMX-01, 15 GB).
- **Race on model init**: Added a `threading.Lock()` around `FastEmbedManager._lazy_init` so parallel callers cannot load the embedding model twice.

### Changed

- **WAL-aware Git sync**: Added `*.db-wal` / `*.db-shm` to `.gitignore` so transient WAL files are never committed; the canonical DB snapshot (`brain/.power_search.db`) is committed only after a `wal_checkpoint(TRUNCATE)`.

## [2.0.3] - 2026-07-15

### Added

- **Status Dashboard Command**: Introduced the `power status` command to display structural statistics (total notes, PARA categories, OKF compliance level), Graph RAG relation counts, and vault health metrics (broken links, orphans, external reference counts).

### Changed

- **Robust Link Rot Checking**: Swapped urllib requests with a modern Chrome User-Agent header and added GET request fallbacks on HEAD failures to eliminate false-positive link rots.
- **Enhanced Metadata Healer**: Upgraded `power heal` to automatically correct Pydantic validation errors (trimming long descriptions, converting invalid type names/cases, parsing date-only timestamps to datetime, and forcing strings in tag lists).
- **Excluded Backups Folder**: Added `.backups` to central `EXCLUDED_DIRS` to avoid treating backups as active vault files.

## [2.0.2] - 2026-07-15

### Fixed

- **Memory OOM Prevention**: Switched default embedding model to `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions) reducing RSS RAM usage from ~6.3 GB to ~680 MB, preventing OOM crashes on low-resource hosts (e.g. 12GB RAM VPS/proxmox nodes).
- **Link Checker Parallelization**: Optimized `LinkRotChecker` using `ThreadPoolExecutor` to check external links in parallel, accelerating extended ROT audit (A2) from minutes to seconds.
- **Configurable Embedding Model**: Added environment variable `POWER_EMBEDDING_MODEL` to customize the model, with support for automatic `.env` loading and test suite isolation.
- **QueryExpander Empty Key Fallback**: Fixed fallback logic in `QueryExpander` to correctly respect explicitly passed empty `api_key=""` strings.

## [2.0.1] - 2026-07-15

### Changed

- **BAAI/bge-m3 default model**: Bumped default embedding model to `BAAI/bge-m3` (1024 dimensions) with custom ONNX community source registration.

## [2.0.0] - 2026-07-14

### Added

- **Dense Embeddings & Hybrid Search**: Integrated `fastembed` (`BAAI/bge-small-en-v1.5`) for local CPU-optimized dense vector embeddings. Added SQLite `chunk_embeddings` storage and `hybrid_reranked` search mode.
- **Cross-Encoder Reranking**: Integrated `RerankerManager` (`Xenova/ms-marco-MiniLM-L-6-v2`) to rank search candidates by query-document relevance scores.
- **Semantic Chunker**: Added `SemanticChunker` implementing the Anthropic Contextual Retrieval pattern, splitting markdown by H2/H3 headers, paragraphs, or fixed size, and prefixing each chunk with parent document context.
- **Query Expansion**: Added local synonym mappings (EN/UA) and LLM-based expansion via OpenRouter in `QueryExpander`.
- **GraphRAG Typed Relations**: Upgraded relation linking in OKF metadata with typed schemas (`path`, `relation`, `confidence`) and added a Mermaid export feature for note-level subgraphs.
- **Semantic ROT & Contradiction Audits**: Enhanced ROT hygiene checks with dense cosine similarity duplicate detection. Added `ContradictionDetector` to identify conflicting metadata or logical contradictions via LLM.
- **FastMCP Lazy Loading Tool Mapping**: Updated MCP tool registration schemas to support fast lazy-loading.
- **API Documentation**: Created comprehensive API markdown documentation for all four new RAG modules.

### Changed

- Bumped version to `2.0.0`
- Configured MyPy to ignore/skip external `numpy` type stubs, resolving incompatibility of PEP 695 syntax on Python 3.10/3.11 runtimes.
- Re-formatted codebase and resolved all Ruff linter and MyPy typecheck issues.

## [1.8.0] - 2026-07-06

### Added

- **FastMCP 3.x migration**: Switched from `mcp.server.fastmcp` to standalone `fastmcp>=3.2` (Prefect) — structured `ToolError` error handling, `ErrorHandlingMiddleware` with `mask_error_details=True`, `asyncio.to_thread` wrappers for heavy tools
- **HTTP transport for Docker**: MCP server supports both stdio (local) and HTTP (`:8000` with `/health` endpoint) via `POWER_MCP_TRANSPORT` env var
- **Docker security hardening**: `cap_drop: [ALL]`, `read_only: true`, `tmpfs /tmp`, HEALTHCHECK now correctly pings HTTP endpoint
- **`.github/dependabot.yml`**: Weekly pip + monthly GitHub Actions updates
- **`constants.py`**: Centralized exclusion lists, skip files, and system constants — single source of truth for all modules
- **Structured error reporting**: MCP tools raise `ToolError` instead of returning `"Error: ..."` strings
- **Centralized `__version__`**: Uses `importlib.metadata.version()` with fallback

### Changed

- **Python 3.14** added to CI matrix; `Dockerfile` base image bumped to `python:3.14-slim`
- **`mypy strict = true`**: Now matches CHANGELOG claims — actual strict mode enabled
- **Dependency groups (PEP 735)**: `[dependency-groups].dev` replaces `[project.optional-dependencies].dev`
- **Dev deps bumped**: `pytest>=8.0`, `pytest-asyncio>=0.24`, `pytest-cov>=6.0`, `ruff>=0.8`, `mypy>=1.13`
- **Async MCP tools**: All 11 MCP tools converted to `async def`; heavy operations use `asyncio.to_thread()`
- **`read_sub_index` split**: Read-only `read_sub_index` no longer writes files; `ensure_sub_index` added for write path
- **Test count unified**: README consistently shows 270+ tests, 81%+ coverage
- **CLI stdout/stderr**: `power search` results go to stdout; logs to stderr

### Fixed

- **Path-traversal**: `validate_vault_path` string-prefix weakness replaced with `Path.relative_to()` check
- **SSRF in LinkRotChecker**: Private/loopback/link-local IPs blocked before HTTP HEAD requests
- **Cache isolation**: `.power_search.db` and `.power_usage.db` moved to XDG cache dir (no longer pollute vault)
- **`install.sh` removed**: Stale script referencing pre-1.5.0 layout deleted; `pip install` from GitHub is the supported path
- **`relations.py` mojibake**: Corrupted UTF-8 stopword `"єї"` → `"є"`
- **Dead code removed**: Unused `candidates` variable in `suggest_related`
- **`mcp/__init__.py` added**: Explicit package marker for `from power_framework.mcp import ...` patterns
- **Docker HEALTHCHECK**: Now works with HTTP transport; container no longer perpetually `unhealthy`
- **`__version__` drift**: Single source via `importlib.metadata`; removed hardcoded string in `utils.py`
- **README OIDC claims**: Removed unsubstantiated "Trusted Publishing" claims; documented GitHub Release install path
- **`--cov-fail-under=70` enforced in CI**: Previously bypassed in GitHub Actions
- **Timestamp timezone normalization**: `OKFMetadata.timestamp` validator ensures UTC-aware datetimes

### Security

- **SSRF hardening**: LinkRotChecker blocks private/loopback/link-local IPs
- **Path-traversal hardening**: `relative_to()` replaces string-prefix check
- **Docker hardening**: `cap_drop: [ALL]`, `read_only: true`
- **mypy strict mode**: All source files pass strict type checking

## [1.7.1] - 2026-07-06

### Added

- **Frontmatter Healer**: `power heal <path>` — auto-fills missing fields with `--no-dry-run` and automatic backup
- **Markdown Quality Checks**: `power markdown-check <path>` — trailing whitespace, list markers, header jumps, code block language
- **MCP tools**: `heal_frontmatter_tool` and `check_markdown_tool`
- **Extended ROT Audit (A2)**: content dedup, link rot checks, freshness scoring, usage tracking

### Changed

- **Test suite expanded**: 198 → 270 tests
- **11 CLI commands** and **11 MCP tools**

## [1.7.0] - 2026-07-06

### Added

- **ROT Audit**, **Auto-Archive**, **Relation Suggestions**, **Cron Maintenance**

## [1.5.1] - 2026-07-03

### Added

- Post-Migration Self-Maintenance, empty folder support in hierarchical index

## [1.5.0] - 2026-07-03

### Added

- `src/` layout migration, `power search` CLI, OIDC Trusted Publishing, CodeQL SAST, GitHub Pages docs, FastMCP migration

## [1.4.0] - 2026-07-02

### Added

- CLI entry point (`power` command), init/lint/index/ingest

## [1.3.0] - 2026-07-02

### Added

- `power_core` package, Pydantic v2 schemas, CI/CD

## [1.2.2] - 2026-07-02

### Fixed

- Initial public release

[2.0.3]: https://github.com/weby-homelab/power-framework/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/weby-homelab/power-framework/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/weby-homelab/power-framework/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/weby-homelab/power-framework/compare/v1.8.0...v2.0.0
[1.8.0]: https://github.com/weby-homelab/power-framework/compare/v1.7.1...v1.8.0
[1.7.1]: https://github.com/weby-homelab/power-framework/compare/v1.7.0...v1.7.1
[1.7.0]: https://github.com/weby-homelab/power-framework/compare/v1.5.1...v1.7.0
[1.5.1]: https://github.com/weby-homelab/power-framework/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/weby-homelab/power-framework/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/weby-homelab/power-framework/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/weby-homelab/power-framework/compare/v1.2.2...v1.3.0
[1.2.2]: https://github.com/weby-homelab/power-framework/releases/tag/v1.2.2
