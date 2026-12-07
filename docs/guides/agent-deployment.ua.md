# Універсальна інструкція розгортання P.O.W.E.R. `v3.8.1` для AI-агентів

Цей самодостатній посібник дозволяє будь-якому автономному AI-агенту (Antigravity, OpenCode, Claude Code, Codex, Gemini CLI, Cursor, Windsurf) або інженеру коректно розгорнути, підключити й верифікувати **гібридну контрольну площину P.O.W.E.R. `v3.8.1` (Rust + Python)** на Linux (Python 3.13–3.14).

Приклади завантаження `v3.8.1` застосовні лише після публікації релізу.

> **Правило нульової довіри:** Ніколи не друкуйте, не логуйте й не записуйте capability-токен (`~/.config/power/capability.token`) чи змінні з `.env` у нотатки vault, транскрипти MCP або Git-коміти.

---

## 1. Архітектура `v3.8.1` за один погляд

```text
  [AI-агенти: Antigravity / OpenCode / Claude Code / Codex / Gemini / Cursor]
         │
         ├─► stdio ──► `power --socket $SOCK mcp-proxy` (Rust-проксі <15 мс)
         └─► HTTP  ──► `POST http://127.0.0.1:7420/mcp` (MCP 2026-07-28, 7 операцій)
                             │
                             ▼
                  ┌──────────────────────┐     0600 UDS (SO_PEERCRED)
                  │   powerd (Rust)      │◄───────────────────────────┐
                  │  Single-Writer WAL   │                            │
                  │  power-ledger        │     Опційний sidecar       │
                  │  power-broker        │◄────────────────────┐      │
                  └──────────┬───────────┘                     │      │
                             │                          ┌──────┴──────┴───────┐
                Loopback HTTP / WS :7420                │ python -m           │
                             │                          │   power_knowledge   │
                             ▼                          │ (FTS5 + SPI + 0o400)│
                  ┌──────────────────────┐              └──────────┬──────────┘
                  │ Тонка статична SPA   │                         │
                  │ (`web/` або Docker)  │             Зовнішній OpenAI-сумісний
                  │ без SQLite/vault rw  │             /v1/embeddings і /v1/rerank
                  └──────────────────────┘
```

- **`powerd` (Rust-демон):** Єдиний записувач у канонічний SQLite WAL ledger (`ledger.db`). Перевіряє Linux `SO_PEERCRED` на `0600` UDS, bearer-токен і `Origin` на loopback HTTP/WS, прокидає W3C `trace_id` та ізолює процеси через Linux Landlock (`CompatLevel::BestEffort`, ABI v5 ФС / v4 TCP), `setrlimit` і SSRF-фільтр.
- **`power` (Rust CLI):** Нативний клієнт зі стартом `<15 мс` (`status`, `ledger`, `exec`, `search` та синхронний `mcp-proxy`; операції індексації/sync, аудиту та `heal_plan` виконуються через `powerd` UDS або MCP `knowledge_query` / `vault_audit`).
- **`power-knowledge` (опційний Python sidecar):** Ізольований UDS-воркер (`knowledge.sock`) для інкрементального FTS5-кешу (`$XDG_CACHE_HOME/power/<sha256-16>/index.db`), зовнішнього OpenAI-сумісного SPI (`/v1/embeddings`, `/v1/rerank`) і генерації read-only проєкцій `0o400` (`POWER_STATUS.md`, `POWER Control.base`). Якщо sidecar зупинений, `powerd` працює штатно в режимі graceful degradation.
- **`web/` (опційний статичний Web Cockpit):** SPA + `/healthz` + same-origin proxy (`POWERD_API_URL`) без жодного монтування SQLite або vault; HTTP `/api/v1/exec` обмежено до `"readonly"` (`"workspace_write"` повертає HTTP `403`).

---

## 2. Крок 1 — Завантаження та криптографічна перевірка артефактів `v3.8.1`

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

# Перевірка SHA-256 контрольних сум
(cd "$STAGE" && grep -E " (power-${TAG}-linux-x86_64\.tar\.gz|power_framework-${VERSION}-py3-none-any\.whl|power_knowledge-${VERSION}-py3-none-any\.whl|power-native-requirements\.txt)$" SHA256SUMS | sha256sum --check --strict -)

# Опційно: перевірка build-provenance attestation GitHub
gh attestation verify "${STAGE}/power-${TAG}-linux-x86_64.tar.gz" --repo weby-homelab/power-framework
```

