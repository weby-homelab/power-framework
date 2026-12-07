# Universal AI Agent Deployment Guide (POWER `v3.8.1`)

This self-contained runbook lets any autonomous AI agent or human operator deploy, connect, and verify the **POWER `v3.8.1` Hybrid Rust + Python Control Plane** on Linux (Python 3.13–3.14, systemd user/system or standalone).

The `v3.8.1` download examples apply only after that release is published.

> **Zero-trust reminder:** Never print, log, or embed capability tokens (`~/.config/power/capability.token`) or `/home/*/.env` secrets into vault notes, MCP transcripts, or Git commits.

---

## 1. Architecture Overview (`v3.8.1`)

```text
  [AI Agents: Antigravity / OpenCode / Claude Code / Codex / Gemini / Cursor]
         │
         ├─► stdio ──► `power --socket $SOCK mcp-proxy` (<15 ms Rust bridge)
         └─► HTTP  ──► `POST http://127.0.0.1:7420/mcp` (MCP 2026-07-28, 7 intent tools)
                             │
                             ▼
                  ┌──────────────────────┐     0600 UDS (SO_PEERCRED)
                  │   powerd (Rust)      │◄───────────────────────────┐
                  │  Single-Writer WAL   │                            │
                  │  power-ledger        │     Optional Sidecar       │
                  │  power-broker        │◄────────────────────┐      │
                  └──────────┬───────────┘                     │      │
                             │                          ┌──────┴──────┴───────┐
                Loopback HTTP / WS :7420                │ python -m           │
                             │                          │   power_knowledge   │
                             ▼                          │ (FTS5 + SPI + 0o400)│
                  ┌──────────────────────┐              └──────────┬──────────┘
                  │ Thin Static Web SPA  │                         │
                  │ (`web/` or Docker)   │             External OpenAI-compatible
                  │ zero SQLite/vault rw │             /v1/embeddings & /v1/rerank
                  └──────────────────────┘
```

- **`powerd` (Rust daemon):** Sole writer to the SQLite WAL event ledger (`ledger.db`). Enforces `0600` UDS `SO_PEERCRED` UID checks, loopback HTTP/WebSocket bearer authentication, W3C `trace_id` propagation, and Linux Landlock (`CompatLevel::BestEffort`, targeting ABI v5 FS / v4 TCP) + `setrlimit` + SSRF sandbox execution.
- **`power` (Rust CLI):** `<15 ms` native client (`status`, `ledger`, `exec`, `search`, and synchronous `mcp-proxy`; index/sync, audit, and `heal_plan` operations run via `powerd` UDS or MCP `knowledge_query` / `vault_audit`).
- **`power-knowledge` (Optional Python sidecar):** Isolated UDS worker (`knowledge.sock`) for incremental FTS5 caching (`$XDG_CACHE_HOME/power/<sha256-16>/index.db`), external OpenAI-compatible `/v1/embeddings` + `/v1/rerank` SPI, and deterministic `0o400` read-only vault views (`POWER_STATUS.md`, `POWER Control.base`). If stopped, `powerd` degrades gracefully without failing ledger or broker calls.
- **`web/` (Optional static Web Cockpit):** Zero-vault-mount SPA + `/healthz` + same-origin proxy (`POWERD_API_URL`); HTTP `/api/v1/exec` is hard-locked to `"readonly"` (`"workspace_write"` returns HTTP `403`).

---

## 2. Step 1 — Download & Cryptographically Verify `v3.8.1` Assets

```bash
set -euo pipefail
VERSION="3.8.1"
TAG="v${VERSION}"
STAGE="${HOME}/.cache/power-release-${VERSION}"
mkdir -p "$STAGE"

gh release download "$TAG" --repo weby-homelab/power-framework \
  --pattern "power-${TAG}-linux-x86_64.tar.gz" \
  --pattern "power_framework-${VERSION}-py3-none-any.whl" \
  --pattern "power_knowledge-${VERSION}-py3-none-any.whl" \
  --pattern "power-native-requirements.txt" \
  --pattern "SHA256SUMS" \
  --dir "$STAGE"

# Verify checksums for downloaded files
(cd "$STAGE" && grep -E " (power-${TAG}-linux-x86_64\.tar\.gz|power_framework-${VERSION}-py3-none-any\.whl|power_knowledge-${VERSION}-py3-none-any\.whl|power-native-requirements\.txt)$" SHA256SUMS | sha256sum --check --strict -)

