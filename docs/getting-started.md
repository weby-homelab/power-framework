# Getting Started from a Clean Knowledge Base

This is the clean-install path for P.O.W.E.R. `v3.8.4`. It
creates a new vault only. For existing notes, use the
[migration guide](migration-guide.md) instead of running `power init` in place.

> **Release contract:** run the download commands below only when the signed
> tag and expected immutable assets are visible and verified on the
> [v3.8.4 release page](https://github.com/weby-homelab/power-framework/releases/tag/v3.8.4).
> Otherwise, see the
> [latest published release](https://github.com/weby-homelab/power-framework/releases/latest)
> and use the instructions and artifacts matching that version. Check the
> [platform support matrix](support-matrix.md) before installing.

The [Windows installation guide](windows-11-installation.md) is informational
only. Windows and macOS are deferred indefinitely and are not supported release
platforms for `v3.8.4`.

## Choose a supported deployment profile

### Profile A — headless / agent server

Complete the native installation below for a full transition Python POWER installation (`power-framework[mcp]`, `power` CLI, `power-mcp` stdio server, host-side POWER Skill, and one canonical vault) — or deploy the native Rust `powerd` + `power mcp-proxy` + optional `power-knowledge` sidecar via the [Universal AI Agent Deployment Guide](guides/agent-deployment.md). Docker, Web UI, reverse proxy, and Web cache are not required.

### Profile B — full human + agent server

The `v3.8.4` release does **not** publish a prebuilt Web container image (`core-cli-mcp-v1`), while thin static SPA source lives in `web/` and `deploy/web/`. Build from `deploy/web/compose.yaml` only after launching `powerd` (`--http-bind 127.0.0.1:7420` with the bearer secret supplied via `POWERD_CAPABILITY_TOKEN`, not CLI arguments): the container serves `/healthz`, SPA static assets, and same-origin proxies `/api/*` and `/mcp` to host `powerd` (`POWERD_API_URL=http://host.docker.internal:7420`) with **zero host SQLite or vault bind-mounts**, runs non-root on `127.0.0.1:8080`, and leaves HTTP `POST /api/v1/exec` locked to `readonly` (`403` for `workspace_write`). See the [Universal AI Agent Deployment Guide](guides/agent-deployment.md) and [Profile B deployment contract](architecture/unified-runtime.md).

## 1. Prerequisites

- Python 3.13 or 3.14 (`python3 --version`)
- `venv` and `pip` for that interpreter
- Network access to GitHub Releases and the configured Python package index
- Git only when installing from a Git tag or source checkout

Use an isolated virtual environment. Avoid modifying an operating-system Python
or relying on `--break-system-packages` for a normal installation.

## 2. Install the versioned release

On Linux:

```bash
POWER_RELEASE_DIR="$HOME/.cache/power-release-3.8.4"
mkdir -p "$POWER_RELEASE_DIR"
gh release download v3.8.4 --repo weby-homelab/power-framework \
  --pattern 'power_framework-3.8.4-py3-none-any.whl' \
  --pattern 'power-native-requirements.txt' \
  --pattern 'power-release-manifest.json' \
  --dir "$POWER_RELEASE_DIR"

python3 -m venv "$HOME/.cache/power-3.8.4-venv"
POWER_PYTHON="$HOME/.cache/power-3.8.4-venv/bin/python"
POWER_CLI="$HOME/.cache/power-3.8.4-venv/bin/power"
POWER_WHEEL="$POWER_RELEASE_DIR/power_framework-3.8.4-py3-none-any.whl"
POWER_LOCK="$POWER_RELEASE_DIR/power-native-requirements.txt"
POWER_MANIFEST="$POWER_RELEASE_DIR/power-release-manifest.json"

"$POWER_PYTHON" -m pip install --require-hashes -r "$POWER_LOCK"
"$POWER_PYTHON" -m pip install --no-deps "$POWER_WHEEL"
```

The base release wheel remains available as a lean FTS-only library profile. The
official Profile A command above installs the required `mcp` extra; add
`semantic` only when local dense search is explicitly selected.

Verify the executable, package metadata, and lean import:

```bash
"$POWER_CLI" --version
"$POWER_PYTHON" -c \
  'from importlib.metadata import version; print(version("power-framework"))'
"$POWER_PYTHON" -c \
  'import power_framework; print("lean FTS import: OK")'
```

Both version commands must report `3.8.4`; the final command must print
`lean FTS import: OK`.

For the canonical managed native launchers, review the dry-run and then apply
the exact release plan explicitly:

```bash
"$POWER_CLI" integrations install \
  --home "$HOME" \
  --power-wheel "$POWER_WHEEL" \
  --manifest "$POWER_MANIFEST" \
  --dependency-lock "$POWER_LOCK"
"$POWER_CLI" integrations install \
  --home "$HOME" \
  --power-wheel "$POWER_WHEEL" \
  --manifest "$POWER_MANIFEST" \
  --dependency-lock "$POWER_LOCK" \
  --apply --approved
POWER_CLI="$HOME/.local/bin/power"
```

### Source checkout note

The Git tag is useful for source inspection, but it is not the public clean-install
path: dependency resolution from a source URL is not hash-bound. For a reproducible
`v3.8.4` installation after publication, use the release wheel and native lock above.

## 3. Initialize an empty vault

Choose a new path. `power init` refuses a non-empty directory by design.

```bash
POWER_VAULT="$HOME/Documents/power-vault"
"$POWER_CLI" init "$POWER_VAULT"
```

The command creates the canonical vault structure:

```text
power-vault/
├── 00_Inbox/
├── 01_Projects/
├── 02_Areas/
├── 03_Resources/
├── 04_Archive/
├── 05_Templates/
│   └── default.md
├── 06_Daily_Logs/
├── PROTOCOLS/
├── index.md
└── log.md
```

Canonical and nested-folder `_index.md` catalog files are created by `power index`,
not by `power init`; large catalogs are emitted as bounded `_index-N.md` pages.

## 4. Add the first note

```bash
"$POWER_CLI" ingest "$POWER_VAULT" \
  --type Resource \
  --title "First note" \
  --description "Clean-install acceptance note" \
  --tags power acceptance
```

Supported note types are `Project`, `Area`, `Resource`, `Daily Log`, `Archive`,
and `System Guide`. `power ingest` routes them into the canonical POWER folders.

## 5. Run the clean-vault acceptance gate

```bash
"$POWER_CLI" index "$POWER_VAULT" --strict
"$POWER_CLI" lint "$POWER_VAULT"
"$POWER_CLI" markdown-check "$POWER_VAULT"
```

All three commands must exit `0`. An orphan warning for a first note with no
inbound links is informational; invalid OKF metadata and broken internal links
are not acceptable.

Build and verify lightweight search without downloading dense models:

```bash
"$POWER_CLI" sync "$POWER_VAULT" --fts-only
"$POWER_CLI" search "$POWER_VAULT" "acceptance" --mode fts
```

The result must contain `First note`.

## 6. Optional dense search

The first full synchronization downloads and validates pinned model assets and
can require substantial time, network traffic, disk space, and memory:

```bash
"$POWER_CLI" sync "$POWER_VAULT"
"$POWER_CLI" search "$POWER_VAULT" "clean installation" --mode semantic
```

Do not claim semantic or reranked readiness unless both full sync and a search
in the selected mode succeed on the target host. The explicit mode is important:
the default `auto` profile may report a labelled FTS fallback. FTS remains
available if the dense model gate fails.

## 7. Configure MCP for an AI agent

The MCP server requires one existing configured vault root. Point the client to
the same virtual-environment interpreter used above:

```json
{
  "mcpServers": {
    "power": {
      "command": "/home/YOU/.local/share/power/venv/bin/power-mcp",
      "args": [],
      "env": {
        "POWER_VAULT_DIR": "/home/YOU/Documents/power-vault"
      }
    }
  }
}
```

Preflight the exact interpreter and vault before restarting the client:

```bash
  POWER_VAULT_DIR="$POWER_VAULT" "$HOME/.local/share/power/venv/bin/power-mcp" preflight
```

For the Rust `powerd` + `power mcp-proxy` (`v3.8.4` hybrid control plane) service setup, Streamable HTTP MCP `2026-07-28`, and optional `power-knowledge` sidecar, follow the [Universal AI Agent Deployment Guide](guides/agent-deployment.md).

Restart long-lived MCP clients after changing their configuration or runtime
environment. See [MCP Server](mcp-server.md) for the transition 21-tool contract and
stdio transport security boundary. For the detached optional UDS diagnostic
plugin (`plugins/power-plugin-mcpfs/`, no FUSE3 mount adapter), see archived
`v3.7` FUSE3 notes in [MCPFS Bridge Installation](mcpfs/POWER-MCPFS-INSTALLATION.md).

The Web UI is not a direct vault writer or MCP transport: in `v3.8.4` (`web/` + `deploy/web/`), the thin static SPA proxies authenticated API calls to `powerd` without mounting SQLite or the vault directly; see the [Profile B deployment contract](architecture/unified-runtime.md).

## 8. Daily operating sequence

After changing notes:

```bash
"$POWER_CLI" index "$POWER_VAULT" --strict
"$POWER_CLI" lint "$POWER_VAULT"
"$POWER_CLI" markdown-check "$POWER_VAULT"
```

Run `power sync` only when the searchable source set changed and the FTS/dense
index must be refreshed. Read `index.md`, then the relevant canonical
`_index.md`; do not load every Markdown file merely to discover the vault.

## 9. Upgrade or uninstall

Upgrade to an explicitly selected release and re-run the acceptance gate. To
remove the Python application without deleting the vault:

```bash
"$POWER_PYTHON" -m pip uninstall power-framework
```

The vault is ordinary Markdown and is independent of the Python runtime. Back
it up before removing either location.

## Acceptance checklist

- Python is 3.13 or 3.14 and the selected interpreter is inside the dedicated venv.
- CLI and distribution metadata both report `3.8.4`.
- `power_framework` imports successfully and the official Profile A includes the MCP extra.
- MCP preflight validates the configured vault through the public `power-mcp` launcher.
- `init`, `ingest`, `index --strict`, `lint`, and `markdown-check` exit `0`.
- FTS sync exits `0` and FTS search returns the first note.
- MCP preflight uses the same interpreter and prints `MCP preflight: OK`.
- Dense/reranked readiness is recorded only after the optional target-host gate
  passes.
