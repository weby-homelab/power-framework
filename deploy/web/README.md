# POWER Web UI container

This container serves the thin static SPA from `web/` (or can be served directly
via `powerd --web-dir web` on host loopback) without mounting any host vault
directories (`:/brain`) or SQLite caches (`power-web-cache`).

All state queries, event streams (`/ws/events`), knowledge search requests, and
sandboxed diagnostics flow exclusively over authenticated HTTP/WebSocket calls to
the host `powerd` daemon using a capability bearer token and strict loopback
`Origin` validation.

First download and verify the `v3.8.4` release wheel as shown in
[Universal AI Agent Deployment Guide — Step 1](https://github.com/weby-homelab/power-framework/blob/main/docs/guides/agent-deployment.md#2-step-1--download--cryptographically-verify-v384-assets),
then stage it under `release/` and start the container:

```bash
cp "${HOME}/.cache/power-release-3.8.4/power_framework-3.8.4-py3-none-any.whl" release/
POWER_WHEEL_FILE="power_framework-3.8.4-py3-none-any.whl" \
POWERD_API_URL=http://host.docker.internal:7420 \
POWER_WEB_UID="$(id -u)" POWER_WEB_GID="$(id -g)" \
docker compose -f deploy/web/compose.yaml up -d --build
```

When using default bridge networking, `host.docker.internal` resolves via
`host-gateway` so `power-web` proxies `/api/*` and `/mcp` to `powerd` listening
on the host Docker bridge gateway (e.g. `172.17.0.1:7420` with
`--allow-non-loopback`), while keeping `power-web` published strictly on
`127.0.0.1:8080`.

The Dockerfile retains pinned release wheel and hash-verified runtime
constraints checks under `release/` while publishing static assets from `/app/web`
on `127.0.0.1:8080`. The container runs no MCP server, holds no SQLite WAL files,
and never writes directly to Obsidian Markdown notes.
