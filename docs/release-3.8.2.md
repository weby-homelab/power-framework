# P.O.W.E.R. Framework v3.8.2

This patch release ships MCP stdio handshake fixes, bilingual EN/UA user documentation, and `README.md` / `README.ua.md` contract alignment on top of `v3.8.1`.

## Fixed

- **MCP `stdio` & HTTP handshake (`#552`):** negotiate `protocolVersion` dynamically and suppress replies to JSON-RPC notifications in `power mcp-proxy`, while pinning HTTP `initialize` `protocolVersion` to `2026-07-28`.
- **README drift & accuracy (`README.md`, `README.ua.md`):** align release versions, clarify `power` Rust vs transition Python CLI binary collision, describe `plugins/power-plugin-mcpfs/` accurately as a detached UDS diagnostic/client plugin without a FUSE3 mount adapter, align CI/development commands (`cargo fmt`, `pip-audit`, `benchmarks/power35/` Ruff target), and update the hierarchical index protocol for `v3.8.x`.

## Added

- **Bilingual User Manual (`#551`):** added day-to-day user manuals in English ([`docs/guides/user-manual.md`](guides/user-manual.md)) and Ukrainian ([`docs/guides/user-manual.ua.md`](guides/user-manual.ua.md)).

## Installation and compatibility

The `core-cli-mcp-v1` profile retains the Linux x86_64 Rust archive, Python wheel and sdist, `power-knowledge` sidecar packages, hash-pinned dependency lock, SPDX SBOM, upgrade matrix, and GitHub provenance attestations. It does not publish a prebuilt Web container. Verify downloaded artifacts against the release `SHA256SUMS` before installing them.

For the MCP local UDS vs HTTP security and human-approval boundary, see [v3.8.1 release notes](release-3.8.1.md#security-and-human-approval); independent out-of-band human approval remains planned for [v3.9.0](https://github.com/weby-homelab/power-framework/issues/550).