*(Linux-архіви містять статично злінковані `musl`-бінарники без залежності від системної `glibc`; для ARM64-хостів замініть `linux-x86_64` на `linux-aarch64`. Якщо збираєте з вихідного коду замість релізного архіву: `cargo build --release --locked -p powerd -p power-cli` на Rust >= 1.90 з `CARGO_BUILD_JOBS=4` на 8-потокових хостах.)*

---

## 3. Крок 2 — Встановлення й запуск `powerd`

### 3.1 Інсталяція бінарників і генерація capability-токена

```bash
set -euo pipefail
mkdir -p "${HOME}/.local/bin" "${HOME}/.local/state/power" "${HOME}/.config/power" "${XDG_RUNTIME_DIR:-/tmp}/power"
chmod 0700 "${HOME}/.config/power" "${XDG_RUNTIME_DIR:-/tmp}/power"

tar -xzf "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64.tar.gz" -C "${HOME}/.cache/power-release-3.8.1"
install -m 0755 "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64/powerd" "${HOME}/.local/bin/powerd"
install -m 0755 "${HOME}/.cache/power-release-3.8.1/power-v3.8.1-linux-x86_64/power" "${HOME}/.local/bin/power"

# Генерація 256-бітного токена у файл 0600 без виведення в stdout
if [[ ! -f "${HOME}/.config/power/capability.token" ]]; then
  (umask 0177 && python3 -c 'import secrets; print(secrets.token_hex(32))' > "${HOME}/.config/power/capability.token")
fi
chmod 0600 "${HOME}/.config/power/capability.token"
```

### 3.2 Запуск `powerd` напряму або через `systemd --user`

Перед запуском вимкніть shell tracing. Токен передається в оточенні демона,
а не в аргументах; обмежте доступ до облікового запису сервісу.

```bash
export VAULT_ROOT="${HOME}/brain"   # Шлях до вашого канонічного сховища / робочої директорії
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

> **Примітка:** `--knowledge-socket` є опційним. Якщо sidecar не запущено, `powerd` усе одно стартує й повертає `knowledge_sidecar.degraded = true`.
> Для `systemd --user` скопіюйте `powerd.service` із релізного архіву (або [packaging/systemd/powerd.service](https://github.com/weby-homelab/power-framework/blob/v3.8.1/packaging/systemd/powerd.service)) у `~/.config/systemd/user/powerd.service` і запустіть `systemctl --user enable --now powerd`.
> Щоб сервіси `powerd.service` і `power-knowledge.service` працювали після виходу
> із сесії, попросіть адміністратора ввімкнути lingering: `loginctl enable-linger "$USER"`.

---

## 4. Крок 3 — Підключення будь-якого AI-агента (шаблони MCP)

### Варіант A — Універсальний stdio MCP через `power mcp-proxy` (Рекомендовано)

Підходить для **Antigravity, OpenCode, Claude Code, Codex, Gemini CLI, Cursor, Windsurf**:

Перед редагуванням створіть резервну копію `~/.gemini/config/mcp_config.json`
або `opencode.jsonc`; точково додайте сервер до наявного JSON/JSONC, не
перезаписуючи інші записи. Дотримуйтеся схеми клієнта: приклад нижче не
замінює конфігурацію OpenCode.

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

- Авторизація прозора через Linux `SO_PEERCRED` на сокеті `0600` (токен у конфігу клієнта не потрібен).
- Час старту `<15 мс`; жодних паралельних SQLite-процесів.
- **Важливо:** `power mcp-proxy` працює виключно через UDS (`--socket`).

### Варіант B — Нативний MCP `2026-07-28` Streamable HTTP

Для HTTP-сумісних агентів напряму на `powerd`:

- **Endpoint:** `POST http://127.0.0.1:7420/mcp` (`GET /mcp` повертає `405 Method Not Allowed`).
- **Обов'язкові заголовки:**
  - `Authorization: Bearer <токен із ~/.config/power/capability.token>`
  - `Origin: http://127.0.0.1` *(лише loopback; зовнішній Origin повертає `403`)*
  - `MCP-Protocol-Version: 2026-07-28`
  - `Mcp-Method: <json-rpc-method>` *(має збігатися з полем `"method"` у JSON-RPC тілі)*
  - `Content-Type: application/json`

