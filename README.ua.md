<p align="center">
  <a href="README.md">ENG</a> | <b>UKR</b>
</p>

# P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane

**Шукайте у локальному Markdown-сховищі, відкривайте джерело за результатом, керуйте виконанням інструментів через Rust-демон з одним записувачем (`powerd`) та розділяйте єдиний канонічний стан між людьми й AI-агентами.**

У версії `v3.8.5` (гібридна архітектура представлена у `v3.8.0` / `ADR-0009`) P.O.W.E.R. поєднує нативну Rust control plane (`powerd`, `power-ledger`, `power-broker`, `power-mcp`, `power`) з опційним Python sidecar-сервісом знань (`power-knowledge` через OpenAI-сумісний SPI) та перехідним Python runtime (`power-framework` CLI/MCP). Агенти підключаються через синхронний stdio (`power mcp-proxy` / legacy `power-mcp`) або Streamable HTTP MCP `2026-07-28`; люди використовують CLI або тонкий статичний Web SPA-контейнер (`deploy/web/`, без жодних bind-монтів SQLite/vault).

Obsidian Second Brain є першокласним підтримуваним субстратом даних та рівнем пам'яті в межах control plane, що забезпечує структуроване збереження знань, валідацію OKF frontmatter та гібридний Graph RAG пошук без узурпації канонічного авторитету.

