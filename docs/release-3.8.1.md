# P.O.W.E.R. Framework v3.8.1

This patch aligns the bundled agent skills with the native `v3.8.x` control plane.

## Fixed

- Document the seven native MCP tools and five Rust `power` CLI subcommands.
- Reject missing or invalid vault arguments in the skill index generator instead of
  falling back to another directory.
- Check bundled skill documentation for interface drift and clarify first-time
  indexing, persistent user services, and safe MCP configuration updates.

## Security and human approval

HTTP `/api/v1/exec` enforces the `readonly` profile and rejects write profiles
with HTTP 403. Local UDS MCP uses a `0600` socket and `SO_PEERCRED`; it trusts
the local user process and does **not** independently authenticate a human
approver for `broker_exec`, `vault_audit`, or `task_transition`. A resolve token
does not prove independent human approval. Streamable HTTP MCP is a separate
authenticated surface and must not be assumed to inherit the REST exec
restriction. Limit access to trusted clients and use an independent operational
approval process. Out-of-band human approval is planned for
[v3.9.0](https://github.com/weby-homelab/power-framework/issues/550).

## Installation and compatibility

The `core-cli-mcp-v1` profile retains the Linux x86_64 Rust archive, Python wheel,
knowledge sidecar packages, checksums, and SBOM. It does not publish a prebuilt
Web container. The Linux binary is not advertised as statically linked. Verify
downloaded artifacts against the release `SHA256SUMS` before installing them.

Existing deployments should back up their configuration and vault, update the
daemon, CLI, knowledge sidecar and skills together, and verify service health
and search coverage before relying on the updated installation.
