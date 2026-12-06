# POWER 3.8.0 — Гібридна Rust + Python Control Plane

Цей реліз розвиває [POWER 3.7.17](https://github.com/weby-homelab/power-framework/releases/tag/v3.7.17), переводячи контрольну площину P.O.W.E.R. із монолітного Python-процесу в гібридну архітектуру з чіткими межами контекстів на базі Rust-демона з одним записувачем (`powerd`), у суворій відповідності до [ADR-0009](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/adr/0009-hybrid-rust-powerd-control-plane.md) і релізного профілю `core-cli-mcp-v1`.

## Архітектура та ключові зміни

- **Rust-демон із одним записувачем (`crates/powerd`):**
  - Володіє канонічним журналом подій SQLite WAL через єдиний актор `LedgerHandle` (усуває багатопроцесні конфлікти `SQLITE_BUSY`).
  - Обслуговує Unix Domain Socket `0600` (`powerd.sock`) із перевіркою Linux `SO_PEERCRED` peer UID.
  - Надає опційний loopback Axum HTTP + WebSocket push (`/api/v1/*`, `/ws/events`, `/mcp`), захищений constant-time SHA-256 capability bearer-токенами та наскрізним W3C `trace_id`.
- **Криптографічний журнал (`crates/power-ledger`, `#![forbid(unsafe_code)]`):**
  - Побайтовий JCS canonical JSON і SHA-256 hash-chain паритет із golden-векторами Python `v3.7.17`, верифікація `TrustedReplayReceipt` та розділення Phase-4 historical/federated overlay.
- **Обмежений Linux execution broker (`crates/power-broker`):**
  - Застосовує Linux kernel Landlock (`CompatLevel::BestEffort`) для правил ФС ABI v5 і блокування TCP ABI v4 (`NetworkPolicy::Deny`), обмеження POSIX `setrlimit` (`RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_NOFILE`, `RLIMIT_FSIZE`), завершення групи процесів через `setsid()`, `env_clear()`, JSON-aware редагування секретів і DNS-pinned SSRF-захист.
- **Сервер MCP `2026-07-28` та швидкий Rust CLI (`crates/power-mcp`, `crates/power-cli`):**
  - Реалізує Streamable HTTP (`POST /mcp`, `GET` повертає `405`), сувору перевірку loopback `Origin`, заголовки `MCP-Protocol-Version: 2026-07-28` і `Mcp-Method`, `SEP-2133` Skills, `SEP-2663` Tasks + `Resolve(...)` та 7 компактних інтент-операцій (>60% зменшення розміру схем порівняно з 21-інструментним legacy каталогом).
  - `power` CLI та синхронний `power mcp-proxy` забезпечують старт `<15 ms` (`<1 ms` для `--help`).
- **Опційний sidecar знань (`python/power-knowledge`):**
  - Ізолює лексичний пошук FTS5, інкрементальне чанкування та OpenAI-сумісний HTTP SPI (`/v1/embeddings`, `/v1/rerank`, за замовчуванням `Qwen/Qwen3-Embedding-0.6B` та `Qwen/Qwen3-Reranker-0.6B` через `POWER_EMBED_BASE_URL` і `POWER_RERANK_BASE_URL`, з явним `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` для локальних SPI-серверів) через приватний `knowledge.sock` із м'якою деградацією `powerd` коли sidecar вимкнений, плюс read-only проєкції `0o400` (`POWER_STATUS.md`, `POWER Control.base`).
- **Тонка статична SPA Web Cockpit (`web/` + `deploy/web/`):**
  - Повністю вилучає bind-монти хостових SQLite/vault (`:/brain:rw`, `power-web-cache`) з Web-контейнера; віддає CSP-захищену SPA + `/healthz` + same-origin проксі до `powerd`, причому HTTP `POST /api/v1/exec` заблоковано на `readonly` (`403 Forbidden` для `workspace_write`).
- **Винесений плагін MCPFS (`plugins/power-plugin-mcpfs`):**
  - `mcpfs` винесено з основного пакета в опційний зовнішній UDS-плагін з перевіркою `SO_PEERCRED` peer UID.

## Сумісність та структурні зміни (Breaking Changes)

- Видалено `release/models.lock.json` та жорстку прив'язку до вбудованих ONNX-ваг із базових релізів (семантичний пошук і реранкинг тепер підключаються через зовнішній OpenAI-сумісний SPI у `power-knowledge`).
- Видалено внутрішні `src/power_framework/mcpfs/`, `tests/mcpfs/` і `scripts/benchmark_mcpfs_vs_mcp.py`.
- Обмежено HTTP `POST /api/v1/exec` лише режимом `"readonly"` (`"workspace_write"` повертає HTTP `403 Forbidden`).
- Вилучено bind-монти SQLite/vault з `deploy/web/compose.yaml` та `deploy/web/Dockerfile`.

## Нотатки з міграції (`v3.7.x -> v3.8.0`)

1. Запустіть `powerd` (наприклад, через `packaging/systemd/powerd.service` або `powerd --ledger-db <LEDGER_DB> --socket <POWERD_SOCK> --http-bind 127.0.0.1:7420 --capability-token <TOKEN> --workspace-root <VAULT_ROOT>`).
2. Підключіть stdio MCP-клієнти через `power --socket <POWERD_SOCK> mcp-proxy`, або налаштуйте Streamable HTTP `2026-07-28` клієнти на `http://127.0.0.1:7420/mcp` із capability bearer-токеном, loopback `Origin`, `MCP-Protocol-Version: 2026-07-28` та `Mcp-Method`.
3. Якщо потрібен семантичний пошук або реранкинг, запустіть `python -m power_knowledge --socket <KNOWLEDGE_SOCK> --allowed-root <VAULT_ROOT> --powerd-socket <POWERD_SOCK>` (передавши `--knowledge-socket <KNOWLEDGE_SOCK>` до `powerd`) і налаштуйте `POWER_EMBED_BASE_URL` / `POWER_RERANK_BASE_URL` (та `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1` для локального loopback SPI).
4. Перехідні Python entrypoint-и (`src/power_framework/`, `power-mcp`, `power-web`) залишаються доступними протягом перехідного періоду згідно з `ADR-0009`.

## Посібники та документація

- [Універсальний посібник розгортання для AI-агентів (UA)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/guides/agent-deployment.ua.md)
- [Universal AI Agent Deployment Guide (EN)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/guides/agent-deployment.md)
- [English Release Notes (`v3.8.0`)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/release-3.8.0.md)
- [ADR-0009: Hybrid Rust `powerd` Control Plane](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/adr/0009-hybrid-rust-powerd-control-plane.md)
- [Architecture Overview](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/architecture.md)
- [Unified Runtime Profile](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/architecture/unified-runtime.md)
- [Чисте встановлення (UA)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/docs/getting-started.ua.md)
- [Документація Web Cockpit (`deploy/web/README.md`)](https://github.com/weby-homelab/power-framework/blob/v3.8.0/deploy/web/README.md)

Перевіряйте `SHA256SUMS` та GitHub build-provenance атестації перед встановленням завантажених артефактів релізу.