# Optional: verify GitHub SLSA build-provenance attestations
gh attestation verify "${STAGE}/power-${TAG}-linux-x86_64.tar.gz" --repo weby-homelab/power-framework
```

*(Linux archives ship statically linked `musl` binaries with no system `glibc` dependency; on ARM64 hosts substitute `linux-aarch64` for `linux-x86_64`. If building from source instead of release assets: `cargo build --release --locked -p powerd -p power-cli` using Rust >= 1.90, keeping `CARGO_BUILD_JOBS=4` on 8-thread hosts.)*

---

## 3. Step 2 — Install & Start `powerd` (Single-Writer Daemon)

### 3.1 Install Rust binaries and generate a capability token

```bash
set -euo pipefail
mkdir -p "${HOME}/.local/bin" "${HOME}/.local/state/power" "${HOME}/.config/power" "${XDG_RUNTIME_DIR:-/tmp}/power"
chmod 0700 "${HOME}/.config/power" "${XDG_RUNTIME_DIR:-/tmp}/power"

tar -xzf "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64.tar.gz" -C "${HOME}/.cache/power-release-3.8.1"
install -m 0755 "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64/powerd" "${HOME}/.local/bin/powerd"
install -m 0755 "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64/power" "${HOME}/.local/bin/power"

# Create a non-echoed 256-bit capability token file with mode 0600
if [[ ! -f "${HOME}/.config/power/capability.token" ]]; then
  (umask 0177 && python3 -c 'import secrets; print(secrets.token_hex(32))' > "${HOME}/.config/power/capability.token")
fi
chmod 0600 "${HOME}/.config/power/capability.token"
```

### 3.2 Run `powerd` directly (or via `systemd --user`)

Disable shell tracing before using this example. The token is passed in the
daemon environment, not its argument list; restrict access to the service account.

```bash
export VAULT_ROOT="${HOME}/brain"   # Set to your canonical workspace/vault root
export POWERD_SOCK="${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"
export LEDGER_DB="${HOME}/.local/state/power/ledger.db"
export KNOWLEDGE_SOCK="${XDG_RUNTIME_DIR:-/tmp}/power/knowledge.sock"

POWERD_CAPABILITY_TOKEN="$(<"${HOME}/.config/power/capability.token")" \
"${HOME}/.local/bin/powerd" \
  --ledger-db "$LEDGER_DB" \
  --socket "$POWERD_SOCK" \
  --http-bind "127.0.0.1:7420" \
  --workspace-root "$VAULT_ROOT" \
  --knowledge-socket "$KNOWLEDGE_SOCK"
```

> **Note:** `--knowledge-socket` is optional. Omit it (or start without the sidecar running) if you only need ledger, broker, and MCP control-plane operations; `powerd` will report `knowledge_sidecar.degraded = true` gracefully.
> For `systemd`, copy `power-v3.8.1-linux-x86_64/powerd.service` (or [packaging/systemd/powerd.service](https://github.com/weby-homelab/power-framework/blob/v3.8.1/packaging/systemd/powerd.service)) to `~/.config/systemd/user/powerd.service`, adjust paths/token `EnvironmentFile`, and run `systemctl --user enable --now powerd`.
> To keep `powerd.service` and `power-knowledge.service` running after logout,
> ask the host administrator to enable lingering: `loginctl enable-linger "$USER"`.

---

## 4. Step 3 — Connect ANY AI Agent (MCP Templates)

### Option A — Universal Stdio MCP via Fast Rust `power mcp-proxy` (Recommended)

Works with **Antigravity, OpenCode, Claude Code, Codex, Gemini CLI, Cursor, Windsurf**:

Back up the existing `~/.gemini/config/mcp_config.json` or `opencode.jsonc`
before editing; merge only the new server entry into its existing JSON/JSONC.
Do not overwrite unrelated entries. Use the actual client schema: this generic
example is not a replacement for the OpenCode configuration.

```json
{
  "mcpServers": {
    "power": {
      "command": "/home/YOUR_USER/.local/bin/power",
      "args": ["--socket", "/run/user/1000/power/powerd.sock", "mcp-proxy"]
    }
  }
}
```

- Authenticates cleanly via Linux kernel `SO_PEERCRED` over the `0600` UDS socket (no bearer token needed in client config).
- Startup overhead is `<15 ms`.
- **Note:** `power mcp-proxy` connects strictly over UDS (`--socket`).

### Option B — Native MCP `2026-07-28` Streamable HTTP

For HTTP-capable agents connecting directly to `powerd`:

- **Endpoint:** `POST http://127.0.0.1:7420/mcp` (`GET /mcp` returns `405 Method Not Allowed` per MCP `2026-07-28`).
- **Required headers:**
  - `Authorization: Bearer <token from ~/.config/power/capability.token>`
  - `Origin: http://127.0.0.1` *(any loopback origin; non-loopback returns `403`)*
  - `MCP-Protocol-Version: 2026-07-28`
  - `Mcp-Method: <json-rpc-method>` *(must match JSON-RPC `"method"`, e.g. `initialize`, `tools/list`, `tools/call`)*
  - `Content-Type: application/json`

