# P.O.W.E.R. Framework v3.8.5

This patch release fixes a `systemd --user` ordering cycle in `powerd.service`
that prevented `power-knowledge.service` from starting at boot, preserves the
shared runtime directory across `powerd` restarts, and adopts the Lean Testing
v2.0 pilot improvements on top of `v3.8.4`.

## Fixed

- **`powerd.service` `systemd --user` ordering cycle ([#574](https://github.com/weby-homelab/power-framework/pull/574)):**
  `packaging/systemd/powerd.service` previously declared `After=default.target`
  alongside `WantedBy=default.target`. Together with `power-knowledge.service`
  (`After=powerd.service`, `WantedBy=default.target`), systemd hit an ordering
  cycle and deleted `power-knowledge.service/start` on boot, leaving
  `knowledge.sock` missing and `knowledge_sidecar.degraded = true`. Removing
  `After=default.target` eliminates the cycle, and `RuntimeDirectoryPreserve=yes`
  ensures restarting `powerd.service` preserves `%t/power/knowledge.sock`.
  Protected by a regression test in `tests/test_release_contract.py`.
- **CI `pip-audit` temporary waivers ([#573](https://github.com/weby-homelab/power-framework/pull/573), [#574](https://github.com/weby-homelab/power-framework/pull/574)):**
  Temporarily ignores unpatched `pillow==13.0.0` (`CVE-2026-137940`, tracked in
  [#572](https://github.com/weby-homelab/power-framework/issues/572)) and
  `bleach==6.4.0` (`GHSA-g75f-g53v-794x`, tracked in
  [#575](https://github.com/weby-homelab/power-framework/issues/575)).

## Testing & Performance

- **Lean Testing v2.0 pilot ([#576](https://github.com/weby-homelab/power-framework/pull/576)):**
  - Added `.agents/testing-profile.yaml` and updated `.agents/AGENTS.md` with
    tiered verification (`T1–T4` dev loop, `tach check --exact`, conservative
    `T6` fallback).
  - Isolated non-`real_neural` pytest runs from host `HF_HUB_CACHE`/`HF_HOME`
    and LLM API keys in `tests/conftest.py`.
  - Removed redundant `tach` pytest plugin scanning via `-p no:tach` in
    `pyproject.toml` `addopts` (retaining explicit `tach check --exact`),
    deduplicated single-version CI steps onto Python `3.13`, and boundedly
    parallelized `benchmarks/power35/scripts/run_continuity_benchmark.py`.
  - Closed mutation audit gap `M8` in `crates/power-ledger/tests/golden_parity.rs`
    verifying `import_batch` rejects `prev_event_hash` gaps even with valid
    `event_hash`.

## Docs

- **README & docs alignment ([#571](https://github.com/weby-homelab/power-framework/pull/571)):**
  Aligned `README.md`, `README.ua.md`, and linked documentation with the
  `v3.8.x` contract.

## Installation and compatibility

The `core-cli-mcp-v1` profile retains the Linux x86_64 Rust archive, Python
wheel and sdist, `power-knowledge` sidecar packages, hash-pinned dependency
lock, SPDX SBOM, upgrade matrix, and GitHub provenance attestations. Verify
downloaded artifacts against the release `SHA256SUMS` before installing them,
and follow the [Linux quick start](quick-start-linux.md) for the version-pinned
install path.