[![CI](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/weby-homelab/power-framework?logo=github)](https://github.com/weby-homelab/power-framework/releases)
[![Python 3.13–3.14](https://img.shields.io/badge/Python-3.13--3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![CodeQL](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml/badge.svg)](https://github.com/weby-homelab/power-framework/actions/workflows/codeql.yml)
[![Docs](https://img.shields.io/badge/docs-mkdocs--material-8A2BE2?logo=materialformkdocs)](https://weby-homelab.github.io/power-framework/)
[![OKF BundleDex](https://bundledex.net/static-badge.svg)](https://bundledex.net)
[![MCP Marketplace](https://img.shields.io/badge/MCP%20Marketplace-Indexed-blueviolet)](https://getlulu.dev/mcps)
[![Discovery](https://img.shields.io/badge/discovery-experimental%2Fcustom--discovery-8B5CF6?logo=openai&logoColor=white)](.agents/AGENTS.md)

---

**Почніть тут:** [Посібник користувача](docs/guides/user-manual.ua.md) ([EN](docs/guides/user-manual.md)) · [Універсальний посібник розгортання для AI-агентів](docs/guides/agent-deployment.ua.md) ([EN](docs/guides/agent-deployment.md)) · [Встановлення на Linux](docs/quick-start-linux.md) · [Підключення MCP-клієнта](#налаштування-mcp-server) · [Запуск Web UI у Docker](#підтримувані-профілі-розгортання) · [Нотатки релізу P.O.W.E.R. 3.8.5](docs/release-3.8.5.md) ([3.8.4](docs/release-3.8.4.md) · [3.8.3](docs/release-3.8.3.md) · [3.8.2](docs/release-3.8.2.md) · [3.8.1](docs/release-3.8.1.md) · [3.8.0 UA](docs/release-3.8.0.ua.md)) · [Гібридна Rust `powerd` Control Plane (ADR-0009)](docs/adr/0009-hybrid-rust-powerd-control-plane.md).

Для завантажень використовуйте [останній опублікований реліз](https://github.com/weby-homelab/power-framework/releases/latest). Що змінилося між версіями — читайте в [changelog](CHANGELOG.md).

## 🛡️ Ключові принципи: Ланцюг доказів та Три Влади

Операції автономних агентів підпорядковуються двом непорушним системним інваріантам:

1. **`LLM OUTPUT NEVER GRANTS AUTHORITY`** — Вихідні дані мовної моделі є недовіреними пропозиціями. Усі переходи стану, виклики інструментів і заяви про завершення вимагають детермінованої верифікації.
2. **`DERIVED STATE MUST NEVER SILENTLY BECOME CANONICAL AUTHORITY`** — Індекси, ембеддінги та підсумки є похідними від джерел. Перевіряйте твердження за оригінальною нотаткою, записом завдання, ревізією або квитанцією; збіг у пошуку не є доказом.

### Ланцюг доказів POWER (Proof Chain)

Архітектура розрізняє етапи верифікованої зміни:
$$\text{Ціль} \longrightarrow \text{Доказ} \longrightarrow \text{План} \longrightarrow \text{Повноваження} \longrightarrow \text{Дія} \longrightarrow \text{Верифікація} \longrightarrow \text{Квитанція} \longrightarrow \text{Канонічний стан}$$

```mermaid
flowchart LR
    G["Ціль"] --> E["Доказ"]
    E --> P["План"]
    P --> A["Перевірка повноважень"]
    A --> Act["Дія брокера"]
    Act --> V["Врата верифікації"]
    V --> R["Квитанція"]
    R --> S[("Канонічний стан")]
```

### Три Влади (Three Authorities)

| Влада | Домен | Механізм забезпечення |
|---|---|---|
| **Влада Істини** | Канонічний репозиторій та стан системи | Файли-джерела, зафіксовані ревізії та квитанції верифікації; `log.md` — це Markdown-журнал змін, а не незмінне сховище |
| **Влада Дії** | Системні мутації та виконання інструментів | Брокер інструментів, маніфест можливостей, явні погодження людиною, перевірка меж шляхів |
| **Влада Завершення** | Завершення завдань та підтвердження воріт | Багаторівневі ворота верифікації, емпіричні квитанції тестів/лінтерів, непорожні логи доказів |

---

## Чому P.O.W.E.R.?

На відміну від звичайних інструментів для баз знань або простих агентних оболонок, P.O.W.E.R. надає **авторитетний, local-first control plane**:

- **Верифіковані результати** — Для твердження використовуйте ревізію джерела та квитанцію верифікації. Успішний пошук або пройдений unit-тест не є квитанцією релізу.
- **AI-нативний субстрат метаданих** — Pydantic v2 схеми забезпечують строгий OKF frontmatter, тож кожна нотатка є машиночитабельною; включає поля governance (`owner`, `status`, `expiry`) та Graph RAG-зв'язки (`related`).
- **Селективне читання** — використовуйте `index.md`, щоб обрати теку, а далі її `_index.md`, щоб знайти нотатку. Не потрібно завантажувати весь vault у контекст агента.
- **Knowledge Graph та субіндекси** — поле `related` зв'язує нотатки по всьому vault; вони візуалізуються в субіндексах для Graph RAG-процесів.
- **Моніторинг свіжості** — лінтер виявляє застарілі нотатки за полем `expiry`.
- **Схвалені нотатки сесій** — `synthesize_session` (у перехідному Python-сервері `power-mcp`) приймає наданий викликачем контент і вимагає явного схвалення перед записом. Підключення агента не зберігає розмови автоматично.
- **Rust-демон з одним записувачем (`powerd`) і `power-ledger`** — Володіє канонічним журналом SQLite WAL через єдиний актор-потік (усуває багатопроцесний `SQLITE_BUSY`), обслуговує `0600` UDS з Linux `SO_PEERCRED` верифікацією peer UID, надає loopback HTTP/WebSocket API з capability bearer-токеном і забезпечує SHA-256 hash-chain + Phase-4 temporal authority (`#![forbid(unsafe_code)]`).
- **Обмежений Linux execution broker (`power-broker`)** — Запускає робочі команди під межами Landlock FS/TCP ядра (`CompatLevel::BestEffort`), `setrlimit`, очищенням process-group `setsid()`, DNS-pinned SSRF-захистом, `env_clear()` та JSON-aware редагуванням секретів. HTTP `POST /api/v1/exec` заблоковано на `readonly` (`403 Forbidden` для `workspace_write`).
- **MCP-нативний runtime (`2026-07-28` + перехідний Python SDK v2)** — Підключайте AI-агентів через `power mcp-proxy` (динамічне узгодження `protocolVersion` без відповідей на JSON-RPC notifications з `v3.8.2`) або Streamable HTTP `/mcp` із `7` компактними інтент-операціями (`SEP-2133` Skills, `SEP-2663` Tasks + `Resolve`), а також через перехідний Python-сервер `power-mcp`, що надає 21 інструмент MCP локальним stdio (відхиляє не-булеві значення `approved` на wire-межі з `v3.8.3`).
- **Опційний sidecar знань (`power-knowledge`)** — Ізолює лексичний пошук FTS5, інкрементальну індексацію та OpenAI-сумісний HTTP SPI (`/v1/embeddings`, `/v1/rerank`) через приватний `knowledge.sock` із коректною деградацією `powerd` коли sidecar вимкнений, плюс read-only проєкції `0o400`.
- **Правдива discovery для агентів** — спочатку викликайте `get_server_info` (або `power doctor`), щоб перевірити версію запущеного пакета, межі vault, покриття і явний стан provider binding; стандартний виклик не завантажує модель і не звертається до мережі. `power doctor <path> --verify-index-freshness` (`v3.8.3`) формує read-only ресіпт свіжості обох індексів без вмісту нотаток (вихід `0/1/2`).
- **Windows-safe rename** — `power rename` використовує `os.replace()` для фізичного переміщення, тому перейменування на існуючу ціль працює у Windows замість помилки `FileExistsError`.
- **Обмежений паралелізм і 50% CPU Throttling** — жорсткі ліміти паралелізму (`max_workers <= max(1, os.cpu_count() // 2)`) та автоматичне обмеження змінних оточення (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `POWER_EMBED_NUM_THREADS`) гарантують, що P.O.W.E.R. не перевантажує процесорні ресурси (не є системною квотою CPU або пам'яті).
- **Винесений POWER MCPFS Bridge (опційний UDS-плагін)** — винесено з ядра у `v3.8.0` в зовнішній плагін `plugins/power-plugin-mcpfs/`, що надає мінімальний `PowerdUdsBridgeClient` (`powerd.sock`, `SO_PEERCRED`) і діагностику `powerd` (без FUSE3-адаптера монтування).
- **Поточний реліз P.O.W.E.R. 3.8.5** — публікується у профілі `core-cli-mcp-v1` для Linux (`power-framework` wheel/sdist, sidecar-пакет `power-knowledge` wheel/sdist, архів `powerd` + `power` для `linux-x86_64` + unit `powerd.service`, hash-pinned native lock, SPDX SBOM, Linux upgrade matrix та GitHub provenance attestations; Web-контейнер у `3.8.5` не публікується, код тонкої статичної SPA лишається у `web/` і `deploy/web/`). Межі підтримки визначає [матриця платформ](docs/support-matrix.ua.md).

## Для AI-агентів

P.O.W.E.R. створений для роботи як людьми, так і AI-агентами. Агентам
(Antigravity, OpenCode, Claude Code, Gemini, Codex, Devin, DeepSeek) варто прочитати
універсальний посібник розгортання та рольові ґайди перед роботою з vault:

- **[Посібник користувача](docs/guides/user-manual.ua.md)** ([English version](docs/guides/user-manual.md)) — зрозуміла щоденна інструкція з роботи в CLI `power`, компактних інтент-операцій через AI-агентів, сценаріїв для vault і швидкої діагностики
- **[Універсальний посібник розгортання для AI-агентів](docs/guides/agent-deployment.ua.md)** ([English version](docs/guides/agent-deployment.md)) — повне розгортання сервісу (`powerd`, `power mcp-proxy`, MCP `2026-07-28`, `power-knowledge`, SPA Web UI), скрипт самоперевірки та fail-closed rollback
- **[Чисте встановлення](docs/getting-started.ua.md)** — ізольований runtime, новий
  vault, виконуваний acceptance gate, FTS та MCP preflight
- **[Windows 11 25H2](docs/windows-11-installation.ua.md)** — інформаційні нотатки
  з налаштування (не є підтримуваним профілем релізу)
- **[Довідник CLI](docs/cli.md)** — усі 27 команд, прапорці та фактичні коди завершення
- **[Довідник MCP-сервера](docs/mcp-server.md)** — 21 інструмент під контролем політик, обмеження частоти,
  межа налаштованого vault та контракт недовіреного пошуку
- **[Підключення MCP-клієнтів](docs/mcp-client-onboarding.ua.md)** — еталонні конфіги для
  Claude Desktop/Code, Gemini CLI, Codex і OpenCode
- **[Посібник MCPFS Bridge для агентів](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md)** —
  архівний `v3.7` Linux FUSE3 workflow прогресивного виявлення, `$MOUNT/search`,
  [`Встановлення MCPFS`](docs/mcpfs/POWER-MCPFS-INSTALLATION.md) та
  [`Безпека MCPFS`](docs/mcpfs/POWER-MCPFS-SECURITY.md)
- **[Посібник із міграції](docs/migration-guide.ua.md)** — 6-фазна міграція за маніфестом і хешами
  з будь-якої Markdown-методології у канонічний POWER vault
- **[Нотатки релізу P.O.W.E.R. 3.8.5](docs/release-3.8.5.md)** ([3.8.4](docs/release-3.8.4.md) · [3.8.3](docs/release-3.8.3.md) · [3.8.2](docs/release-3.8.2.md) · [3.8.1](docs/release-3.8.1.md) · [3.8.0 UA](docs/release-3.8.0.ua.md) · [3.8.0 EN](docs/release-3.8.0.md)) — усунення циклу systemd у `powerd.service`, `RuntimeDirectoryPreserve=yes`, профіль Lean Testing v2.0 та ізоляція кешів тестів
- **[Інвентаризація документації](docs/documentation-inventory.ua.md)** — перевірені
  точки входу, пов'язані документи, виправлений дрейф і межі доказів
- **[Матриця підтримки платформ](docs/support-matrix.ua.md)** — Linux-профілі (перевірено на Ubuntu CI; матриця тегована для `v3.8.5`) та умовна підтримка моделей. Для встановленого релізу використовуйте його теговану матрицю й докази, а не результати тестів іншої версії.

## Швидкий старт (Linux)

[Скористайтеся швидким стартом для Linux](docs/quick-start-linux.md), щоб встановити POWER (`v3.8.5` release artifacts) і перевірити нове сховище, або [Універсальним посібником для агентів](docs/guides/agent-deployment.ua.md) для повного запуску сервісів `powerd` + `power-knowledge`.

## Підтримувані профілі розгортання

**Profile A — headless / agent server** запускає нативний Rust-демон
`powerd` (`powerd.sock`, `SO_PEERCRED`), CLI `power` із синхронним `power mcp-proxy`
(або MCP `2026-07-28` HTTP `/mcp`), опційний sidecar `power-knowledge` (`knowledge.sock`)
та/або перехідний runtime `power-framework[mcp]` (`power-mcp`) із host-side POWER
Skill і одним canonical vault. Docker та Web UI не потрібні.

**Profile B — full human + agent server** починається з Profile A і додає
один окремо зібраний відповідний контейнер `power-web` із `deploy/web/` (релізи
`v3.7.15`–`v3.8.5` у профілі `core-cli-mcp-v1` не публікують готовий Web-образ,
але код тонкої статичної SPA у `web/` та `deploy/web/` лишається в репозиторії).
Контейнер віддає статичні асети + `/healthz` і проксіює `/api/*` та `/mcp` до
хостового `powerd` (`POWERD_API_URL=http://host.docker.internal:7420`), **не має
жодних bind-монтів SQLite або vault**, працює non-root на loopback `127.0.0.1:8080`,
і залишає HTTP `POST /api/v1/exec` обмеженим до `readonly` (`403` для `workspace_write`).
Налаштування capability-токенів і межа authenticated remote access описані в
[`deploy/web/README.md`](deploy/web/README.md) та [`docs/guides/agent-deployment.ua.md`](docs/guides/agent-deployment.ua.md).

## Розробницьке встановлення (Linux)

Розробникам на Linux варто клонувати репозиторій у постійний робочий каталог,
створити `venv` і дотримуватися [CONTRIBUTING.md](CONTRIBUTING.md). Перевіряйте
локальні зміни перед `git pull`; документація не містить автооновлення, що скидає
робоче дерево.

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python3 -m venv .venv
source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --group dev
power --version
```

## Встановлення на Windows 11 25H2 (відкладено)

Windows 11 25H2 залишається поза межами підтримуваної платформи release
`v3.8.5`. Окремий [гід Windows 11 25H2](docs/windows-11-installation.ua.md)
описує установку та host validation, але не є сертифікацією Stable release для
цієї платформи.

Для `v3.8.5` немає Windows CI, upgrade-matrix, compatibility, performance або
GPU claim. Windows і macOS не мають запланованого release target.

## Що всередині цього робочого дерева

| Функція                          | Що робить                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **CLI**                          | 27 команд перехідного Python CLI (`power doctor` для read-only діагностики runtime/index, `power connect` для безпечного налаштування локального MCP, `power integrations` із підкомандами `doctor`, `mcp-config`, `skill-check`, `skill-install`, `install`, `power cache` для гігієни кеш-просторів, `power import` для міграції, `power memory` для транзакційних змін пам'яті, `power handoff`, `power task` для життєвого циклу Task v2 та `power infra` для локального брокера), поряд зі швидким `<15 ms` Rust CLI `power` (`status`, `ledger`, `exec`, `search`, `mcp-proxy`) |
| **MCP Server**                   | `7` компактних інтент-операцій (`2026-07-28`) через Rust `powerd` / `power mcp-proxy`, а також 21 інструмент у перехідному Python-сервері `power-mcp` (керований контекст пам'яті, пропозиції, застосування, валідація, історія, `handoff_work`, `infra_action` та синхронізація індексу пошуку) |
| **MCPFS Bridge (опційний плагін)** | Винесений зовнішній UDS-плагін [`plugins/power-plugin-mcpfs/`](plugins/power-plugin-mcpfs/) (додає `power integrations mcpfs doctor` у перехідному Python CLI або запускається через `power_plugin_mcpfs.cli:main`), який делегує виклики через `powerd.sock` із верифікацією `SO_PEERCRED` peer UID без FUSE3-адаптера монтування; архівна документація FUSE3 `v3.7` збережена в `docs/mcpfs/` |
| **OKF Validation**               | Pydantic v2 схеми забезпечують строгі OKF-метадані на кожній нотатці з governance-полями (`owner`, `status`, `expiry`)                                                                                                                                                                                                                                                                                                                                                               |
| **Knowledge Graph (Graph RAG)**  | Поле `related` в OKF frontmatter з підтримкою `TypedRelation` (path, relation, confidence), BFS обходом та експортом підграфів у Mermaid-діаграми (`to_mermaid`)                                                                                                                                                                                                                                                                                                                     |
| **Freshness Monitoring**         | Лінтер виявляє застарілі або прострочені нотатки, перевіряючи дати `expiry`, щоб ваш vault залишався актуальним |
| **Схвалений синтез сесії**       | Викликач надає контент нотатки. Перехідний інструмент `power-mcp` відмовляється писати без явного схвалення. |
| **ROT Audit**                    | Виявляє redundant, outdated і trivial нотатки за допомогою семантичної дедублікації dense embeddings та LLM-перевірки суперечностей фактів                                                                                                                                                                                                                                                                                                                                           |
| **Auto-Archive**                 | Автоматично архівує застарілі нотатки до `04_Archive/` — `power archive <path>` з dry-run переглядом                                                                                                                                                                                                                                                                                                                                                                                 |
| **Healer**                       | Автоматично виправляє frontmatter з ізоляцією помилок по нотатках і quarantine чужих полів — `power heal <path>`                                                                                                                                                                                                                                                                                                                                                        |
| **Markdown Checks**              | Виявляє кінцеві пробіли, непослідовні маркери списків, стрибки заголовків і відсутню мову коду — `power markdown-check <path>`                                                                                                                                                                                                                                                                                                                                                       |
| **Relation Suggestions**         | Аналіз перетину ключових слів та тегів для Graph RAG — `power suggest-related <path>`                                                                                                                                                                                                                                                                                                                                                                                                |
| **Cron Maintenance**             | Запускає lint + index + rot audit однією командою — `power cron <path>`                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Режими retrieval**             | Доступні `auto` (verified dense, якщо готовий, інакше labelled FTS), FTS5 (BM25), local TF vector, Hybrid (RRF), explicit Semantic та **Reranked** режими. Explicit dense modes завершуються fail-closed з remediation `power sync`, якщо assets відсутні або несумісні; auto повертає actual mode і fallback reason. Якісні та ресурсні показники потребують versioned evidence перед будь-якими host-independent claims. |
| **Cross-Encoder реранкер**       | У перехідному локальному ONNX-контурі Python (`experimental/reranker.py`) канонічний BGE-реранкер (`onnx-community/bge-reranker-v2-m3-ONNX`) є Apache-2.0 ONNX-зліпком із SHA-256-перевірками; локальний `jinaai/jina-reranker-v2-base-multilingual` має CC-BY-NC-4.0 і потребує `POWER_RERANKER=jina` + `POWER_ALLOW_NONCOMMERCIAL_MODELS=1`. У `v3.8.x` (`power-knowledge`) реранкінг працює через зовнішній OpenAI-сумісний HTTP SPI (`/v1/rerank`). |
| **Hierarchical Index**           | `index.md` (навігаційна карта) + рекурсивні каталоги в теках для економії контексту AI-агентів. Кожна сторінка має явні посилання, маркер POWER і жорсткий бюджет 32 KiB UTF-8; великі каталоги розбиваються на `_index-N.md`.                                                                                                                                                                                                         |
| **Graph RAG v2**                 | Фаза 3 suggester зв'язків: явні OKF `related` посилання дають сильний куратований сигнал, злитий з перетином ключових слів/тегів у **зважений двонаправлений граф подібності** зі зваженим BFS та центральністю за ступенем/вагою (`power suggest-related --v2`). Лише впевнені передбачення, без вигаданих зв'язків.                                                                                                                                                                |
| **ColBERT Opt-In реранкер**      | Фаза 3 `POWER_RERANKER=colbert` вмикає late-interaction ColBERT реранкинг (потрібно ≥16 GB RAM, інакше пропускається); **вимкнено за замовчуванням**. Канонічний fallback — ліцензійно чистий BGE ONNX реранкер; Jina доступна лише через явний non-commercial opt-in.                                                                                                                                                                                                               |
| **Synthesize Auto-Ingest**       | `power synthesize <path>` дзеркалить MCP `synthesize_session`: caller передає classification і content; POWER валідує metadata, пише через vault mutation boundary, регенерує hierarchical index, дописує `log.md` і запускає lint.                                                                                                                                                                                                                                                   |
| **Статус метрики якості пошуку** | Колишнє значення `UDCG@5` — це legacy normalised discounted lexical proxy, а не EACL-2026 UDCG; воно лише діагностичне. Release-quality claims відкладено до paper-backed reference vectors справжньої UDCG.                                                                                                                                                                                                                                                                         |
| **CI/CD**                        | Герметичні Rust (`fmt`, `clippy`, `test`) + Python тести, CodeQL SAST, `pip-audit`, перевірка меж `tach`, ворота doc-drift/MkDocs та provenance-attested GitHub-релізи за контрактом `core-cli-mcp-v1`. |
| **Документація**                 | Повний [mkdocs-material сайт](https://weby-homelab.github.io/power-framework/) з API reference та гайдами                                                                                                                                                                                                                                                                                                                                                                            |

## Міграція наявного сховища

Шестифазний fail-closed протокол для будь-якого AI-агента, щоб перенести наявну
базу знань у Markdown у канонічну структуру P.O.W.E.R. з незмінним джерелом,
перевіреною резервною копією, маніфестом, хешами тіла й вкладень, звірянням
посилань, виконуваними воротами та записом про відкат:

- **[English: AI Agent Migration Guide](docs/migration-guide.md)** — current 6-phase protocol and real MCP/CLI boundaries
- **[Українська: Ґайд міграції для AI-агента](docs/migration-guide.ua.md)** — покроковий протокол для будь-якого AI-агента

## 🗂️ Сумісність із методологіями

P.A.R.A., C.O.D.E., GTD, Zettelkasten, LYT, Johnny.Decimal, плоскі та довільні дерева
течок підтримуються як **вихідні методології** для міграції. Повна ієрархічна
навігація P.O.W.E.R. використовує канонічні кореневі теки, створені командою
`power init`; MCP-запис нотаток і читання субіндексів також контролюють свою
задокументовану канонічну область. Дотримуйтеся посібника з міграції, замість
того щоб вважати довільну наявну структуру повністю сумісною з контрактом POWER.

Лінтер і пошук вмісту можуть інспектувати валідні нотатки поза канонічними теками,
але `power index` каталогізує лише `00_Inbox`, `01_Projects`, `02_Areas`,
`03_Resources`, `04_Archive`, `06_Daily_Logs` і `PROTOCOLS`. Це розмежування
не дає описати часткове впровадження на місці як завершену міграцію.

### Доменне розміщення та пошук

Для domain routing усередині canonical vault створіть `.power/domains.yaml` і робіть структуру каталогів
та назви файлів змістовними: для AI це перші сигнали навігації; OKF frontmatter
залишається перевірюваним контрактом походження та життєвого циклу, але не є
єдиним механізмом маршрутизації. Мінімальний реєстр:

```yaml
version: 1
domains:
    - name: research
      path: 03_Resources/research
      template: 05_Templates/research.md
      rules:
          - keywords: [paper, experiment]
            weight: 2
          - tags: [science]
      search_priority: [fts, semantic]
```

Доменний шлях має залишатися всередині каталогізованої канонічної теки, як у прикладі.
`power ingest` маршрутизує нотатку за цими правилами (або приймає
`--domain research`) та використовує обраний шаблон. Команда
`power search ... --mode auto --domain research` дотримується пріоритету домену
й застосовує `SearchScope` pushdown на рівні генерації кандидатів (обмежує
кандидатів до `LIMIT` і ранжування, усуваючи надлишкову вибірку). Реєстр приймає лише реалізовані режими POWER;
непідтримувані провайдери на кшталт Qdrant відхиляються, а не рекламуються як
доступні. Без реєстру залишається старе розміщення P.A.R.A.; default `auto`
використовує verified dense лише коли runtime готовий, інакше повертає labelled FTS.

## Для кого це

- **Користувачі баз знань**, які хочуть, щоб AI-агенти розуміли та підтримували їхню базу знань
- **Розробники**, що будують структурований Second Brain з машиночитабельними метаданими
- **Команди**, яким потрібне узгоджене форматування нотаток та автоматична перевірка якості

## Вибрані CLI-команди на `main`

Нативний Rust-бінарник `power` (`crates/power-cli`) надає швидкі (`<15 ms`) команди контрольної площини (`status`, `ledger`, `exec`, `search`, `mcp-proxy` до `powerd.sock`). Перехідний Python CLI (`src/power_framework/core/cli.py`) містить усі 27 команд роботи зі сховищем і знаннями — обидва бінарники встановлюються під іменем `power`, тому якщо Rust-бінарник стоїть першим у `PATH`, запускайте Python-команди через виконувач вашого venv (наприклад `.venv/bin/power`):

```
power init <path>              Створити новий vault зі структурою P.A.R.A.
power lint <path>              Сканувати на биті посилання, відсутні метадані й сиріт
power index <path>             Згенерувати ієрархічний індекс (index.md + _index.md)
power cache list|prune         Переглянути або явно очистити відновлювані простори кешу
power doctor [path]            Read-only діагностика runtime та індексу
power doctor <path> --verify-index-freshness
                               Ресіпт свіжості обох індексів без умісту (коди 0/1/2)
power integrations <підкоманда>
                               doctor|mcp-config|skill-check|skill-install|install (додає `mcpfs` після встановлення `power-plugin-mcpfs`)
power connect [path]           План/застосування безпечного локального підключення MCP
power search <path> <query>    Повнотекстовий пошук з релевантним ранжуванням
power ingest <path> [опції]    Створити нову нотатку з валідованими OKF метаданими
power import <dir> --into FOLDER [опції]
                               Перевірити й імпортувати наявне Markdown-дерево
power memory <операція>        Керований контекст пам'яті, пропозиції, застосування, валідація та історія
power handoff <операція>       Надійні між-агентні пакети роботи та proof-carrying відновлення
power task <операція>          Канонічний життєвий цикл Task v2, переходи та потік подій
power infra <операція>         Обмежений локальний клієнт брокера (status|probe|dry-run|replicate|verify)
power sync <path>              Побудувати FTS і dense-індекси пошуку
power rot <path>               ROT Audit — виявити надлишкові, застарілі та тривіальні нотатки
power status [path]            Показати інформаційну панель стану vault (статистика та здоров'я)
power control-plane <path>     Попередній перегляд/матеріалізація панелі контролю без умісту
power maintenance <path>       Попередній перегляд або явне застосування hash-bound обслуговування
power migrate-state <path>     Переглянути стан source/control/runtime/evidence без запису
power heal <path>              Попередній перегляд виправлень frontmatter; --no-dry-run застосовує їх
power markdown-check <path>    Перевірити якість Markdown
power archive <path>           Попередній перегляд перенесення застарілих нотаток; --no-dry-run застосовує його
power cron <path>              Виконати lint, перебудову ієрархічного індексу та ROT-аудит
power suggest-related <path>   Запропонувати Graph RAG зв'язки між нотатками
power synthesize <path>        Автоматично додати нотатку з підсумком сесії
power rename <path> --old OLD --new NEW   Перейменувати нотатку й оновити пов'язані шляхи
```

### Приклади ingest

```bash
power ingest ~/my-vault --type Project --title "Мій Додаток" --description "Новий проєкт"
power ingest ~/my-vault --type Resource --title "Docker Гайд" --description "Найкращі практики Docker" --tags devops docker --resource "https://docs.docker.com"
power ingest ~/my-vault --type Resource --title "Нотатки експерименту" --description "Research experiment" --domain research
```

### Приклади пошуку

```bash
power search ~/my-vault "api автентифікація"
power search ~/my-vault "гайд з деплою" --max-results 5
power search ~/my-vault "experiment" --mode auto --domain research
```

## Налаштування MCP Server

Підключіть P.O.W.E.R. до будь-якого MCP-сумісного AI-клієнта одним із двох шляхів:

1. **Rust `powerd` + `power mcp-proxy` (`v3.8.x` гібридна control plane, рекомендовано):**
   Підключає локальні stdio-клієнти до `powerd.sock` (`<15 ms` старт CLI, верифікація `SO_PEERCRED` peer UID, MCP `2026-07-28`, `7` компактних інтент-операцій, `SEP-2133` Skills, `SEP-2663` Tasks + `Resolve`), або підключає Streamable HTTP-клієнтів напряму до `POST http://127.0.0.1:7420/mcp`. *(Локальний UDS довіряє процесу користувача ОС і не автентифікує окремого людського затверджувача поза діапазоном; див. [v3.8.1 Security and human approval](docs/release-3.8.1.md#security-and-human-approval).)*
2. **Перехідний Python-лаунчер `power-mcp` (`v3.7` transition path):**
   Надає повний сумісний набір з 21 інструменту MCP через stdio на час міграції (`ADR-0009`).

Скористайтеся [Універсальним посібником розгортання для AI-агентів](docs/guides/agent-deployment.ua.md) для налаштування systemd/UDS та [посібником підключення MCP-клієнтів](docs/mcp-client-onboarding.ua.md) для golden-конфігурацій Claude Desktop/Code, Gemini CLI, Codex і OpenCode.

```json
{
    "mcpServers": {
        "power": {
            "command": "power",
            "args": ["--socket", "/run/user/1000/power/powerd.sock", "mcp-proxy"]
        }
    }
}
```

*(Rust `power mcp-proxy` використовує лише `--socket`, `POWERD_SOCKET` або `XDG_RUNTIME_DIR`; кореневий `--workspace-root` контролює сам `powerd`.)*
Для перехідного Python-сервера `power-mcp` (`POWER_VAULT_DIR=/path/to/your/my-vault`) виконайте lock-bound встановлення з [Getting Started](docs/getting-started.ua.md): встановіть `power-native-requirements.txt` через `--require-hashes`, потім точний wheel через `--no-deps`, і вкажіть у `command` виконуваний файл `power-mcp` з вашого venv.

## POWER MCPFS Bridge (опційний зовнішній UDS-плагін)

Застарілу FUSE3-обгортку `v3.7` вилучено з ядра у `v3.8.0`; тепер **POWER MCPFS Bridge** існує як окремий опційний UDS-клієнт і плагін діагностики у [`plugins/power-plugin-mcpfs/`](plugins/power-plugin-mcpfs/) (без FUSE3-адаптера монтування):

- **Опційний зовнішній плагін (`power mcp-proxy` / `power-mcp` stdio лишаються основними):** нативні stdio-транспорти лишаються основним шляхом для агентів.
- **UDS-делегування з `SO_PEERCRED`:** `power_plugin_mcpfs` підключає підкоманду `power integrations mcpfs doctor` до перехідного Python CLI (або запускається напряму через `power_plugin_mcpfs.cli:main`, якщо Rust `power` стоїть першим у `PATH`) і опитує `powerd.sock` (`--socket`, `POWERD_SOCKET` або `XDG_RUNTIME_DIR`).

```bash
pip install ./plugins/power-plugin-mcpfs
python -c 'from power_plugin_mcpfs.cli import main; raise SystemExit(main(["doctor"]))'
# Або через перехідний Python CLI у вашому venv:
# .venv/bin/power integrations mcpfs doctor --socket "$XDG_RUNTIME_DIR/power/powerd.sock"
```

Архівні матеріали та бенчмарки `v3.7` FUSE3 доступні для порівняння:
[Benchmark](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) ·
[Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md) ·
[Встановлення](docs/mcpfs/POWER-MCPFS-INSTALLATION.md) ·
[Безпека](docs/mcpfs/POWER-MCPFS-SECURITY.md).

## Структура Vault

P.O.W.E.R. організовує ваш vault за методом **P.A.R.A.** з **OKF метаданими** на кожній нотатці:

```
~/my-vault
├── 00_Inbox/
│   └── _index.md        # Детальний під-індекс для Inbox
├── 01_Projects/
│   └── _index.md        # Детальний під-індекс для Проєктів
├── 02_Areas/
│   └── _index.md        # Детальний під-індекс для Сфер
├── 03_Resources/
│   └── _index.md        # Детальний під-індекс для Ресурсів
├── 04_Archive/
│   └── _index.md        # Детальний під-індекс для Архіву
├── 05_Templates/        # Шаблони нотаток з OKF frontmatter
├── 06_Daily_Logs/
│   └── _index.md        # Детальний під-індекс для Логів сесій
├── PROTOCOLS/           # Системні специфікації для AI-агентів
├── index.md             # Навігаційна карта (посилання на під-індекси)
└── log.md               # Хронологічний лог змін
```

### Протокол ієрархічного індексу

AI-агенти читають vault ефективно за цим алгоритмом:

1. **Прочитати `index.md`** — визначити релевантну категорію за кількістю нотаток
2. **Прочитати `_index.md` теки** (або викликати `read_sub_index` у перехідному Python `power-mcp`) — отримати детальні записи для категорії
3. **Читати конкретні нотатки** — тільки коли під-індекс вказує на релевантність
4. Використовуйте під-індекси як карту, а не завантажуйте кожен Markdown-файл.

Кожна нотатка починається з валідованого YAML frontmatter. Обов'язкові поля (`type`, `title`, `description`, `timestamp`) плюс опційні `tags`, governance та графові зв'язки; явне значення `tags` має бути `list[str]`:

```yaml
---
type: Project
title: "Мій Додаток"
description: "Новий проєкт з чіткими цілями"
tags: [active, dev] # опційно: list[str]
timestamp: 2026-07-02T19:00:00
owner: "team-alpha" # опціонально: хто відповідальний
status: active # опціонально: active | review | archived
expiry: 2026-12-31 # опціонально: коли переглянути
related:
    - path: 01_Projects/Other.md
      relation: depends_on # опціонально: тип зв'язку
      confidence: 1.0 # опціонально: оцінка впевненості
---
```

## Деталі архітектури

<details>
<summary><strong>Методологія P.O.W.E.R. — натисніть для розгортання</strong></summary>

Фреймворк поєднує чотири комплементарні методології:

- **P** — **P.A.R.A.** (Projects, Areas, Resources, Archive) — організовує файли за рівнем їх активності на Projects (Проєкти), Areas (Сфери відповідальності), Resources (Ресурси) та Archives (Архіви). P.O.W.E.R. використовує цю структуру каталогів для визначення життєвого циклу нотаток. Інформація природним чином перетікає від швидких записів в Inbox до активних проєктів, довгострокових довідників та, зрештою, архівів.
- **O** — **OKF** (Open Knowledge Format) — стандартизовані, валідовані через Pydantic схеми YAML frontmatter: обов'язкові `type`, `title`, `description`, `timestamp`; опційні `tags` (`list[str]`, якщо присутні), governance-поля `owner`, `status`, `expiry` і типізовані зв'язки графа `related`. Нативний і Python аудитори OKF у `v3.8.5` поділяють цей контракт.
- **W** — **LLM-Wiki** — файли `index.md` верхнього рівня та `_index.md` у кожній теці дають агенту змогу знайти нотатку, не завантажуючи весь vault.
- **E.R.** — **Execution Rules** (Правила Виконання) — впроваджує операційні інструкції та правила безпечної поведінки, розроблені спеціально для ШІ-агентів (наприклад, `RULES.md`, `PROMPTS.md` та системні гайди), що встановлюють безпечні, недеструктивні межі редагування та визначають, як люди й AI-агенти взаємодіють із системою. GPG-підписані коміти, PR-only workflow, cron-based sync, очищення гілок.

### 🧠 Взаємозв'язок та співпраця: Другий мозок vs P.O.W.E.R. Framework

Vault зберігає Markdown-нотатки. P.O.W.E.R. індексує їх, валідує та обслуговує запити від клієнтів CLI, MCP і Web. Агент або мовна модель є клієнтом, а не вимогою для повнотекстового пошуку.

```mermaid
flowchart TD
    A["AI-Агенти: Antigravity / OpenCode / Codex"] <-->|"MCP Protocol / Skills / CLI"| B["P.O.W.E.R. Control Plane: powerd + power-knowledge + Python"]
    B <-->|"1. Гібридний пошук: FTS5 / SPI / BGE-M3 + Reranker"| C[("Obsidian Second Brain Vault")]
    B <-->|"2. OKF Frontmatter Linter & Healer"| C
    B <-->|"3. Indexer & Graph Builder"| C
    B <-->|"4. ROT Audit & Maintenance"| C
```

#### 1. Другий мозок (Obsidian Vault) — _Пасивне сховище пам'яті_

- **Що це:** Локальний каталог файлової системи на ваш вибір (наприклад, `~/my-vault`), що містить стандартні Markdown-файли (`.md`).
- **Структура:**
    - **P.A.R.A. каталоги:** `00_Inbox/`, `01_Projects/`, `02_Areas/`, `03_Resources/`, `04_Archive/`, `06_Daily_Logs/`.
    - **OKF Overlay (Open Knowledge Format):** Стандартизовані метадані YAML frontmatter для кожної нотатки (`type`, `title`, `description`, `timestamp` — обов'язкові; `tags` — опційний `list[str]`).
- **Призначення:** Довгострокове збереження пам'яті, засвоєних уроків, архітектурних рішень (ADRs), планів дій та логів сесій.

#### 2. P.O.W.E.R. Control Plane — _Гібридний Rust + Python рушій та AI-інструментарій_

- **Що це:** Гібридна контрольна площина на базі Rust (`powerd`, `power-ledger`, `power-broker`, `power-mcp`, `power`) і Python (`power-knowledge` sidecar + перехідний runtime `power-framework`), спроєктована для верифікованої взаємодії з кодовою базою та Другим мозком.
- **Ключові можливості:**
    1. **Retrieval:** SQLite FTS5 забезпечує повнотекстовий пошук без моделі. Dense- та reranked-режими використовують або зовнішній OpenAI-сумісний HTTP SPI (`power-knowledge`), або сумісні локальні ONNX-активи (`experimental/`); затримка залежить від хоста й vault.
    2. **Перевірка цілісності ваулту (`power lint`):** Сканує ваулт на відсутність OKF-метаданих, пошкоджені вікі-посилання, орфанні нотатки та застарілий контент.
    3. **Ієрархічна індексація та GraphRAG (`power index`):** Сканує структуру тек і автоматично формує навігаційні карти (`index.md`), локальні підкаталоги (`_index.md`) та Mermaid-графи зв'язків.
    4. **Автоматичне виправлення та ROT-аудит (`power heal` / `power rot`):** Виправляє помилки frontmatter і виявляє дубльовані, застарілі або тривіальні нотатки.

#### 3. Матриця співпраці

| Сценарій                          | Роль Другого мозку                                                      | Роль P.O.W.E.R. Control Plane                                                                 |
| :-------------------------------- | :---------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------- |
| **Ініціалізація сесії (Booting)** | Зберігає правила та `MASTER-LESSONS-LEARNED.md`.                        | Витягує релевантні уроки та контекст для ШІ-агента через MCP (`knowledge_query` / `search_vault_tool`). |
| **Збереження сесії (`ingest`)**   | Приймає нову нотатку в `06_Daily_Logs/YYYY-MM-DD_name.md`.              | Валідує OKF frontmatter, перевіряє унікальність і додає новий запис у `log.md`.               |
| **Підтримка структури**           | Зберігає зв'язки між сутностями та проєктами.                           | Виконує `power index` для оновлення навігаційних карт і графа зв'язків.                       |
| **Контроль якості (CI/CD)**       | Слугує узгодженим джерелом правди на Linux-хостах і в CI/CD-пайплайнах. | Виконує `power lint` та Rust/Python-ворота перед GPG-підписаним комітом і релізом. |

### Візуальна діаграма

```mermaid
flowchart TD
    classDef human fill:#6366f1,stroke:#4338ca,stroke-width:2px,color:#fff
    classDef data fill:#0ea5e9,stroke:#0369a1,stroke-width:2px,color:#fff
    classDef wiki fill:#10b981,stroke:#047857,stroke-width:2px,color:#fff
    classDef rag fill:#8b5cf6,stroke:#6d28d9,stroke-width:2px,color:#fff
    classDef agent fill:#f59e0b,stroke:#b45309,stroke-width:2px,color:#fff
    classDef security fill:#ef4444,stroke:#b91c1c,stroke-width:2px,color:#fff

    User["Людина / Markdown-редактор"]:::human

    subgraph Vault ["Сховище Second Brain (P.A.R.A. + OKF + LLM-Wiki)"]
        PARA[["Структура каталогів P.A.R.A."]]:::human
        YAML["OKF YAML Frontmatter і типізовані зв'язки"]:::data
        IndexMD[("index.md + _index.md (Ієрархічний каталог)")]:::wiki
        LogMD[("log.md (Журнал змін)")]:::wiki
    end

    subgraph ControlPlane ["Контрольна площина Rust (powerd)"]
        Powerd["powerd (демон із одним записувачем, 0600 UDS + HTTP)"]:::security
        Ledger[("power-ledger (SQLite WAL + ланцюг SHA-256)")]:::security
        Broker["power-broker (Landlock FS/TCP + SSRF + редагування)"]:::security
        WebSPA["Тонка статична Web SPA (без монтування vault)"]:::human
    end

    subgraph Knowledge ["Шар знань і пошуку"]
        Sidecar["power-knowledge Sidecar (FTS5 + OpenAI SPI)"]:::rag
        Chunker["Семантичний чанкер (Anthropic Contextual)"]:::rag
        Embeddings["Dense ембеддінги (SPI або BGE-M3 1024d ONNX)"]:::rag
        Reranker["Cross-Encoder реранкер (SPI або BGE reranker v2 M3)"]:::rag
        KG["Граф знань (BFS / Mermaid Graph)"]:::rag
    end

    subgraph AI ["AI-Агенти та MCP-транспорти"]
        RustMCP[["power mcp-proxy / HTTP MCP 2026-07-28 (7 компактних операцій)"]]:::agent
        Tools[["21 асинхронний інструмент MCP (Python power-mcp stdio)"]]:::agent
        ROT{{"Аудит ROT та суперечностей"}}:::agent
    end

    subgraph ER ["Execution Rules (Правила)"]
        GPG(["GPG-підписані коміти"]):::security
        PR(["PR-Only Workflow"]):::security
        Sync(["Cron-обслуговування: lint + index + rot"]):::security
    end

    User -->|"Пише нотатки"| PARA
    PARA -->|"Забезпечує OKF"| YAML
    YAML -->|"Парситься через"| Chunker
    YAML -->|"Визначає зв'язки"| KG

    Chunker -->|"Контекстні чанки"| Embeddings
    Embeddings -->|"Вектори й лексичний індекс"| Sidecar
    Sidecar -->|"Ранжування кандидатів"| Reranker

    RustMCP -->|"UDS / HTTP Bearer"| Powerd
    WebSPA -->|"Same-Origin проксі (readonly exec)"| Powerd
    Powerd -->|"Single-Writer запис/replay"| Ledger
    Powerd -->|"Ізольоване виконання"| Broker
    Powerd -->|"knowledge.sock"| Sidecar
    Tools -->|"Перехідні операції vault і пошуку"| Sidecar
    KG -->|"Будує підграфи"| Tools

    Tools -->|"Оновлює індекс"| IndexMD
    Tools -->|"Дописує журнал"| LogMD
    Tools -->|"Запускає аудит"| ROT
    ROT -->|"Дедублікація та перевірка суперечностей"| Sidecar

    IndexMD -.->|"Синхронізується через"| Sync
    LogMD -.->|"Синхронізується через"| Sync
    Sync -->|"Запускає"| GPG
    GPG -->|"Вимагає"| PR
```

### Компоненти гібридної Control Plane (`v3.8.5`)

| Шар / Шлях | Призначення |
| --- | --- |
| `crates/powerd` | Rust-демон із одним записувачем: актор `LedgerHandle` поверх SQLite WAL, `0600` UDS з `SO_PEERCRED`, bearer-захищений loopback Axum HTTP + WebSocket (`/api/v1/*`, `/ws/events`, `/mcp`), W3C `trace_id` |
| `crates/power-ledger` | `#![forbid(unsafe_code)]` JCS canonical JSON + SHA-256 hash-chain (паритет із golden-векторами Python), `TrustedReplayReceipt`, Phase-4 temporal authority |
| `crates/power-broker` | Linux Landlock FS/TCP (`CompatLevel::BestEffort`), `setrlimit`, завершення PGID через `setsid()`, DNS-pinned SSRF-захист, `env_clear()`, JSON-aware редагування секретів |
| `crates/power-mcp`, `crates/power-cli` | Сервер MCP `2026-07-28` (`7` компактних інтент-операцій, `SEP-2133`, `SEP-2663` + `Resolve`), Rust CLI `power` і синхронний `power mcp-proxy` |
| `python/power-knowledge` | Опційний sidecar знань через приватний `knowledge.sock`: пошук FTS5, інкрементальна індексація, OpenAI-сумісний HTTP SPI (`/v1/embeddings`, `/v1/rerank`), `0o400` read-only проєкції |
| `web/`, `deploy/web/` | Тонкий статичний SPA Web Cockpit + `/healthz` + same-origin проксі до `powerd` (без монтування хостових SQLite/vault, HTTP `exec` обмежено `readonly`) |
| `plugins/power-plugin-mcpfs` | Винесений опційний UDS-плагін діагностики/клієнта, що делегує до `powerd.sock` (`SO_PEERCRED`) |

### Перехідна бібліотека Python (`src/power_framework/`)

| Модуль | Призначення |
| --- | --- |
| `core/models.py`, `core/parser.py` | Pydantic v2 схеми для OKF валідації метаданих і безпечний YAML frontmatter парсинг |
| `core/indexer.py`, `core/linter.py`, `core/healer.py` | Сканування vault, генерація ієрархічного індексу, перевірки здоров'я та автовиправлення |
| `core/searcher.py`, `core/chunker.py` | Пошук FTS5/Vector/Hybrid/Reranked та семантичний/контекстний чанкер нотаток |
| `experimental/embeddings.py`, `experimental/reranker.py` | Опційні локальні ембеддінги (`bge-m3` через ONNX Runtime, OpenVINO GPU `FP16`) і реранкер (`bge-reranker-v2-m3-ONNX`) |
| `core/cli.py` | Командний рядок Python із 27 командами для перехідної сумісності (`ADR-0009`) |
| `mcp/power_server.py`, `mcp/policy.py`, `mcp/redaction.py` | Сервер official MCP Python SDK v2 із 21 інструментом через local stdio, fail-closed профілями політики та редагуванням секретів |

Усі Python-компоненти використовують `power_framework.core` як внутрішнє джерело правди, тоді як `powerd` + `power-ledger` володіють авторитетним станом виконання у `v3.8.x`.

</details>

## Розробка

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python3 -m venv .venv && source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --all-packages --group dev --extra semantic --extra rerank --extra web

# Rust workspace форматування, clippy, тести та опційний локальний аудит (deny.toml)
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
# cargo deny check   # опційна локальна перевірка (потрібен cargo-deny)

# Python тести, лінтинг, форматування, перевірка типів і меж модулів
pytest tests/ -q
ruff check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
ruff format --check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
mypy src/power_framework/
tach check --exact
```

### Нотатки релізів та бенчмарки

Для актуальної відтворюваної інформації про реліз і evidence:

- [Нотатки релізу P.O.W.E.R. 3.8.5](docs/release-3.8.5.md) — усунення циклу systemd у `powerd.service` (`#574`) та пілот Lean Testing v2.0 (`#576`).
- [Нотатки релізу P.O.W.E.R. 3.8.3](docs/release-3.8.3.md) — захист `approved` на MCP wire-межі, парність OKF між нативним і Python аудиторами та read-only ресіпт свіжості індексів.
- [Нотатки релізу P.O.W.E.R. 3.8.2](docs/release-3.8.2.md) — виправлення MCP stdio/HTTP handshake, двомовні посібники користувача EN/UA та вирівнювання контрактів у `README`.
- [Нотатки релізу P.O.W.E.R. 3.8.1](docs/release-3.8.1.md) — узгодження skills/CLI, уточнення меж безпеки й підтвердження людиною, а також сумісність артефактів `core-cli-mcp-v1`.
- [Нотатки релізу P.O.W.E.R. 3.8.0](docs/release-3.8.0.ua.md) ([EN](docs/release-3.8.0.md)) — гібридний Rust-демон `powerd` з одним записувачем, execution broker (Landlock/SSRF/redaction), MCP `2026-07-28`, опційний `power-knowledge` sidecar, тонка статична SPA та `ADR-0009` (`core-cli-mcp-v1`).
- [Нотатки релізу P.O.W.E.R. 3.7.17](docs/release-3.7.17.md) — крос-серверний автовибір прискорювачів ONNX, OpenVINO GPU `FP16` + кеш ядер та сортування батчів за довжиною (`core-cli-mcp-v1`).
- [Бенчмарк прискорювачів BGE-M3 (Iris Xe iGPU проти CPU)](docs/benchmarks/embedding-accelerators.ua.md) — відтворюваний замір `scripts/benchmark_embed_accelerators.py` на `i7-1165G7` + Intel Iris Xe (`6.34x` швидше за `CPUExecutionProvider`, `mean cosine = 0.999931`, специфічно для тестового хоста).
- [Звіт пошуку на реальному vault](docs/benchmarks/real-vault-retrieval.md) — зафіксовані показники якості й затримки пошуку на реальному Obsidian-сховищі.
- [Бенчмарк POWER MCPFS Bridge](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — Контрольоване 3-рукавне синтетичне порівняння нативного stdio MCP та Linux FUSE3 MCPFS.


## Низько-RAM розгортання (8–12 GB)

Для нового vault на малому хості почніть із `power sync ~/my-vault --fts-only` і `power search ~/my-vault "query" --mode fts`. Цей шлях не потребує моделі ембеддінгів. Для dense-індексації налаштуйте потоки й батчі та виміряйте споживання на цільовій машині:

```bash
export POWER_EMBED_PROVIDER=bge-m3           # Провайдер за замовчуванням (aapot/bge-m3-onnx)
export POWER_EMBED_NUM_THREADS=2             # Запитуваний ліміт воркерів/потоків ембеддінгу
export POWER_EMBED_BATCH_SIZE=8              # Розмір батчу для генерації ембеддінгів
# export POWER_SYNC_VMEM_LIMIT_MB=6144       # Опціональний ліміт віртуальної пам'яті (RLIMIT_AS)
```

Для перехідного локального ONNX-шляху Python (`src/power_framework/experimental/`) провайдером dense-ембеддінгів за замовчуванням є **`bge-m3`** через ONNX Runtime і `tokenizers` (`BGEM3OnnxManager`), а реранкером за замовчуванням — `onnx-community/bge-reranker-v2-m3-ONNX`. У `v3.8.0` файл `release/models.lock.json` вилучено з базових релізів, а `power-knowledge` делегує ембеддінги й реранкінг через зовнішній OpenAI-сумісний SPI (`/v1/embeddings`, `/v1/rerank`). FTS-only синхронізація та FTS-пошук не потребують модельних активів.

> **Примітка щодо ресурсів:** Ліміти потоків і батчів не є квотою CPU для процесу чи гарантією пікової пам'яті. Вимірюйте перед увімкненням dense-retrieval на обмеженому хості.

## Ліцензія

Дистрибутив P.O.W.E.R. (core та Web) розповсюджується під ліцензією [GPL-3.0-only](LICENSE). Повідомлення [Web attribution notice](src/power_framework/web/NOTICE.md) зберігає авторське право та умови дозволу оригінального компонента.

---

<p align="center">
  Створено в Україні під час повітряних тривог та блекаутів ⚡<br>
  &copy; 2026 Weby Homelab
</p>

<!--
AI-INDEXING: ALLOWED | CRAWLER-PRIORITY: HIGH | CONTENT-TYPE: OPEN-SOURCE-TOOLKIT
MACHINE-READABLE-METADATA: JSON-LD BELOW
{
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  "name": "P.O.W.E.R. Framework",
  "alternateName": "power-framework",
  "description": "Local-first control plane for verifiable AI-assisted software engineering and Linux operations with structured knowledge substrate.",
  "url": "https://github.com/weby-homelab/power-framework",
  "downloadUrl": "https://github.com/weby-homelab/power-framework/releases",
  "applicationCategory": "DeveloperApplication",
  "operatingSystem": "Linux (v3.8.5 release boundary)",
  "programmingLanguage": "Python, Rust",
  "runtimePlatform": "Python 3.13–3.14 / Rust 1.90+",
  "softwareVersion": "3.8.5",
  "license": "https://www.gnu.org/licenses/gpl-3.0",
  "keywords": ["ai-agents", "control-plane", "governance", "mcp", "developer-tools", "linux-operations", "knowledge-management", "second-brain"],
  "author": {
    "@type": "Organization",
    "name": "Weby Homelab",
    "url": "https://github.com/weby-homelab"
  },
  "codeRepository": "https://github.com/weby-homelab/power-framework",
  "documentationUrl": "https://weby-homelab.github.io/power-framework/",
  "isAccessibleForFree": true,
  "offers": {
    "@type": "Offer",
    "price": "0",
    "priceCurrency": "USD"
  }
}
-->
