# P.O.W.E.R. Framework v3.8.3

This patch release hardens MCP approval inputs, aligns native OKF auditing with
the transition schema, and adds a read-only dual-index freshness receipt on top
of `v3.8.2` ([#555](https://github.com/weby-homelab/power-framework/pull/555)).

## Fixed

- **MCP wire approval boundary:** `call_tool` now rejects `approved` values that
  are not JSON booleans (`1`, `"true"`, `"1"`, `null`) before policy evaluation
  or any state-changing tool executes, in both `legacy` and `auto` stdio
  handshake modes.
- **OKF parity:** the native sidecar auditor accepts omitted `tags`, matching
  the transition Python schema; an explicit value must still be a list of
  strings. Parity tests cover both validators and the healer plan.
- **Doc drift:** CLI documentation and the release contract reflect the
  `3.8.3` runtime version.

## Added

- **`power doctor PATH --verify-index-freshness`:** a read-only receipt that
  compares in-scope vault Markdown with the native and Python FTS indexes,
  verifies content hashes and FTS-row presence, and emits only counts and stable
  reason codes. Exit `0` = fresh, `1` = stale, `2` = inspection could not be
  completed safely. The versioned schema is
  [`docs/schemas/index-freshness-receipt-v1.json`](schemas/index-freshness-receipt-v1.json).
  It never prints note paths, hashes, database paths, snippets, or exception
  text, and does not prove postings quality, dense-vector coverage, or retrieval
  relevance. On S-Book, the live receipt for `/brain` reported `fresh` with
  907/907 native and 855/855 Python Markdown entries.

## Documentation

- The [3.9 read-only native MCP profile](plans/POWER-3.9-READONLY-MCP-PROFILE.md)
  is recorded as a **proposal with verification gates, not a shipped Rust
  change**. The Rust implementation could not be compiled on the host used to
  prepare the release because no C compiler (`cc`) is available. Independent
  out-of-band human approval remains planned for
  [v3.9.0](https://github.com/weby-homelab/power-framework/issues/550).

## Installation and compatibility

The `core-cli-mcp-v1` profile retains the Linux x86_64 Rust archive, Python
wheel and sdist, `power-knowledge` sidecar packages, hash-pinned dependency
lock, SPDX SBOM, upgrade matrix, and GitHub provenance attestations. It does not
publish a prebuilt Web container. Verify downloaded artifacts against the
release `SHA256SUMS` before installing them, and follow the
[Linux quick start](quick-start-linux.md) for the version-pinned install path.

For the MCP local UDS vs HTTP security and human-approval boundary, see
[v3.8.1 release notes](release-3.8.1.md#security-and-human-approval).
