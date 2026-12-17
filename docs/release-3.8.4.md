# P.O.W.E.R. Framework v3.8.4

This patch release eliminates two major retrieval latency bottlenecks in the
transition Python runtime on mid- and large-size vaults, preserving full
fail-closed generation and metadata verification contracts on top of `v3.8.3`
([#564](https://github.com/weby-homelab/power-framework/pull/564),
[#565](https://github.com/weby-homelab/power-framework/pull/565), thanks to
[@Turdus-M](https://github.com/Turdus-M) for diagnosing and proposing both
improvements in [#561](https://github.com/weby-homelab/power-framework/issues/561),
[#562](https://github.com/weby-homelab/power-framework/pull/562), and
[#563](https://github.com/weby-homelab/power-framework/pull/563)).

## Fixed

- **Active-generation cache invalidation on read-only opens ([#561](https://github.com/weby-homelab/power-framework/issues/561), [#564](https://github.com/weby-homelab/power-framework/pull/564)):** `_state_fingerprint` in `power_framework.core.generation_index` previously included the SQLite `-shm` file and `-wal` `ctime`, both of which are modified on every read-only SQLite open. Because the fingerprint changed on every resolution, the active-generation cache never hit and `PRAGMA integrity_check` ran across the full generation database on every read. `_state_fingerprint` now keys only on the database file and committed non-empty WAL content (`dev`, `ino`, `size`, `mtime_ns`), ignoring `-shm`, WAL `ctime`, and empty WAL files while preserving `state_fingerprint[0]` for `_confirm_generation_checkpoint`.
- **Resilience in `_vector_search` ([#565](https://github.com/weby-homelab/power-framework/pull/565)):** Malformed `tf_vectors.tf_data` payloads are skipped inside `try/except (ValueError, TypeError, AttributeError)` instead of aborting the search, and `max_results <= 0` returns `[]` before touching SQLite.

## Performance

- **Pre-ranked top-K source materialization in `_vector_search` ([#565](https://github.com/weby-homelab/power-framework/pull/565)):** `_vector_search` (used by `vector`, `hybrid`, `reranked`, and `graph_assisted`) now scores stored TF vectors before calling `_read_indexed_source` and `validate_metadata`, preserving cutoff ties so `(-score, title)` ordering remains identical while trimming unused `fts_notes` columns from the initial `SELECT`.
- **Measured on a synthetic 600-note vault (`sync_embeddings=False`, `8b14e8d` vs `0913126`):**
  - `resolve_active_generation` (10 calls with live reader): `10 → 1` integrity checks (`547.92 ms → 80.11 ms`, `6.8×`)
  - `search_vault(..., mode="fts")`: `11 → 1` integrity checks (`752.22 ms → 146.34 ms`, `5.1×`)
  - `_vector_search(..., max_results=10)`: `600 → 60` source reads (`30965.03 ms → 306.27 ms`, `101.1×`)
  - `search_vault(..., mode="hybrid")`: `620 → 80` source reads (`31700.72 ms → 621.20 ms`, `51.0×`), with 100% identical top-10 results across all modes.

## Installation and compatibility

The `core-cli-mcp-v1` profile retains the Linux x86_64 Rust archive, Python
wheel and sdist, `power-knowledge` sidecar packages, hash-pinned dependency
lock, SPDX SBOM, upgrade matrix, and GitHub provenance attestations. It does not
publish a prebuilt Web container. Verify downloaded artifacts against the
release `SHA256SUMS` before installing them, and follow the
[Linux quick start](quick-start-linux.md) for the version-pinned install path.

For the MCP local UDS vs HTTP security and human-approval boundary, see
[v3.8.1 release notes](release-3.8.1.md#security-and-human-approval).
