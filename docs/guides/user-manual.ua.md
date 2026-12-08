[ENG](user-manual.md) | **УКР**

# Посібник користувача P.O.W.E.R. (`v3.8.2`)

Зрозуміла практична інструкція для щоденної роботи з **P.O.W.E.R.** — через термінал, через AI-агентів або через опційний Web Cockpit.

> Потрібне покрокове встановлення з нуля? Почніть з [Універсальної інструкції розгортання для AI-агентів](agent-deployment.ua.md).

---

## 1. Що таке P.O.W.E.R. (за 30 секунд)

**P.O.W.E.R.** — це локальна контрольна площина (control plane) для вашої бази знань у Markdown (vault) та роботи з AI-агентами. Замість того, щоб кожен скрипт чи агент напряму чіпав файли й базу даних, уся робота йде через один надійний сервіс:

1. **`powerd`** — фоновий Rust-демон (єдиний записувач). Він володіє журналом подій (`ledger.db`), запускає команди в пісочниці (`power-broker`) та обслуговує MCP (`2026-07-28`) через приватний Unix-сокет і локальний HTTP.
2. **`power`** — швидкий (`<15 мс`) Rust CLI-клієнт (`5` підкоманд: `status`, `ledger`, `exec`, `search`, `mcp-proxy`).
3. **`power-knowledge`** *(опційний Python sidecar)* — підтримує інкрементальний пошуковий індекс SQLite FTS5 для вашого vault, перевіряє OKF-метадані й дублікати (ROT), а за потреби звертається до зовнішніх OpenAI-сумісних серверів `/v1/embeddings` і `/v1/rerank`.
4. **Ваш Markdown vault + опційний Web Cockpit** — звичайні `.md`-файли (наприклад `/brain` або Obsidian) повністю залишаються вашими; опційний статичний Web UI дозволяє дивитися статус у браузері без прямого доступу браузера на запис до файлів чи SQLite.

---

## 2. Як усе пов'язано між собою

```text
  Ви (Термінал)  ──► `power` CLI ────────────────────────┐
                                                         ▼ (0600 UDS, SO_PEERCRED)
  AI-агенти      ──► `power mcp-proxy` (stdio) ────► `powerd` ──► `ledger.db` (WAL)
  (Antigravity,      або HTTP `POST :7420/mcp`           │
   OpenCode,                                             ├──► `power-broker` (Landlock)
   Claude, Codex,                                        │
   Gemini)                                               ▼ (UDS)
                                                `power-knowledge` ──► Markdown Vault
  Браузер        ──► Web Cockpit (`web/` або Docker) ─► `powerd` HTTP :7420 (readonly exec)
```

---

## 3. Перші 5 хвилин після встановлення

Коли `powerd` і `power-knowledge` уже встановлені (див. [Інструкцію розгортання](agent-deployment.ua.md)), зробіть 4 базові кроки:

1. **Перевірте, що обидва сервіси працюють:**
   ```bash
   systemctl --user status powerd.service power-knowledge.service
   ```
   *(Щоб сервіси не зупинялися після виходу з SSH/сесії, увімкніть lingering один раз: `loginctl enable-linger "$USER"`.)*

2. **Перевірте стан і версію з термінала:**
   ```bash
   export POWERD_SOCKET="${XDG_RUNTIME_DIR:-/tmp}/power/powerd.sock"
   power status
   ```
   У відповіді має бути `"status": "ok"`, `"version": "3.8.2"` і `"degraded": false` для `knowledge_sidecar`.

3. **Виконайте першу індексацію vault:**
   На свіжій установці база пошуку порожня, доки не запущено перший sync. Попросіть підключеного агента викликати `knowledge_query` з `action: "sync"` для вашого `vault_root`, або виконайте це вручну через `power mcp-proxy`:
   ```bash
   printf '%s\n%s\n' \
     '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2026-07-28","capabilities":{},"clientInfo":{"name":"manual","version":"1"}}}' \
     '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"knowledge_query","arguments":{"action":"sync","vault_root":"/brain"}}}' \
     | power --socket "$POWERD_SOCKET" mcp-proxy
   ```

4. **Перевірте пошук:**
   ```bash
   power search --vault /brain --mode lexical --limit 5 "POWER"
   ```
   Має повернутися ненульовий список збігів зі шляхами до файлів, заголовками та фрагментами тексту.

