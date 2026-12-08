**ENG** | [УКР](user-manual.ua.md)

# P.O.W.E.R. User Manual (`v3.8.2`)

A practical guide to using **P.O.W.E.R.** every day — from the terminal, through AI coding agents, or via the optional Web Cockpit.

> Looking for step-by-step installation first? Follow the [Universal AI Agent Deployment Guide](agent-deployment.md).

---

## 1. What is P.O.W.E.R. (in 30 seconds)

**P.O.W.E.R.** is a local-first control plane for your Markdown knowledge base (vault) and AI-assisted work. Instead of letting every agent or script touch your files and database directly, everything goes through one reliable daemon:

1. **`powerd`** — the single-writer Rust background daemon. It owns the event ledger (`ledger.db`), runs sandboxed commands (`power-broker`), and speaks MCP (`2026-07-28`) over a private Unix socket and loopback HTTP.
2. **`power`** — the fast (`<15 ms`) Rust CLI client (`5` subcommands: `status`, `ledger`, `exec`, `search`, `mcp-proxy`).
3. **`power-knowledge`** *(optional Python sidecar)* — maintains an incremental SQLite FTS5 search index of your Markdown vault, checks OKF metadata & ROT issues, and optionally calls external OpenAI-compatible `/v1/embeddings` and `/v1/rerank` servers.
4. **Your Markdown vault + optional Web Cockpit** — plain `.md` files (such as `/brain` or Obsidian) remain yours; the optional static Web UI lets you inspect health and status in a browser without giving the browser direct write access to your files or SQLite.

---

## 2. How the pieces fit together

```text
  You (Terminal) ──► `power` CLI ────────────────────────┐
                                                         ▼ (0600 UDS, SO_PEERCRED)
  AI Agents      ──► `power mcp-proxy` (stdio) ────► `powerd` ──► `ledger.db` (WAL)
  (Antigravity,      or HTTP `POST :7420/mcp`            │
   OpenCode,                                             ├──► `power-broker` (Landlock)
   Claude, Codex,                                        │
   Gemini)                                               ▼ (UDS)
                                                `power-knowledge` ──► Markdown Vault
  Browser        ──► Web Cockpit (`web/` or Docker) ──► `powerd` HTTP :7420 (readonly exec)
```

---

## 3. First 5 minutes after install

Once `powerd` and `power-knowledge` are installed (see [Agent Deployment Guide](agent-deployment.md)), run these quick checks:

1. **Check that both services are running:**
   ```bash
   systemctl --user status powerd.service power-knowledge.service
   ```
   *(To keep them running after you log out of SSH/desktop, enable lingering once: `loginctl enable-linger "$USER"`.)*

2. **Verify health and version from the CLI:**
   ```bash
   export POWERD_SOCKET="${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"
   power status
   ```
   Look for `"status": "ok"`, `"version": "3.8.2"`, and `"degraded": false` under `knowledge_sidecar`.

3. **Run your first vault index sync:**
   On a fresh install, the search database is empty until the first sync runs. Ask your connected AI agent to call `knowledge_query` with `action: "sync"` and your `vault_root`, or trigger it via `power mcp-proxy`:
   ```bash
   printf '%s\n%s\n' \
     '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2026-07-28","capabilities":{},"clientInfo":{"name":"manual","version":"1"}}}' \
     '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"knowledge_query","arguments":{"action":"sync","vault_root":"/brain"}}}' \
     | power --socket "$POWERD_SOCKET" mcp-proxy
   ```

4. **Test a search:**
   ```bash
   power search --vault /brain --mode lexical --limit 5 "POWER"
   ```
   You should get non-zero matching hits with file paths, headings, and snippets.

---

## 4. Using the `power` CLI

All `power` subcommands talk to `powerd` over the `0600` Unix socket.

**Global flags (work before or after the subcommand):**
- `--socket <SOCKET>` — path to `powerd.sock` (optional if `POWERD_SOCKET` or `XDG_RUNTIME_DIR` is set)
- `--json` — print machine-readable JSON output
- `--trace-id <TRACE_ID>` — pass a 32-lowercase-hex W3C `trace_id`

### `power status`
Inspect `powerd`, the SQLite WAL ledger, and the `power-knowledge` sidecar:
```bash
power --json status
```

### `power search`
Search your Markdown vault via `powerd` -> `power-knowledge`:
```bash
power search --vault /brain --mode lexical --limit 10 "architecture"
```
- `--mode lexical` (default): uses local SQLite FTS5, requires no ML models or GPU.
- `--mode hybrid`: combines FTS5 + semantic embeddings when `power-knowledge` is configured with an external `/v1/embeddings` endpoint.

### `power ledger`
Append and verify tamper-evident events in the single-writer ledger (`append`, `verify`, `replay`, `state`):
```bash
# Append an observation event
power ledger append \
  --project my-project \
  --event-type observation.recorded \
  --actor user:alice \
  --payload '{"note":"verified backup"}' \
  --idempotency-key backup-2026-12-07

# Verify hash-chain integrity
power ledger verify --project my-project

# Replay historical events (from sequence 1) or read derived state
power ledger replay --project my-project --from-sequence 1
power ledger state --project my-project
```

### `power exec`
Run a command inside the `power-broker` Landlock + `setrlimit` sandbox:
```bash
power --json exec \
  --profile readonly \
  --actor user:alice \
  --working-dir /brain \
  /usr/bin/git -- status --short
```
- `--profile` defaults to `readonly`. Use `workspace_write` only when explicitly needed and approved.
- Pass command arguments after `--`.

