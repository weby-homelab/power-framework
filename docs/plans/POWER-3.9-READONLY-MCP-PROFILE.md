# Proposed: server-enforced read-only native MCP profile (3.9)

Status: **PROPOSED — not shipped by this change**. This document records the
design and verification gates. The Rust implementation was not retained because
the local toolchain has no C compiler (`cc`); `cargo check` failed while building
build dependencies, so no Rust claim here is verified.

## Problem

The native seven-tool MCP dispatcher mixes reading and mutation:

- `knowledge_query` accepts `action: query | sync`;
- `vault_audit` accepts `action: audit | heal_plan` and `apply`;
- `task_transition` accepts `status | advance | resolve`;
- `broker_exec` and `ledger_append` mutate state and write an audit event.

Client-side permissions are not a security boundary. `SO_PEERCRED` and bearer
tokens identify a process or token holder, not an approving human. Issue #550
covers independent out-of-band human approval and remains separate.

## Proposed design

1. Keep the existing operator UDS and its exact seven-tool catalog unchanged.
2. Add an opt-in second UDS (`powerd --readonly-socket PATH`, `0600`, same UID
   check) served by a dispatcher with a restricted catalog:
   `system_health`, `ledger_verify`, and a read-only `vault_lint` that accepts
   only `action: audit` and forces `apply: false`.
3. Enforce the allowlist in the backend as well as `tools/list`: a direct
   `tools/call` for any hidden tool or write action must fail before reaching
   the ledger, broker, or knowledge writer.
4. On that socket, accept only read-only raw UDS methods (`status`,
   `ledger.verify`, `ledger.state`, `ledger.replay`, and `mcp`). Reject
   `ledger.append`, `exec`, `sync`, `audit` with apply, `heal_plan`, and unknown
   methods before dispatch.
5. Do not expose a new HTTP listener in the first rollout. A second UDS under
   the same UID does not isolate a process that can open the operator socket;
   OS-level process isolation is needed for that guarantee.
6. Reuse one operation registry for discovery and authorization. Tool
   annotations remain advisory and are never used for authorization.

## Verification gates (required before merge)

- `cargo test -p power-mcp`, `cargo test -p powerd --test daemon_integration`,
  and `cargo test -p power-cli --test cli_proxy` pass on a host with a working
  C toolchain.
- Exact catalog tests are profile-aware: the operator socket keeps 7/5, and
  the readonly socket exposes only the approved catalog.
- Direct `tools/call` attempts for every hidden tool and write action fail with
  no vault, ledger, index, or task-state side effects.
- Raw UDS denial is verified for every mutating method.
- `tests/test_doc_drift.py`, `tests/e2e/test_full_control_plane_e2e.py`, and the
  CI HTTP smoke keep the existing contract intact.
- EN/UA deployment guides and both runtime-contract copies are updated together.
- Rollout uses release binaries and a separate, explicitly configured client
  entry. No agent receives write-capable tools through the readonly profile.

## Relationship to this change

The Python transition MCP now has a server-enforced `readonly` policy profile in
OpenCode configuration and a wire-level strict `approved` check in code. Those
changes reduce risk on S-Book but do not satisfy this native profile gate.
Issue #550 remains open and is not closed by this document.