**7 компактних інтент-операцій:**
`system_health`, `knowledge_query`, `ledger_append`, `ledger_verify`, `task_transition`, `broker_exec`, `vault_audit`.

## 5. Крок 4 — Опційний sidecar `power-knowledge` і зовнішній SPI

Встановіть `power-knowledge` у власне ізольоване віртуальне середовище (з розв'язанням `pydantic`, `pyyaml`, `pathspec` та `httpx`, оскільки `power-native-requirements.txt` не містить `httpx`):

```bash
python3 -m venv "${HOME}/.local/share/power/knowledge-venv"
"${HOME}/.local/share/power/knowledge-venv/bin/pip" install \
  "${HOME}/.cache/power-release-3.8.1/power_knowledge-3.8.1-py3-none-any.whl"
# Або з локального дерева репозиторію:
# "${HOME}/.local/share/power/knowledge-venv/bin/pip" install ./python/power-knowledge
```

Запуск sidecar:

```bash
export POWER_EMBED_NUM_THREADS=4                # Ліміт <=50% CPU потоків (4 для 8-потокового CPU)
export POWER_EMBED_BASE_URL="http://127.0.0.1:8000"   # Опційно: OpenAI-сумісний /v1/embeddings
export POWER_RERANK_BASE_URL="http://127.0.0.1:8001"  # Опційно: OpenAI-сумісний /v1/rerank
export POWER_EMBED_MODEL="Qwen/Qwen3-Embedding-0.6B"
export POWER_RERANK_MODEL="Qwen/Qwen3-Reranker-0.6B"
export POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1     # Потрібно ЛИШЕ для локальних loopback SPI-серверів

"${HOME}/.local/share/power/knowledge-venv/bin/python" -m power_knowledge \
  --socket "${XDG_RUNTIME_DIR:-/tmp}/power/knowledge.sock" \
  --allowed-root "$VAULT_ROOT" \
  --powerd-socket "${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"
```

- **Лексичний режим без GPU/моделей:** не задавайте `POWER_EMBED_BASE_URL` / `POWER_RERANK_BASE_URL` — пошук FTS5 (`mode="lexical"`), OKF/ROT-аудит, `heal_plan` і генерація `0o400` проєкцій (`POWER_STATUS.md`, `POWER Control.base`) працюватимуть автономно.
- **Захист від SSRF:** зовнішні `https://` SPI-URL проходять валідацію DNS/IP; локальні loopback-ендпоінти SPI відхиляються fail-closed, якщо явно не задано `POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI=1`.
- **Перша індексація:** коли обидва сервіси працюють, викличте MCP `knowledge_query`
  з `{"action":"sync","vault_root":"/absolute/path/to/vault"}` — це запускає
  `knowledge.sync`. Знайдіть відомий термін з наявної нотатки командою
  `power --socket "$POWERD_SOCK" search --vault "$VAULT_ROOT" --mode lexical <known-term>`
  і переконайтеся, що результат не порожній. Порожній vault не матиме збігів,
  доки не з'являться нотатки; порожній пошук не доводить успішну індексацію.

---

## 6. Крок 5 — Опційний Web Cockpit (`web/`)

### Без Docker (найпростіше)

Передайте `--web-dir /path/to/repo/web` у `powerd` і відкрийте `http://127.0.0.1:7420/`.

### Через Docker Compose (`deploy/web/compose.yaml`, без монтування vault/SQLite)

Релізний профіль `core-cli-mcp-v1` **не** публікує готовий контейнерний образ у `ghcr.io`; Docker Compose збирає образ `power-web` локально з каталогу `web/` і підготовленого релізного wheel (`--build`).

1. Визначте шлюз Docker-мосту (`docker0`, зазвичай `172.17.0.1`) і запустіть `powerd` на ньому:
   ```bash
   DOCKER_GW="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')"
   POWERD_CAPABILITY_TOKEN="$(<"${HOME}/.config/power/capability.token")" \
   powerd --ledger-db "$LEDGER_DB" --socket "$POWERD_SOCK" \
     --http-bind "${DOCKER_GW}:7420" --allow-non-loopback \
     --workspace-root "$VAULT_ROOT"
   ```
2. Скопіюйте релізний wheel у `release/`, зберіть і підніміть контейнер на `127.0.0.1:8080`:
   ```bash
   cp "${HOME}/.cache/power-release-3.8.1/power_framework-3.8.1-py3-none-any.whl" release/
   POWER_WHEEL_FILE="power_framework-3.8.1-py3-none-any.whl" \
   POWERD_API_URL="http://host.docker.internal:7420" \
   POWER_WEB_UID="$(id -u)" POWER_WEB_GID="$(id -g)" \
   docker compose -f deploy/web/compose.yaml up -d --build
   ```

---

## 7. Крок 6 — Автоматична перевірка розгортання (Self-Check для агента)

```bash
set -euo pipefail
export VAULT_ROOT="${VAULT_ROOT:-${HOME}/brain}"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"

# 1. Права сокета 0600 і статус powerd
test "$(stat -c '%a' "$SOCK")" = "600"
"${HOME}/.local/bin/power" --socket "$SOCK" --json status | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'

# 2–4. Токен читається в пам'ять процесу, не передається через аргументи.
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

## 8. Діагностика й безпечний відкат

| Симптом | Причина | Виправлення |
|---|---|---|
| UDS-клієнт одразу обривається | Не збігається UID (`SO_PEERCRED`) або права сокета != `0600` | Запускайте клієнта від того ж OS-користувача, що й `powerd`. |
| `POST /mcp` дає `400`/`401`/`403`/`405` | Відсутній заголовок `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method`, Bearer-токен, зовнішній `Origin`, або `GET` замість `POST` | Використовуйте `POST` із повним набором заголовків `2026-07-28` та loopback `Origin`. |
| `knowledge_sidecar.degraded: true` | `power-knowledge` не запущений або невірний шлях `--knowledge-socket` | Запустіть `python -m power_knowledge` на тому ж сокеті, що передано в `powerd`. |
| `HTTP 403` на `/api/v1/exec` | Запит із `workspace_write` через HTTP | За проєктом (`ADR-0009`): HTTP дозволяє лише `readonly`; для запису використовуйте UDS (`power --socket ... exec` / `mcp-proxy`). |
| Docker `power-web` дає `502` | `powerd` слухає лише `127.0.0.1`, а контейнер іде через Docker-міст | Прив'яжіть `powerd` до `${DOCKER_GW}:7420 --allow-non-loopback` і вкажіть `POWERD_API_URL=http://host.docker.internal:7420`. |

**Відкат на `v3.7.17`:** Зупиніть `powerd` і `power-knowledge`; `ledger.db` не модифікує ваші нотатки Markdown (крім згенерованих `0o400` `POWER_STATUS.md` і `POWER Control.base`), тож сховище готове для попередніх версій без ручних правок.
