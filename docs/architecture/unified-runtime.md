# P.O.W.E.R. Unified Architecture & Runtime Model

## 1. Executive Architecture Summary

P.O.W.E.R. is a single-repository, single-version, local-first control plane for
verifiable AI-assisted software engineering and Linux operations, with an integrated
structured knowledge substrate (Second Brain). See
[ADR-0007](../adr/0007-power-3.8-north-star-control-plane-architecture.md).
The Web UI introduced in the 3.7.8 release remains physically integrated into the
`power-framework` repository and Python distribution as `power_framework.web`;
the current stable maintenance boundary is `release/3.7` (v3.7.13), while active
mainline development targets POWER 3.8.

```text
                           P.O.W.E.R. (ADR-0009 Topology)
                   one repo / single-writer daemon `powerd`
                                    |
          +-------------------------+-------------------------+
          |                         |                         |
          v                         v                         v
   Native Rust CLI           Optional Python           Thin Web SPA Container
   `power` (<15ms)           `power-knowledge`          `web/` + `server.py`
   `power mcp-proxy`         UDS JSON-RPC 2.0          (Zero Vault/SQLite Mounts)
          |                         |                         |
          +------------+------------+-------------------------+
                       | (SO_PEERCRED UDS / Loopback HTTP+WS)
                       v
                    `powerd`
          +------------+------------+
          |            |            |
          v            v            v
   power-ledger   power-broker   power-mcp
   (SQLite WAL)   (Landlock)     (2026-07-28)
```

## 2. Canonical Invariants

1. **Canonical Repository:** `weby-homelab/power-framework`
2. **Canonical Package:** `power-framework`
3. **Canonical Truth:** Human-owned Markdown vault, Git history, and `.power` durable state.
4. **Business Boundary:** `power_framework.core.application.ApplicationService` is the sole entry point for mutations and reads across CLI, MCP, and Web.
5. **Canonical Native Linux Runtime:**
   - Managed venv at `~/.local/share/power/venv`
   - Canonical binaries: `~/.local/bin/power` and `~/.local/bin/power-mcp`
   - Canonical MCP transport: `stdio`
   - Canonical Skills: shipped host-side in the `power-framework` wheel/distribution.
6. **Web UI Presentation Adapter (Thin Static SPA — ADR-0009):**
   - Thin static SPA assets reside in `web/` and are either served directly by
     `powerd --web-dir web` or containerized via `deploy/web/Dockerfile`
   - Profile A runs headless host `powerd` (`SO_PEERCRED` UDS + MCP Streamable HTTP) +
     native `power` CLI (`mcp-proxy` stdio bridge)
   - Profile B adds the loopback Web UI (`127.0.0.1:8080`) talking strictly to `powerd`
     HTTP/WS endpoints with capability bearer auth and strict loopback `Origin`
   - Zero Docker bind-mounts to the host vault (`:/brain`) or SQLite caches (`power-web-cache`),
     eliminating SQLite WAL cross-container corruption risk.
7. **Docker Role:**
   - Thin static Web UI only (no SQLite, no host vault mount, no MCP server)
   - Non-root user, read-only root filesystem, dropped Linux capabilities (`cap_drop: [ALL]`)
   - Remote access only through an authenticated reverse proxy or Tailscale.
     - Rebuildable Web/search/model cache is mounted separately from canonical
       `/brain`.
8. **INFRA-1 constrained execution:**
   - optional `power-infra-broker` service, never auto-enabled;
   - Unix-domain socket with OS peer credentials, no TCP/HTTP broker;
   - typed identifier requests only, operator-owned profile/credential policy;
   - direct agent SSH, arbitrary remote shell, password auth, and private-key
     access remain denied;
   - receiver-side writes are restricted to forced non-root `rrsync` staging.

## 3. Official deployment profiles

### Profile A — headless / agent server

Profile A runs headless host `powerd` (`SO_PEERCRED` UDS + MCP `2026-07-28` Streamable HTTP) alongside the native `power` CLI (`power mcp-proxy` for legacy stdio clients) and optional `power-knowledge` sidecar, with zero Docker containers:

```text
one host `powerd` daemon (SQLite WAL ledger + Landlock broker)
`power` CLI & `power mcp-proxy` (<15ms native startup)
optional `power-knowledge` UDS sidecar (XDG_CACHE_HOME index.db)
Web UI containers: 0
```

Docker, reverse proxy, Web cache, and Web dependencies are not prerequisites.

### Profile B — full human + agent server

Start from a valid Profile A host daemon (`powerd`), then add the thin static Web UI container built from `deploy/web/Dockerfile` (`127.0.0.1:8080`, proxying same-origin `/api/*` and `/mcp` to `POWERD_API_URL` and exposing `/healthz`):

```text
Profile A (`powerd` on host)
+ one thin `power-web` static SPA container (`web/server.py`)
+ zero host vault (`:/brain`) or SQLite cache bind-mounts
Web MCP servers inside container: 0
```

The container serves only static assets and a same-origin API/MCP proxy to host `powerd`;
it does not require host vault filesystem permissions, carries no container-local SQLite WAL
or cache volume, and keeps all canonical writes serialized inside `powerd`.
