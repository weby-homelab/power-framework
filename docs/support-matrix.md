# P.O.W.E.R. platform support matrix

This matrix is the operational boundary for the `v3.8.4` release contract (`core-cli-mcp-v1`). It
separates automated lifecycle coverage from model-backed, physical-host, GPU,
and retrieval-quality evidence. A green CI job does not certify a different
host, provider, corpus, or performance envelope.

## Current support boundary

| Platform / environment | Tested now | Conditional | Not certified by this matrix |
| --- | --- | --- | --- |
| Linux, Python 3.13–3.14 & Rust 1.90+ | Ubuntu CI runs Rust (`fmt`, `clippy`, `test`), Python test suite, Ruff, MyPy, `tach`, documentation and release-contract gates; package smoke runs wheel/sdist outside the checkout. | Dense, reranked, and provider-backed workflows require a local model cache or external OpenAI-compatible HTTP SPI endpoint and an actually bound provider. | Host-independent latency, GPU benefit, ANN recall, and reranker quality beyond the published release receipts. |
| POWER MCPFS Bridge (optional plugin) | Detached optional plugin (`plugins/power-plugin-mcpfs/`) tested in CI via UDS `SO_PEERCRED` delegation to `powerd` (no FUSE3 mount adapter); core FUSE3 wrapper and `tests/mcpfs/` were retired in `v3.8.0`. | Opt-in only (`disabled` by default); delegates `powerd` diagnostics over authenticated UDS instead of in-process monolith handlers. | Historical live `openai/mcpfs@48b359f59fb5` benchmark in `docs/mcpfs/evidence/benchmark_results.json` precedes `v3.8.0` extraction; interactive OAuth, sampling, prompts, and elicitation remain unsupported upstream. |
| macOS | Deferred indefinitely for `v3.8.4`; no macOS CI or release upgrade evidence is claimed. | No scheduled release target. A future proposal requires a named runner, owner, and fresh receipts. | All macOS compatibility, performance, GPU, dense real-vault, and reranker claims. |
| Hosted Windows CI | Deferred indefinitely for `v3.8.4`; no Windows CI or release upgrade evidence is claimed. | No scheduled release target. A future proposal requires a named runner, owner, and fresh receipts. | All hosted Windows lifecycle, provider, performance, GPU, dense real-vault, and quality claims. |
| Physical Windows 11 25H2 | Deferred indefinitely for `v3.8.4`; the installation guide is informational and is not a release certification. | No scheduled release target. A future proposal requires exact host and artifact receipts. | Physical Windows compatibility, GPU performance, CUDA availability, and latency claims. |

## Official deployment profiles

| Profile | Required runtime | Docker requirement | Canonical-vault contract | Supported scope |
| --- | --- | --- | --- | --- |
| **A — headless / agent server** | Native Rust `powerd` (`powerd.sock`, `SO_PEERCRED`), `power` CLI with `power mcp-proxy` (or HTTP MCP `2026-07-28`), `power-knowledge` sidecar (required for native lexical/hybrid search), and/or transition `power-framework[mcp]` (`power-mcp` stdio) with host-side POWER Skill and one canonical vault. | None. Docker and Web UI are not prerequisites. | `powerd` owns the canonical SQLite WAL ledger; sidecar/transition tools operate on the same configured vault boundary. Web container is absent. | Complete POWER installation for configured local MCP and lexical search (native `powerd` search routes require a running `power-knowledge` sidecar; without it they return degraded empty hits, whereas transition `power-framework[mcp]` runs FTS directly). Semantic/reranked search remains conditional on explicit model/SPI provider evidence. |
| **B — full human + agent server** | Everything in Profile A plus one separately built thin static SPA container `power-web` from `deploy/web/` (`v3.7.15`–`v3.8.4` `core-cli-mcp-v1` releases do not publish a prebuilt Web image; source lives in `web/` and `deploy/web/`). | Required only for the Web UI. | Zero host vault (`:/brain`) or SQLite bind-mounts. The container serves static assets + `/healthz` and same-origin proxies `/api/*` and `/mcp` to host `powerd` (`POWERD_API_URL=http://host.docker.internal:7420`). | Authenticated non-root Web UI on host loopback `127.0.0.1:8080`; HTTP `POST /api/v1/exec` is hard-locked to `readonly` (`403` for `workspace_write`). Web MCP services are absent. |

Profile B deployments keep `powerd` ledger writes serialized inside host
`powerd` with no container-local SQLite WAL or vault bind-mount (if the
transition `power-mcp` server is also enabled, its approved vault note writes
go through `ApplicationService`, not through the `powerd` ledger actor). Remote
Web access requires an authenticated reverse proxy, Tailscale, or an equivalent
trusted access layer.

## Evidence rules for agents

- Treat `tested` as lifecycle coverage only. It proves the named command path on
  the named runner and Python version.
- Treat `conditional` as a precondition, not as a successful runtime claim.
  Check `power doctor --json` and require active provider readback before dense
  work.
- Treat `unsupported` or missing evidence as a stop condition. Do not silently
  fall back from an explicitly requested GPU provider to CPU.
- For a real vault, require an immutable generation, complete coverage, a
  content-free retrieval receipt, cold/warm/process/MCP controls, and resource
  attribution before making latency or ranking claims.

## Source of truth

The executable checks live in [CI](https://github.com/weby-homelab/power-framework/blob/main/.github/workflows/ci.yml), the release
workflow is [release.yml](https://github.com/weby-homelab/power-framework/blob/main/.github/workflows/release.yml). Windows procedures remain
outside the supported-platform boundary for `v3.8.4` and have no scheduled
release target.
Architecture decisions, current status, and release boundaries live in
[ADR-0009](adr/0009-hybrid-rust-powerd-control-plane.md),
[`release-3.8.4.md`](release-3.8.4.md), and [`plans/STATUS.md`](plans/STATUS.md).