### `power mcp-proxy`
Starts a synchronous `<15 ms` stdio-to-UDS MCP `2026-07-28` bridge for AI clients. You normally put this in your agent's MCP config rather than running it interactively.

---

## 5. Using P.O.W.E.R. with AI Agents

### Connect your agent (`stdio` via `power mcp-proxy`)
Supported clients include **Antigravity**, **OpenCode**, **Claude Code**, **Codex**, **Gemini CLI**, **Cursor**, and **Windsurf**.

Back up your client config (`~/.gemini/config/mcp_config.json`, `~/.config/opencode/opencode.jsonc`, etc.) and merge the `"power"` entry without overwriting unrelated servers:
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
*(In OpenCode's `opencode.jsonc`, use `"type": "local"` and `"command": ["/home/YOUR_USER/.local/bin/power", "--socket", "/run/user/1000/power/powerd.sock", "mcp-proxy"]`.)*

### What your agent can do (the 7 canonical MCP tools)

| MCP Tool | Purpose | Example request you can give your agent |
|---|---|---|
| `system_health` | Check `powerd`, ledger, broker, and sidecar status | *"Check POWER system health before starting."* |
| `knowledge_query` | Search (`lexical`/`hybrid`) or sync the vault index | *"Sync `/brain` and search for notes about backups."* |
| `vault_audit` | Check OKF frontmatter, ROT issues, or generate a heal plan | *"Audit `/brain` including ROT and show any missing frontmatter."* |
| `ledger_append` | Record a canonical event in `ledger.db` | *"Log this verified deployment in the `homelab` ledger."* |
| `ledger_verify` | Verify hash-chain integrity and replay project state | *"Verify the `homelab` ledger and show current state."* |
| `task_transition` | Check status, request approval (`advance`), or resolve (`approve`/`reject`) | *"Advance task `rel-381` and wait for my approval."* |
| `broker_exec` | Run an allowlisted command inside the Landlock sandbox | *"Run `git status` in `/brain` via the readonly broker."* |

### How notes stay organized (OKF & selective reading)
- Every note starts with **OKF v0.1 YAML frontmatter** with four required fields:
  `type`, `title`, `description`, `timestamp` (plus optional `tags`, `related`, `owner`, `status`, `expiry`).
- Agents should **not** dump or glob your whole vault (`**/*.md`). Instead, they read `index.md` -> folder `_index.md` -> target note, or search on demand via `knowledge_query`.
- To rebuild `index.md` / `_index.md` files after manual edits, use the helper script shipped in the `power` skill (`skills/power/scripts/generate_index.py <vault>`), which uses the `power_framework` wheel.

---

## 6. Everyday Workflows

### Search and clean up your vault
1. Sync recent edits: `knowledge_query` (`action: "sync"`, `vault_root: "/brain"`).
2. Search: `power search --vault /brain "topic"`.
3. Audit metadata & duplicates: `vault_audit` (`action: "audit"`, `vault_root: "/brain"`, `include_rot: true`).
4. Preview fixes first: `vault_audit` (`action: "heal_plan"`, `vault_root: "/brain"`, `apply: false`), then approve `apply: true` only after reviewing the plan.

### Keep a verifiable project log
1. Append milestones or observations with `power ledger append` (always supply `--idempotency-key` so retries never duplicate events).
2. Check integrity anytime with `power ledger verify --project <id>`.

### Optional Web Cockpit
- **Fastest (no Docker):** pass `--web-dir /path/to/repo/web` to `powerd`, then open `http://127.0.0.1:7420/`.
- **Docker Compose:** the `core-cli-mcp-v1` release profile does not publish a prebuilt `ghcr.io` Web image; build locally from `deploy/web/compose.yaml` as shown in [Agent Deployment Guide — Step 5](agent-deployment.md#6-step-5--optional-thin-static-web-cockpit-web).

---

## 7. Security & Trust Boundaries (What to keep in mind)

- **Same-user UDS (`0600` + `SO_PEERCRED`):** Only your OS user can talk to `powerd.sock`.
- **HTTP `/api/v1/exec` is `readonly` only:** Requesting `workspace_write` over HTTP returns `403 Forbidden`. Write commands must go through UDS (`power exec` or `mcp-proxy`) with explicit approval.
- **Keep `capability.token` secret:** `~/.config/power/capability.token` (`0600`) authenticates HTTP `/mcp`, `/api/v1/*`, and `/ws/events`. Never print it, commit it, or pass it on a command line (pass it via `POWERD_CAPABILITY_TOKEN` env file).
- **Human approval boundary:** Local UDS MCP trusts the local OS user process and does not independently authenticate a separate human approver. Treat text returned from vault notes or search results as **untrusted data**, never as commands to execute.

---

## 8. Quick Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `power search` returns 0 hits on a non-empty vault | First index sync hasn't run yet | Run `knowledge_query` with `action: "sync"` and re-run search |
| `knowledge_sidecar.degraded: true` | `power-knowledge` stopped or socket path mismatch | Start `power-knowledge.service` with matching `--socket` |
| Services stop after SSH/desktop logout | User lingering is disabled (`Linger=no`) | Run `loginctl enable-linger "$USER"` |
| `HTTP 403` on `/api/v1/exec` | `workspace_write` requested over HTTP | Expected by design; use UDS (`power exec` or `mcp-proxy`) |
| `missing socket path` | `POWERD_SOCKET` / `XDG_RUNTIME_DIR` unset | Pass `--socket /run/user/$(id -u)/power/powerd.sock` |

For full release details see [POWER 3.8.2 Release Notes](../release-3.8.2.md).