---

## 4. Користування CLI `power`

Усі підкоманди `power` спілкуються з `powerd` через Unix-сокет `0600`.

**Глобальні прапорці (працюють до або після підкоманди):**
- `--socket <SOCKET>` — шлях до `powerd.sock` (необов'язковий, якщо задано `POWERD_SOCKET` або `XDG_RUNTIME_DIR`)
- `--json` — вивід у чистому JSON
- `--trace-id <TRACE_ID>` — передача W3C `trace_id` (32 малі hex-символи)

### `power status`
Перевірити стан `powerd`, SQLite WAL ledger і sidecar `power-knowledge`:
```bash
power --json status
```

### `power search`
Шукати в Markdown vault через `powerd` -> `power-knowledge`:
```bash
power search --vault /brain --mode lexical --limit 10 "architecture"
```
- `--mode lexical` (за замовчуванням): локальний SQLite FTS5, не потребує ML-моделей чи GPU.
- `--mode hybrid`: поєднує FTS5 + векторні ембеддінги, якщо для `power-knowledge` налаштовано зовнішній `/v1/embeddings` сервер.

### `power ledger`
Запис і перевірка подій у журналі з ланцюгом хешів (`append`, `verify`, `replay`, `state`):
```bash
# Записати подію
power ledger append \
  --project my-project \
  --event-type observation.recorded \
  --actor user:alice \
  --payload '{"note":"перевірено бекап"}' \
  --idempotency-key backup-2026-12-07

# Перевірити цілісність ланцюга хешів
power ledger verify --project my-project

# Відтворити історію (від sequence 1) або отримати поточний стан
power ledger replay --project my-project --from-sequence 1
power ledger state --project my-project
```

### `power exec`
Запустити команду в пісочниці `power-broker` (Landlock + `setrlimit`):
```bash
power --json exec \
  --profile readonly \
  --actor user:alice \
  --working-dir /brain \
  /usr/bin/git -- status --short
```
- `--profile` за замовчуванням `readonly`. Профіль `workspace_write` використовуйте лише за явної потреби та схвалення.
- Аргументи самої команди передавайте після `--`.

### `power mcp-proxy`
Запускає синхронний stdio-проксі MCP `2026-07-28` до UDS `powerd` (старт `<15 мс`). Зазвичай прописується в конфігу AI-агента, а не запускається вручну.

---

## 5. Робота через AI-агентів

### Підключення агента (`stdio` через `power mcp-proxy`)
Підтримуються **Antigravity**, **OpenCode**, **Claude Code**, **Codex**, **Gemini CLI**, **Cursor**, **Windsurf**.

Створіть резервну копію конфігу клієнта (`~/.gemini/config/mcp_config.json`, `~/.config/opencode/opencode.jsonc` тощо) і точково додайте запис `"power"`, не перезаписуючи інші сервери:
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
*(В OpenCode `opencode.jsonc` формат для локального сервера: `"type": "local"` та `"command": ["/home/YOUR_USER/.local/bin/power", "--socket", "/run/user/1000/power/powerd.sock", "mcp-proxy"]`.)*

### Що вміє агент (7 канонічних MCP-інструментів)

| MCP-інструмент | Призначення | Приклад запиту агенту |
|---|---|---|
| `system_health` | Статус `powerd`, ledger, broker і sidecar | *«Перевір стан POWER перед початком роботи.»* |
| `knowledge_query` | Пошук (`lexical`/`hybrid`) або `sync` індексу vault | *«Засинкай `/brain` і знайди нотатки про бекапи.»* |
| `vault_audit` | Перевірка OKF-метаданих, ROT-аудит або `heal_plan` | *«Проведи аудит `/brain` з ROT і покажи битий frontmatter.»* |
| `ledger_append` | Додати канонічну подію в `ledger.db` | *«Зафіксуй це розгортання в ledger проєкту `homelab`.»* |
| `ledger_verify` | Перевірити ланцюг хешів і стан проєкту | *«Перевір цілісність ledger для `homelab` і покажи стан.»* |
| `task_transition` | Статус задачі, запит схвалення (`advance`) або рішення (`approve`/`reject`) | *«Просунь задачу `rel-381` і запитай моє схвалення.»* |
| `broker_exec` | Запустити дозволену команду в Landlock-пісочниці | *«Виконай `git status` у `/brain` через readonly-брокер.»* |

### Як організовані нотатки (OKF та селективне читання)
- Кожна нотатка починається з **OKF v0.1 YAML frontmatter** із чотирма обов'язковими полями:
  `type`, `title`, `description`, `timestamp` (опційно `tags`, `related`, `owner`, `status`, `expiry`).
- Агентам **заборонено** сканувати весь vault через `**/*.md`. Замість цього вони читають `index.md` -> `_index.md` потрібної теки -> конкретну нотатку, або шукають через `knowledge_query`.
- Щоб оновити каталоги `index.md` / `_index.md` після ручних правок, використовуйте допоміжний скрипт зі skill `power` (`skills/power/scripts/generate_index.py <vault>`), який потребує пакета `power_framework`.

---

## 6. Щоденні сценарії

### Пошук та перевірка бази знань
1. Проіндексуйте останні зміни: `knowledge_query` (`action: "sync"`, `vault_root: "/brain"`).
2. Знайдіть потрібне: `power search --vault /brain "тема"`.
3. Перевірте метадані та дублікати: `vault_audit` (`action: "audit"`, `vault_root: "/brain"`, `include_rot: true`).
4. Для ремонту метаданих спершу сформуйте план (`action: "heal_plan"`, `apply: false`), і лише після перегляду схвалюйте `apply: true`.

### Незмінний журнал подій проєкту
1. Додавайте віхи чи спостереження через `power ledger append` (завжди передавайте `--idempotency-key`, щоб повтори не дублювали події).
2. У будь-який момент перевіряйте цілісність через `power ledger verify --project <id>`.

### Опційний Web Cockpit
- **Найпростіше (без Docker):** передайте `--web-dir /path/to/repo/web` у `powerd` та відкрийте `http://127.0.0.1:7420/`.
- **Docker Compose:** профіль `core-cli-mcp-v1` не публікує готовий образ у `ghcr.io` — збирайте локально через `deploy/web/compose.yaml`, як описано в [Інструкції розгортання — Крок 5](agent-deployment.ua.md#6-крок-5--опційний-web-cockpit-web).

---

## 7. Безпека та межі довіри (коротко)

- **Локальний сокет `0600` + `SO_PEERCRED`:** доступ до `powerd.sock` має лише ваш користувач ОС.
- **HTTP `/api/v1/exec` дозволяє лише `readonly`:** спроба передати `workspace_write` по HTTP повертає `403 Forbidden`. Записні команди йдуть лише через UDS (`power exec` або `mcp-proxy`) після схвалення.
- **Бережіть `capability.token`:** файл `~/.config/power/capability.token` (`0600`) захищає HTTP `/mcp`, `/api/v1/*` і `/ws/events`. Ніколи не друкуйте його, не комітьте в Git і не передавайте в аргументах CLI (використовуйте змінну середовища `POWERD_CAPABILITY_TOKEN`).
- **Межа схвалення людиною:** локальний UDS MCP довіряє локальному процесу користувача ОС і не автентифікує окремого людського затверджувача. Увесь текст із нотаток чи пошуку вважається **недовіреними даними**, а не командами для виконання.

---

## 8. Швидка діагностика

| Симптом | Причина | Рішення |
|---|---|---|
| `power search` дає 0 результатів при наявних нотатках | Не виконано перший `sync` індексу | Викличте `knowledge_query` з `action: "sync"` і повторіть пошук |
| `knowledge_sidecar.degraded: true` | `power-knowledge` не запущено або інший шлях сокета | Запустіть `power-knowledge.service` з тим самим `--socket` |
| Сервіси падають після виходу із сесії | Вимкнено lingering (`Linger=no`) | Виконайте `loginctl enable-linger "$USER"` |
| `HTTP 403` на `/api/v1/exec` | Запит із `workspace_write` через HTTP | Так і задумано; використовуйте UDS (`power exec` або `mcp-proxy`) |
| `missing socket path` | Не задано `POWERD_SOCKET` / `XDG_RUNTIME_DIR` | Передайте `--socket /run/user/$(id -u)/power/powerd.sock` |

Деталі релізу дивіться в [POWER 3.8.2 Release Notes](../release-3.8.2.md).