**Available 7 compact operations:**
`system_health`, `knowledge_query`, `ledger_append`, `ledger_verify`, `task_transition`, `broker_exec`, `vault_audit`.

## 5. Step 4 — Deploy Optional `power-knowledge` Sidecar & External SPI

Install `power-knowledge` into an isolated virtual environment (letting `pip` resolve `pydantic`, `pyyaml`, `pathspec`, and `httpx`, since `power-native-requirements.txt` does not ship `httpx`):

```bash
python3 -m venv "${HOME}/.local/share/power/knowledge-venv"
"${HOME}/.local/share/power/knowledge-venv/bin/pip" install \
  "${HOME}/.cache/power-release-3.8.1/power_knowledge-3.8.1-py3-none-any.whl"
# Or from a local source checkout:
# "${HOME}/.local/share/power/knowledge-venv/bin/pip" install ./python/power-knowledge
```

Run the sidecar connected to `powerd`:

```bash
export POWER_EMBED_NUM_THREADS=4                # Keep <=50% CPU cores (e.g. 4 on 8-thread CPU)
export POWER_EMBED_BASE_URL="http://127.0.0.1:8000"   # Optional OpenAI-compatible /v1/embeddings
export POWER_RERANK_BASE_URL="http://127.0.0.1:8001"  # Optional OpenAI-compatible /v1/rerank
export POWER_EMBED_MODEL="Qwen/Qwen3-Embedding-0.6B"
export POWER_RERANK_MODEL="Qwen/Qwen3-Reranker-0.6B"
export POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1     # Required ONLY for local loopback SPI servers

"${HOME}/.local/share/power/knowledge-venv/bin/python" -m power_knowledge \
  --socket "${XDG_RUNTIME_DIR:-/tmp}/power/knowledge.sock" \
  --allowed-root "$VAULT_ROOT" \
  --powerd-socket "${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"
```

- **Lexical-only mode:** omit `POWER_EMBED_BASE_URL` / `POWER_RERANK_BASE_URL` — FTS5 search (`mode="lexical"`), OKF/ROT audits, `heal_plan`, and `0o400` read-only projections (`POWER_STATUS.md`, `POWER Control.base`) still work without any model server.
- **SSRF protection:** non-loopback `https://` SPI URLs are validated; loopback SPI endpoints are rejected fail-closed unless `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` is explicitly set.
- **First indexing:** with both services running, call MCP `knowledge_query` with
  `{"action":"sync","vault_root":"/absolute/path/to/vault"}`. This invokes
  `knowledge.sync`. Search for a known term in an existing note using
  `power --socket "$POWERD_SOCK" search --vault "$VAULT_ROOT" --mode lexical <known-term>`
  and verify a nonzero result. An empty vault has no hits until it contains
  indexable notes; do not claim indexing success from an empty search.

---

## 6. Step 5 — Optional Thin Static Web Cockpit (`web/`)

### Directly from `powerd` (no Docker required)

Pass `--web-dir /path/to/repo/web` to `powerd`, then open `http://127.0.0.1:7420/`.

### Via Docker Compose (`deploy/web/compose.yaml`, zero vault/SQLite mounts)

The `core-cli-mcp-v1` release profile does **not** publish a prebuilt `ghcr.io` container image; Docker Compose builds the `power-web` image locally from `web/` and the staged release wheel (`--build`).

1. Determine the Docker bridge gateway IP (`docker0`, usually `172.17.0.1`) and start `powerd` bound to it:
   ```bash
   DOCKER_GW="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')"
   POWERD_CAPABILITY_TOKEN="$(<"${HOME}/.config/power/capability.token")" \
   powerd --ledger-db "$LEDGER_DB" --socket "$POWERD_SOCK" \
     --http-bind "${DOCKER_GW}:7420" --allow-non-loopback \
     --workspace-root "$VAULT_ROOT"
   ```
2. Stage the release wheel under `release/`, then build and launch `power-web` bound strictly to `127.0.0.1:8080`:
   ```bash
   cp "${HOME}/.cache/power-release-3.8.1/power_framework-3.8.1-py3-none-any.whl" release/
   POWER_WHEEL_FILE="power_framework-3.8.1-py3-none-any.whl" \
   POWERD_API_URL="http://host.docker.internal:7420" \
   POWER_WEB_UID="$(id -u)" POWER_WEB_GID="$(id -g)" \
   docker compose -f deploy/web/compose.yaml up -d --build
   ```

---

## 7. Step 6 — Automated Post-Deploy Verification Script

Agents should run this verification gate immediately after deployment (without printing the capability token):

```bash
set -euo pipefail
export VAULT_ROOT="${VAULT_ROOT:-${HOME}/brain}"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"

# 1. Verify UDS socket is strictly 0600 and CLI status succeeds
test "$(stat -c '%a' "$SOCK")" = "600"
"${HOME}/.local/bin/power" --socket "$SOCK" --json status | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'

# 2–4. Read the token in process memory, never in a command-line argument.
python3 - <<'PY'
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

token = (Path.home() / ".config/power/capability.token").read_text().strip()
headers = {"Authorization": "Bearer " + token}
base = "http://127.0.0.1:7420"
with urllib.request.urlopen(urllib.request.Request(base + "/api/v1/health", headers=headers)) as response:
    if "trace_id" not in json.load(response):
        raise SystemExit("health response lacks trace_id")
mcp_headers = headers | {"Origin": "http://127.0.0.1", "MCP-Protocol-Version": "2026-07-28",
                         "Mcp-Method": "tools/list", "Content-Type": "application/json"}
request = urllib.request.Request(base + "/mcp", headers=mcp_headers, method="POST",
    data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode())
with urllib.request.urlopen(request) as response:
    tools = {item["name"] for item in json.load(response)["result"]["tools"]}
if tools != {"system_health", "knowledge_query", "ledger_append", "ledger_verify",
             "task_transition", "broker_exec", "vault_audit"}:
    raise SystemExit("unexpected MCP tool inventory")
request = urllib.request.Request(base + "/api/v1/exec", method="POST",
    headers=headers | {"Content-Type": "application/json"},
    data=json.dumps({"capability_profile": "workspace_write", "command": "/usr/bin/env",
                     "args": [], "working_dir": os.environ["VAULT_ROOT"],
                     "actor": "agent:verify"}).encode())
try:
    urllib.request.urlopen(request).close()
except urllib.error.HTTPError as error:
    if error.code != 403:
        raise
else:
    raise SystemExit("workspace_write was not rejected with HTTP 403")
PY
echo "POWER v3.8.1 DEPLOYMENT VERIFIED"
```

---

## 8. Troubleshooting & Safe Rollback

| Symptom | Root Cause | Resolution |
|---|---|---|
| UDS client drops immediately | Peer UID != `powerd` UID (`SO_PEERCRED`) or socket permissions changed | Run client as the same OS user owning `powerd`; verify socket is `0600` inside `0700` dir. |
| `POST /mcp` returns `400` / `401` / `403` / `405` | Missing/invalid `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method`, Bearer token, non-loopback `Origin`, or using `GET /mcp` | Send `POST` with exact `2026-07-28` headers and loopback `Origin`. |
| `knowledge_sidecar.degraded: true` | `power-knowledge` not started or `--knowledge-socket` mismatched | Start `python -m power_knowledge --socket ...` matching `powerd --knowledge-socket`. Ledger & broker continue working normally. |
| `HTTP 403` on `/api/v1/exec` | `workspace_write` requested over HTTP | By design (`ADR-0009`): HTTP permits only `"readonly"`; use UDS (`power --socket ... exec` or `mcp-proxy`). |
| Docker `power-web` returns `502` | `powerd` bound only to `127.0.0.1` instead of bridge gateway | Bind `powerd` to `${DOCKER_GW}:7420` with `--allow-non-loopback` and pass `POWERD_API_URL=http://host.docker.internal:7420`. |

**Rollback to `v3.7.17`:** Stop `powerd` and `power-knowledge`; `ledger.db` never alters raw Markdown vault notes (only derived `0o400` `POWER_STATUS.md` and `POWER Control.base`), so your Markdown vault remains clean for legacy `v3.7.17` wheels.
