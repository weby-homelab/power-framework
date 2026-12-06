<p align="center">
  <a href="README.md">ENG</a> | <b>UKR</b>
</p>

# P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane

**Шукайте у локальному Markdown-сховищі, відкривайте джерело за результатом і діліться тими самими нотатками з людиною або AI-клієнтом.**

У Linux використовуйте CLI `power` або підключіть клієнт до `power-mcp` через stdio. Для браузерного інтерфейсу повне розгортання додає відповідний Docker-образ Web; обидва варіанти використовують те саме ядро й той самий vault.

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

**Почніть тут:** [Встановлення на Linux](docs/quick-start-linux.md) · [Підключення MCP-клієнта](#налаштування-mcp-server) · [Запуск Web UI у Docker](#підтримувані-профілі-розгортання).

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
    G[Ціль] --> E[Доказ]
    E --> P[План]
    P --> A[Перевірка повноважень]
    A --> Act[Дія брокера]
    Act --> V[Врата верифікації]
    V --> R[Квитанція]
    R --> S[(Канонічний стан)]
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
- **Схвалені нотатки сесій** — `synthesize_session` приймає наданий викликачем контент і вимагає явного схвалення перед записом. Підключення агента не зберігає розмови автоматично.
- **MCP-нативний runtime** — 21 інструмент доступний MCP-сумісним AI-клієнтам через офіційний MCP Python SDK v2.
- **Правдива discovery для агентів** — спочатку викликайте `get_server_info`, щоб перевірити версію запущеного пакета, межі vault, покриття і явний стан provider binding; стандартний виклик не завантажує модель і не звертається до мережі.
- **Windows-safe rename** — `power rename` використовує `os.replace()` для фізичного переміщення, тому перейменування на існуючу ціль працює у Windows замість помилки `FileExistsError`.
- **Обмежений паралелізм і 50% CPU Throttling** — жорсткі ліміти паралелізму (`max_workers <= max(1, os.cpu_count() // 2)`) та автоматичне обмеження змінних оточення (`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `POWER_EMBED_NUM_THREADS`) гарантують, що P.O.W.E.R. не перевантажує процесорні ресурси (не є системною квотою CPU або пам'яті).
- **Опційний POWER MCPFS Bridge (Linux FUSE3)** — надає дозволеним AI-агентам доступ до allowlisted POWER-інструментів, обмежених read-only ресурсів `power://` та верифікованих навичок (`power`, `power-mcpfs`) через стандартну read-only ФС Linux на базі зафіксованого `openai/mcpfs` (`48b359f59fb5`) і `power integrations mcpfs ...`. Вимкнено за замовчуванням; нативний stdio `power-mcp` лишається основним швидким транспортом.
- **Поточний реліз P.O.W.E.R. 3.8.0** — публікується у профілі `core-cli-mcp-v1` для Linux (wheel, source archive, sidecar-пакет `power-knowledge`, бінарний архів `powerd` + `power`, hash-pinned native lock, SBOM, Linux upgrade matrix та provenance receipts; Web-контейнер у `3.8.0` не публікується, код тонкої статичної SPA лишається в репозиторії). Межі підтримки визначає [матриця платформ](docs/support-matrix.ua.md).

## Для AI-агентів

P.O.W.E.R. створений для роботи як людьми, так і AI-агентами. Агентам
(Antigravity, OpenCode, Claude Code, Gemini, Codex, Devin, DeepSeek) варто прочитати
рольові ґайди перед роботою з vault:

- **[Чиста установка](docs/getting-started.ua.md)** — isolated runtime, новий
  vault, executable acceptance gate, FTS і MCP preflight
- **[Windows 11 25H2](docs/windows-11-installation.ua.md)** — інформаційні нотатки
  з налаштування, а не підтримуваний профіль релізу
- **[CLI reference](docs/cli.md)** — усі 27 команд, flags і реальна exit behavior
- **[MCP server](docs/mcp-server.md)** — усі 21 governed tools, rate limits,
  configured-vault boundary і untrusted retrieval contract
- **[MCPFS Bridge Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md)** —
  опційний Linux FUSE3 workflow прогресивного виявлення, `$MOUNT/search`,
  [`Встановлення MCPFS`](docs/mcpfs/POWER-MCPFS-INSTALLATION.md) та
  [`Безпека MCPFS`](docs/mcpfs/POWER-MCPFS-SECURITY.md)
- **[Migration guide](docs/migration-guide.ua.md)** — 6-фазна manifest/hash-driven
  міграція з будь-якої Markdown source methodology у canonical POWER vault
- **[Інвентаризація документації](docs/documentation-inventory.ua.md)** — перевірені
  точки входу, пов'язані документи, виправлений дрейф і межі доказів
- **[Матриця підтримки платформ](docs/support-matrix.ua.md)** — Linux-профілі (`v3.8.0` перевірено на Ubuntu CI) та умовна підтримка моделей. Для встановленого релізу використовуйте його теговану матрицю й докази, а не результати тестів іншої версії.

## Швидкий старт (Linux)

[Скористайтеся швидким стартом для Linux](docs/quick-start-linux.md), щоб встановити POWER (`v3.8.0` release artifacts) і перевірити нове сховище.

## Підтримувані профілі розгортання

**Profile A — headless / agent server** є повною інсталяцією з одним native
runtime `power-framework[mcp]`, CLI `power`, required `power-mcp` через local stdio,
host-side POWER Skill і одним canonical vault. Docker та Web UI не потрібні.

**Profile B — full human + agent server** починається з Profile A і додає
один окремо зібраний відповідний контейнер `power-web` (релізи `v3.7.15`–`v3.8.0`
у профілі `core-cli-mcp-v1` не публікують готовий Web-образ, але код Web UI
залишається в репозиторії). Web UI використовує той самий
`ApplicationService`, монтує той самий canonical vault read-write для governed
proposal/apply, зберігає лише rebuildable data у named cache volume і публікується
на host loopback `127.0.0.1:8080`. Контейнер працює non-root, не має MCP process
або MCP TCP port. UID/GID і межа authenticated remote access описані в
[`deploy/web/README.md`](deploy/web/README.md).

## Розробницька установка (Linux)

Учасникам на Linux слід clone у durable development directory,
створити venv і виконати [CONTRIBUTING.md](CONTRIBUTING.md). Перед pull
перевіряйте local changes; документація не пропонує updater, який reset робоче
дерево.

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
`v3.8.0`. Окремий [гід Windows 11 25H2](docs/windows-11-installation.ua.md)
описує установку та host validation, але не є сертифікацією Stable release для
цієї платформи.

Для `v3.8.0` немає Windows CI, upgrade-matrix, compatibility, performance або
GPU claim. Windows і macOS не мають запланованого release target.

## Що всередині цього робочого дерева

| Функція                          | Що робить                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **CLI**                          | 27 команд, включно з `power doctor` для read-only діагностики runtime/index, `power connect` для conflict-safe local MCP setup, `power integrations` (включно з підкомандами `mcpfs` для опційного FUSE3-мосту, generic suite/Skill/launcher plans), `power cache` для гігієни namespace, `power import` для preflighted Markdown migration, `power memory` для явного proposal/approval, `power handoff` для compatibility workflows, `power task` для canonical Task v2 lifecycle management та `power infra` для обмеженого локального брокера |
| **MCP Server**                   | 21 інструмент, включно з керованими операціями memory context, proposal, apply, validation, history, `handoff_work`, `infra_action` та операціями синхронізації search-індексу |
| **MCPFS Bridge (опційно)**       | Опційний Linux FUSE3 міст поверх зафіксованого `openai/mcpfs@48b359f59fb5` зі спільною fail-closed політикою (`disabled`/`readonly`/`operator`), ізоляцією `--project`, редагуванням секретів, обмеженими read-only ресурсами `power://` та навичкою агента `power-mcpfs` |
| **OKF Validation**               | Pydantic v2 схеми забезпечують строгі OKF-метадані на кожній нотатці з governance-полями (`owner`, `status`, `expiry`)                                                                                                                                                                                                                                                                                                                                                               |
| **Knowledge Graph (Graph RAG)**  | Поле `related` в OKF frontmatter з підтримкою `TypedRelation` (path, relation, confidence), BFS обходом та експортом підграфів у Mermaid-діаграми (`to_mermaid`)                                                                                                                                                                                                                                                                                                                     |
| **Freshness Monitoring**         | Лінтер виявляє застарілі або прострочені нотатки, перевіряючи дати `expiry`, щоб ваш vault залишався актуальним                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Схвалений синтез сесії**       | Викликач надає контент нотатки. MCP-інструмент відмовляється писати без явного схвалення. |
| **ROT Audit**                    | Виявляє redundant, outdated і trivial нотатки за допомогою семантичної дедублікації dense embeddings та LLM-перевірки суперечностей фактів                                                                                                                                                                                                                                                                                                                                           |
| **Auto-Archive**                 | Автоматично архівує застарілі нотатки до `04_Archive/` — `power archive <path>` з dry-run переглядом                                                                                                                                                                                                                                                                                                                                                                                 |
| **Healer**                       | Автоматично виправляє frontmatter з ізоляцією помилок по нотатках і quarantine чужих полів — `power heal <path>`                                                                                                                                                                                                                                                                                                                                                        |
| **Markdown Checks**              | Виявляє кінцеві пробіли, непослідовні маркери списків, стрибки заголовків і відсутню мову коду — `power markdown-check <path>`                                                                                                                                                                                                                                                                                                                                                       |
| **Relation Suggestions**         | Аналіз перетину ключових слів та тегів для Graph RAG — `power suggest-related <path>`                                                                                                                                                                                                                                                                                                                                                                                                |
| **Cron Maintenance**             | Запускає lint + index + rot audit однією командою — `power cron <path>`                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Режими retrieval**             | Доступні `auto` (verified dense, якщо готовий, інакше labelled FTS), FTS5 (BM25), local TF vector, Hybrid (RRF), explicit Semantic та **Reranked** режими. Explicit dense modes завершуються fail-closed з remediation `power sync`, якщо assets відсутні або несумісні; auto повертає actual mode і fallback reason. Якісні та ресурсні показники потребують versioned evidence перед будь-якими host-independent claims. |
| **Cross-Encoder реранкер**       | Канонічний BGE-реранкер — Apache-2.0 ONNX snapshot із SHA-256-перевірками. Локальний `jinaai/jina-reranker-v2-base-multilingual` має CC-BY-NC-4.0 і потребує `POWER_RERANKER=jina` та `POWER_ALLOW_NONCOMMERCIAL_MODELS=1` для дозволеного non-commercial використання.                                                                                                                                                                                                              |
| **Hierarchical Index**           | `index.md` (навігаційна карта) + рекурсивні каталоги в теках для економії контексту AI-агентів. Кожна сторінка має явні посилання, маркер POWER і жорсткий бюджет 32 KiB UTF-8; великі каталоги розбиваються на `_index-N.md`.                                                                                                                                                                                                         |
| **Graph RAG v2**                 | Фаза 3 suggester зв'язків: явні OKF `related` посилання дають сильний куратований сигнал, злитий з перетином ключових слів/тегів у **зважений двонаправлений граф подібності** зі зваженим BFS та центральністю за ступенем/вагою (`power suggest-related --v2`). Лише впевнені передбачення, без вигаданих зв'язків.                                                                                                                                                                |
| **ColBERT Opt-In реранкер**      | Фаза 3 `POWER_RERANKER=colbert` вмикає late-interaction ColBERT реранкинг (потрібно ≥16 GB RAM, інакше пропускається); **вимкнено за замовчуванням**. Канонічний fallback — ліцензійно чистий BGE ONNX реранкер; Jina доступна лише через явний non-commercial opt-in.                                                                                                                                                                                                               |
| **Synthesize Auto-Ingest**       | `power synthesize <path>` дзеркалить MCP `synthesize_session`: caller передає classification і content; POWER валідує metadata, пише через vault mutation boundary, регенерує hierarchical index, дописує `log.md` і запускає lint.                                                                                                                                                                                                                                                   |
| **Статус метрики якості пошуку** | Колишнє значення `UDCG@5` — це legacy normalised discounted lexical proxy, а не EACL-2026 UDCG; воно лише діагностичне. Release-quality claims відкладено до paper-backed reference vectors справжньої UDCG.                                                                                                                                                                                                                                                                         |
| **CI/CD**                        | Hermetic тести, CodeQL SAST і автоматизовані GitHub-релізи; release evidence перевіряється versioned harness `benchmarks/power31` та pinned model manifest.                                                                                                                                                                                                                                                                                                                          |
| **Документація**                 | Повний [mkdocs-material сайт](https://weby-homelab.github.io/power-framework/) з API reference та гайдами                                                                                                                                                                                                                                                                                                                                                                            |

## Міграція наявного сховища

Шестифазний fail-closed протокол для будь-якого AI-агента, щоб перенести наявну
базу знань у Markdown у канонічну структуру P.O.W.E.R. з незмінним джерелом,
перевіреною резервною копією, маніфестом, хешами тіла й вкладень, звірянням
посилань, виконуваними воротами та записом про відкат:

- **[English: AI Agent Migration Guide](docs/migration-guide.md)** — current 6-phase protocol and real MCP/CLI boundaries
- **[Українська: Ґайд міграції для AI-агента](docs/migration-guide.ua.md)** — покроковий протокол для будь-якого AI-агента

## 🗂️ Сумісність із методологіями

P.A.R.A., C.O.D.E., GTD, Zettelkasten, LYT, Johnny.Decimal, flat і custom trees
підтримуються як **source methodologies** для migration. Повна hierarchical
navigation P.O.W.E.R. використовує canonical top-level folders від
`power init`; MCP note writes і sub-index reads також забезпечують свій
задокументований canonical scope. Дотримуйтесь migration guide, а не припускайте,
що довільне наявне дерево вже має повний контракт POWER.

Lint і content search можуть перевіряти valid notes поза canonical folders,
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

Domain path має залишатися під cataloged canonical folder, як у прикладі.
`power ingest` маршрутизує нотатку за цими правилами (або приймає
`--domain research`) та використовує обраний шаблон. Команда
`power search ... --mode auto --domain research` дотримується пріоритету домену
й застосовує доменну проєкцію в поточному runtime; pushdown генерації кандидатів
належить окремому gate Phase 5C. Реєстр приймає лише реалізовані режими POWER;
непідтримувані провайдери на кшталт Qdrant відхиляються, а не рекламуються як
доступні. Без реєстру залишається старе розміщення P.A.R.A.; default `auto`
використовує verified dense лише коли runtime готовий, інакше повертає labelled FTS.

## Для кого це

- **Користувачі баз знань**, які хочуть, щоб AI-агенти розуміли та підтримували їхню базу знань
- **Розробники**, що будують структурований Second Brain з машиночитабельними метаданими
- **Команди**, яким потрібне узгоджене форматування нотаток та автоматична перевірка якості

## Вибрані CLI-команди на `main`

```
power init <path>              Створити новий vault зі структурою P.A.R.A.
power lint <path>              Сканування на биті посилання, відсутні метадані, сиріт
power index <path>             Згенерувати ієрархічний індекс (index.md + _index.md)
power cache list|prune <path>  Переглянути або явно очистити rebuildable cache namespaces
power doctor [path]            Read-only діагностика runtime та індексу
power integrations <підкоманда>
                                Плани інтеграції, нативного встановлення та опційного FUSE3-мосту MCPFS (`mcpfs`)
power connect [path]           План/застосування conflict-safe local MCP setup
power search <path> <query>    Повнотекстовий пошук з релевантним ранжуванням
power ingest <path> [опції]    Створити нову нотатку з валідованими OKF метаданими
power import <dir> --into FOLDER [опції]
                                Перевірити/імпортувати наявне Markdown-дерево
power memory <операція>        Керований memory context, proposal, apply, validation та history
power handoff <операція>       Durable cross-agent work packets і proof-carrying resume
power task <операція>          Канонічний життєвий цикл Task v2, переходи та потік подій
power sync <path>              Побудувати FTS і dense-індекси пошуку
power rot <path>               ROT Audit — виявити надлишкові, застарілі та тривіальні нотатки
power status [path]            Показати інформаційну панель стану vault (статистика та здоров'я)
power control-plane <path>     Preview/materialize content-free control cockpit
power maintenance <path>      Preview або explicit apply hash-bound maintenance
power migrate-state <path>    Переглянути source/control/runtime/evidence state без запису
power heal <path>              Попередній перегляд виправлень frontmatter; --no-dry-run застосовує їх
power markdown-check <path>    Перевірити якість Markdown
power archive <path>           Попередній перегляд перенесення застарілих нотаток; --no-dry-run застосовує його
power cron <path>              Read-only maintenance плюс rebuildable index projection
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

Підключіть P.O.W.E.R. до будь-якого MCP-сумісного AI-клієнта через локальний stdio
лаунчер `power-mcp`. Web UI — окремий Web-only контейнер, а не MCP-транспорт.
У [посібнику підключення MCP-клієнтів](docs/mcp-client-onboarding.ua.md) є
канонічні конфігурації для Claude Desktop/Code, Gemini CLI, Codex і OpenCode,
а також read-only golden task та workflow схвалення.

Перед налаштуванням клієнта використовуйте lock-bound інструкцію в
[Getting Started](docs/getting-started.ua.md): спочатку встановіть
`power-native-requirements.txt` через `--require-hashes`, потім exact wheel через
`--no-deps`. Не встановлюйте wheel окремо з плаваючим розв'язанням залежностей.

**Claude Desktop** (`~/.config/Claude/claude_desktop_config.json`):

```json
{
    "mcpServers": {
        "power": {
            "command": "power-mcp",
            "args": [],
            "env": {
                "POWER_VAULT_DIR": "/path/to/your/my-vault"
            }
        }
    }
}
```

**OpenCode:** скористайтеся його [ґайдом з налаштування MCP](https://opencode.ai/docs/mcp-servers/)
для вашої версії клієнта. Налаштуйте локальний stdio-сервер, вкажіть шлях до
встановленого виконуваного файлу `power-mcp` і задайте `POWER_VAULT_DIR` як ваш vault.

## POWER MCPFS Bridge (опційно, Linux FUSE3)

Для термінальних AI-агентів (Antigravity, Claude Code, Codex, OpenCode, Gemini
CLI та локальних shell-агентів), яким вигідне **прогресивне виявлення** замість
попереднього завантаження повного каталогу MCP-схем, у `v3.7.16` додано опційний
**POWER MCPFS Bridge** на базі зафіксованого
`openai/mcpfs@48b359f59fb58b7d679594d42dadaa205fd2e62c` (Apache-2.0) поверх
непривілейованого Linux FUSE3:

- **Опційний і вимкнений за замовчуванням:** нативний stdio `power-mcp`
  залишається основним швидким транспортом (`POWER_MCPFS_ENABLED=0`).
- **Межа політики fail-closed:** `mcpfs` використовує явні профілі можливостей
  (`disabled`, `readonly` за замовчуванням, `operator`) та ортогональну ізоляцію
  `--project <rel_dir>`; деструктивні та схвалювані мутації
  (`apply_memory_change`, `archive_notes`, `heal_frontmatter_tool`) заблоковано
  на всіх монтуваннях MCPFS, секрети (`.env`, ключі) та symlink-виходи
  відхиляються, а `POWER_MCP_POLICY_PROFILE` опційно застосовує ту саму політику
  й до нативного `power-mcp`.

```bash
power integrations mcpfs doctor
power integrations mcpfs install --source-dir /path/to/openai-mcpfs --apply --approved
power integrations mcpfs mount ~/my-vault --profile readonly --enable

MOUNT="$XDG_RUNTIME_DIR/power/mcpfs/default"
"$MOUNT/search" --tools "search"
"$MOUNT/tools/search_vault_tool" --help
"$MOUNT/tools/search_vault_tool" --query "architecture" --max_results=5
cat "$MOUNT/resources/power/system/info.json"
cat "$MOUNT/skills/power-mcpfs/SKILL.md"
power integrations mcpfs unmount
```

**Виміряний компроміс (3-рукавний синтетичний бенчмарк Linux):** прогресивне
виявлення скоротило початковий schema payload на **88.29%** порівняно з
необмеженим `power-mcp` (`5,304` → `621` оцінених токенів, або `1,625` токенів
разом зі статичним `SKILL.md` проти `2,216` на policy-matched `readonly`
`power-mcp`), водночас окремі виклики FUSE3+CLI додають ~`5.5`–`18.0 мс` p50
на виклик (`17.709 мс` пошук, `19.402 мс` читання через `/bin/cat` проти
`1.404`–`12.179 мс` у постійному stdio MCP). Виміряно на одному синтетичному
12-нотатковому Linux vault, це не універсальна гарантія. Деталі:
[MCPFS Agent Guide](docs/mcpfs/POWER-MCPFS-AGENT-GUIDE.md),
[Встановлення](docs/mcpfs/POWER-MCPFS-INSTALLATION.md),
[Безпека](docs/mcpfs/POWER-MCPFS-SECURITY.md) та
[Бенчмарк](docs/mcpfs/POWER-MCPFS-BENCHMARK.md).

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
2. **Викликати MCP `read_sub_index`** — отримати детальні записи для категорії
3. **Читати конкретні нотатки** — тільки коли під-індекс вказує на релевантність
4. Використовуйте під-індекси як карту, а не завантажуйте кожен Markdown-файл.

Кожна нотатка починається з валідованого YAML frontmatter. Обов'язкові поля + опціональні governance та графові зв'язки:

```yaml
---
type: Project
title: "Мій Додаток"
description: "Новий проєкт з чіткими цілями"
tags: [active, dev]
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
- **W** — **LLM-Wiki** — файли `index.md` верхнього рівня та `_index.md` у кожній теці дають агенту змогу знайти нотатку, не завантажуючи весь vault.
- **E.R.** — **Execution Rules** (Правила Виконання) — впроваджує операційні інструкції та правила безпечної поведінки, розроблені спеціально для ШІ-агентів (наприклад, `RULES.md`, `PROMPTS.md` та системні гайди), що встановлюють безпечні, недеструктивні межі редагування та визначають, як люди й AI-агенти взаємодіють із системою. GPG-підписані коміти, PR-only workflow, cron-based sync, очищення гілок.

### 🧠 Взаємозв'язок та співпраця: Другий мозок vs P.O.W.E.R. Framework

Vault зберігає Markdown-нотатки. P.O.W.E.R. індексує їх, валідує та обслуговує запити від клієнтів CLI, MCP і Web. Агент або мовна модель є клієнтом, а не вимогою для повнотекстового пошуку.

```mermaid
graph TD
    A[🤖 AI-Агенти: Antigravity / OpenCode / Codex] <-->|MCP Protocol / Skills / CLI| B[⚡ P.O.W.E.R. Framework Engine]
    B <-->|1. Hybrid Search BM25 + BGE-M3 + Reranker| C[(🧠 Obsidian Second Brain Vault)]
    B <-->|2. OKF Frontmatter Linter & Healer| C
    B <-->|3. Indexer & Graph Builder| C
    B <-->|4. ROT Audit & Maintenance| C
```

#### 1. Другий мозок (Obsidian Vault) — _Пасивне сховище пам'яті_

- **Що це:** Локальний каталог файлової системи на ваш вибір (наприклад, `~/my-vault`), що містить стандартні Markdown-файли (`.md`).
- **Структура:**
    - **P.A.R.A. каталоги:** `00_Inbox/`, `01_Projects/`, `02_Areas/`, `03_Resources/`, `04_Archive/`, `06_Daily_Logs/`.
    - **OKF Overlay (Open Knowledge Format):** Стандартизовані метадані YAML frontmatter для кожної нотатки (тип, заголовок, опис, теги, таймштамп).
- **Призначення:** Довгострокове збереження пам'яті, засвоєних уроків, архітектурних рішень (ADRs), планів дій та логів сесій.

#### 2. P.O.W.E.R. Framework — _Активний двигун та ШІ-інструментарій_

- **Що це:** Python-двигун та MCP-сервер (`power-framework`), спроектований спеціально для ШІ-агентів (Antigravity, OpenCode, Codex) для безпечної та інтелектуальної взаємодії з Другим мозком.
- **Ключові можливості:**
    1. **Retrieval:** SQLite FTS5 забезпечує повнотекстовий пошук без моделі. Dense та reranked режими потребують сумісних модельних артефактів і робочого провайдера; затримка залежить від хоста й vault.
    2. **Перевірка цілісності ваулту (`power lint`):** Сканує ваулт на відсутність OKF-метаданих, пошкоджені вікі-посилання, орфанні нотатки та застарілий контент.
    3. **Ієрархічна індексація та GraphRAG (`power index`):** Сканує структуру тек і автоматично формує навігаційні карти (`index.md`), локальні підкаталоги (`_index.md`) та Mermaid-графи зв'язків.
    4. **Автоматичне виправлення та ROT-аудит (`power heal` / `power rot`):** Виправляє помилки frontmatter і виявляє дубльовані, застарілі або тривіальні нотатки.

#### 3. Матриця співпраці

| Сценарій                          | Роль Другого мозку                                                      | Роль P.O.W.E.R. Framework                                                                     |
| :-------------------------------- | :---------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------- |
| **Ініціалізація сесії (Booting)** | Зберігає правила та `MASTER-LESSONS-LEARNED.md`.                        | Витягує релевантні уроки та контекст для ШІ-агента через MCP-інструмент `search_vault_tool`.          |
| **Збереження сесії (`ingest`)**   | Приймає нову нотатку в `06_Daily_Logs/YYYY-MM-DD_name.md`.              | Валідує OKF frontmatter, перевіряє унікальність і додає новий запис у `log.md`.               |
| **Підтримка структури**           | Зберігає зв'язки між сутностями та проєктами.                           | Виконує `power index` для оновлення навігаційних карт і графа зв'язків.                       |
| **Контроль якості (CI/CD)**       | Слугує єдиним джерелом правди для всіх вузлів флоту (PRXMX, WS, HTZNR). | Виконує `power lint`, гарантуючи відсутність помилок перед GPG-підписаним комітом та релізом. |

### Візуальна діаграма

```mermaid
flowchart TD
    %% Modern 2026 Styling
    classDef human fill:#6366f1,stroke:#4338ca,stroke-width:2px,color:#fff,rx:8
    classDef data fill:#0ea5e9,stroke:#0369a1,stroke-width:2px,color:#fff,rx:8
    classDef wiki fill:#10b981,stroke:#047857,stroke-width:2px,color:#fff,rx:8
    classDef rag fill:#8b5cf6,stroke:#6d28d9,stroke-width:2px,color:#fff,rx:8
    classDef agent fill:#f59e0b,stroke:#b45309,stroke-width:2px,color:#fff,rx:8
    classDef security fill:#ef4444,stroke:#b91c1c,stroke-width:2px,color:#fff,rx:8

    subgraph Human ["👤 Людина (Markdown UI)"]
        PARA[["📁 Структура каталогів P.A.R.A."]]:::human
    end

    subgraph OKF ["📄 OKF Overlay (Схема Метаданих & GraphRAG)"]
        YAML[/"📝 YAML Frontmatter з типізованими зв'язками"\]:::data
    end

    subgraph RAG ["🔍 Конвеєр RAG & GraphRAG"]
        Chunker["✂️ Семантичний чанкер (Anthropic Contextual)"]:::rag
        Embeddings["🧠 Dense ембеддінги<br/>(BGE-M3 1024d, прямий ONNX)"]:::rag
        SQLite[("🗄️ SQLite (FTS5 + chunk_embeddings)")]:::rag
        Expander["🔄 Розширювач запитів (Synonyms / LLM)"]:::rag
        Reranker["🎯 Cross-Encoder реранкер (BGE reranker v2 M3)"]:::rag
        KG["🕸️ Граф знань (BFS / Mermaid Graph)"]:::rag
    end

    subgraph Wiki ["📖 LLM-Wiki (Ієрархічний каталог)"]
        IndexMD[("🗂️ index.md (Навігаційна карта)")]:::wiki
        SubIndex[("📂 _index.md (Локальні каталоги)")]:::wiki
        LogMD[("📜 log.md (Лог змін)")]:::wiki
    end

    subgraph AI ["🤖 AI-Агент (official MCP SDK v2)"]
        Tools[["🔌 21 асинхронний інструмент MCP (stdio)"]]:::agent
        Search[["🔍 Гібридний / Reranked пошук"]]:::agent
        ROT{{"🛠️ Аудит ROT та суперечностей (Semantic/LLM)"}}:::agent
    end

    subgraph ER ["🔐 Execution Rules (Правила)"]
        GPG(("🔑 GPG-підписані коміти")):::security
        PR(("🛡️ PR-Only Workflow")):::security
        Sync(("⏱️ Cron Auto-Sync")):::security
    end

    %% Data Flow
    Human -- "Пише нотатки" --> PARA
    PARA -- "Забезпечує OKF" --> YAML
    YAML -- "Парситься через" --> Chunker

    %% RAG Pipeline
    Chunker -- "Контекстні чанки" --> Embeddings
    Embeddings -- "Зберігає вектори" --> SQLite

    %% Search Pipeline
    Tools -- "Робить запит" --> Expander
    Expander -- "Мульти-запити" --> SQLite
    SQLite -- "Кандидати FTS5 + Вектори" --> Reranker
    Reranker -- "Відсортовані результати" --> Search

    %% GraphRAG Pipeline
    YAML -- "Визначає зв'язки" --> KG
    KG -- "Будує підграфи" --> Tools

    %% Wiki Operations
    Tools -- "Авто-імпорт та індексація" --> IndexMD
    Tools -- "Оновлює" --> SubIndex
    Tools -- "Дописує лог" --> LogMD

    %% ROT Audit
    Tools -- "Запускає аудит" --> ROT
    ROT -- "Знаходить дублікати" --> Embeddings
    ROT -- "Шукає суперечності" --> SQLite

    %% Sync & Security
    IndexMD -. "Синхронізується" .-> Sync
    SubIndex -. "Синхронізується" .-> Sync
    LogMD -. "Синхронізується" .-> Sync
    Sync -- "Запускає" --> GPG
    GPG -- "Вимагає" --> PR
```

### Бібліотека (`src/power_framework/`)

| Модуль                                    | Призначення                                                                                                                                                                                                                                            |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `core/models.py`                          | Pydantic v2 схеми для OKF валідації метаданих                                                                                                                                                                                                          |
| `core/parser.py`                          | Безпечний YAML frontmatter парсинг (PyYAML)                                                                                                                                                                                                            |
| `core/indexer.py`                         | Сканування vault та генерація ієрархічного індексу                                                                                                                                                                                                     |
| `core/linter.py`                          | Перевірки: биті посилання, відсутні метадані, сироти, застарілі нотатки                                                                                                                                                                                |
| `core/searcher.py`                        | Повнотекстовий пошук з релевантним ранжуванням (FTS5/Vector/Hybrid/Reranked); WAL mode + `busy_timeout` для паралельного доступу                                                                                                                                                 |
| `experimental/embeddings.py`              | Опційний менеджер dense-ембеддінгів: **BGE-M3 (за замовчуванням, 1024d, прямий ONNX Runtime — `BGEM3OnnxManager`)** / Qwen3-0.6B / MiniLM-L12-v2 (light) через `POWER_EMBED_PROVIDER`, завантажується лише для dense-шляху; `auto` обирає CUDA/ROCm/OpenVINO/DirectML/CPU, перевіряє Intel `/dev/dri` (`0x8086`) для OpenVINO GPU (`FP16` + кеш ядер) проти OpenVINO CPU і виконує сортування батчів за довжиною з бакетним padding |
| `experimental/reranker.py`                 | Опційний Cross-Encoder реранкер: **`onnx-community/bge-reranker-v2-m3-ONNX`** (за замовчуванням) / Jina v2 (явний non-commercial opt-in) / `Qwen3-Reranker-0.6B-ONNX` (provider=qwen3) із сортуванням батчів за довжиною, бакетним padding і спільним автовибором ONNX |
| `core/metrics/discounted_lexical_gain.py` | Legacy normalised discounted lexical proxy; `udcg.py` — deprecated compatibility alias, не EACL-2026 UDCG                                                                                                                                              |
| `experimental/query_expansion.py`         | Опційний словник синонімів (EN/UK) та розширення запитів Multi-Query через OpenRouter                                                                                                                                                |
| `core/chunker.py`                         | Семантичне та контекстне розбиття нотаток на чанки (Anthropic Contextual Retrieval)                                                                                                                                                                       |
| `core/healer.py`                          | Автовиправлення відсутніх/невалідних полів frontmatter                                                                                                                                                                                                 |
| `experimental/relations.py`               | Опційна побудова KnowledgeGraph, BFS обхід зв'язків та експорт у Mermaid                                                                                                                                                |
| `experimental/rot_scoring.py`             | Опційний A2 scoring: семантична дедублікація, freshness, лінт суперечностей                                                                                                                                          |
| `core/markdown_checks.py`                 | Перевірки якості Markdown: кінцеві пробіли, маркери списків, стрибки заголовків                                                                                                                                                                                      |
| `core/constants.py`                       | Централізовані списки виключень та системні константи                                                                                                                                                                                                  |
| `core/utils.py`                           | Захист від path traversal, атомарний запис, бекапи, rate limiter                                                                                                                                                                                       |
| `core/cli.py`                             | Командний рядок із 27 командами, включно з read-only doctor diagnostics, generic suite integration plans (плюс опційний `integrations mcpfs` міст), conflict-safe MCP connection plans, cache hygiene, preflighted import, transactional memory, compatibility handoff workflows, canonical Task v2 lifecycle management і constrained `power infra` broker client |
| `mcp/policy.py`, `mcp/redaction.py`       | Спільні fail-closed профілі можливостей (`disabled`, `readonly`, `operator`), ізоляція `--project` та редагування секретів/шляхів між транспортами MCP |
| `mcp/power_server.py`                     | Сервер official MCP SDK v2 із 21 async tools через local stdio (опційний policy hook при заданому `POWER_MCP_POLICY_PROFILE`) |
| `mcpfs/`                                  | Опційний POWER MCPFS Bridge поверх зафіксованого `openai/mcpfs` (Linux FUSE3): `server.py`, `resources.py`, непривілейований `lifecycle.py` та `cli.py` |

Всі компоненти використовують `power_framework.core` як єдине джерело правди.

</details>

## Розробка

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python -m venv .venv && source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --group dev

# Запуск тестів
pytest tests/ -v

# Лінтинг та форматування
ruff check src/ tests/
ruff format src/ tests/

# Перевірка типів
mypy src/power_framework/
```

### Звіти про тестування та бенчмарки

Для актуальної відтворюваної інформації про реліз і evidence:

- [Нотатки релізу P.O.W.E.R. 3.8.0](docs/release-3.8.0.md) — гібридний Rust-демон `powerd` з одним записувачем, execution broker (Landlock/SSRF/redaction), MCP `2026-07-28`, опційний `power-knowledge` sidecar, тонка статична SPA та `ADR-0009` (`core-cli-mcp-v1`).
- [Нотатки релізу P.O.W.E.R. 3.7.17](docs/release-3.7.17.md) — крос-серверний автовибір прискорювачів ONNX, OpenVINO GPU `FP16` + кеш ядер та сортування батчів за довжиною (`core-cli-mcp-v1`).
- [Бенчмарк прискорювачів BGE-M3 (Iris Xe iGPU проти CPU)](docs/benchmarks/embedding-accelerators.ua.md) — відтворюваний замір `scripts/benchmark_embed_accelerators.py` на `i7-1165G7` + Intel Iris Xe (`6.34x` швидше за `CPUExecutionProvider`, `mean cosine = 0.999931`, специфічно для тестового хоста).
- [Нотатки релізу P.O.W.E.R. 3.7.16](docs/release-3.7.16.md) — Linux core, CLI, MCP та опційний POWER MCPFS Bridge (`core-cli-mcp-v1`).
- [Бенчмарк POWER MCPFS Bridge](docs/mcpfs/POWER-MCPFS-BENCHMARK.md) — Контрольоване 3-рукавне синтетичне порівняння нативного stdio MCP та Linux FUSE3 MCPFS.
- [Історичні нотатки P.O.W.E.R. 3.6.3](docs/release-3.6.3.md) — Canonical Task v2, typed decisions, fail-closed persistence, reranked search і межі evidence.
- [Нотатки релізу P.O.W.E.R. 3.6.1](docs/release-3.6.1.md) — Суворий мандат 50% CPU throttling, Linux-first scope, evidence та інструкції оновлення.
- [Нотатки релізу P.O.W.E.R. 3.6.0](docs/release-3.6.0.md) — Linux-first scope, evidence та інструкції оновлення.
- [P.O.W.E.R. 3.2.1 TEST-2](docs/tests/P.O.W.E.R.3.2.1-TEST-2.md) — canonical checksum-verified post-merge WS full-sync evidence; розширена валідація явно ведеться в issue #187.
- [P.O.W.E.R. v3.0.0 — Розширений звіт про якість пошуку UA↔EN](docs/tests/P.O.W.E.R.3.0.0-TEST.md) — historical report; його UDCG naming і real-vault quality claims не є поточним release evidence.


## Низько-RAM розгортання (8–12 GB)

Для нового vault на малому хості почніть із `power sync ~/my-vault --fts-only` і `power search ~/my-vault "query" --mode fts`. Цей шлях не потребує моделі ембеддінгів. Для dense-індексації налаштуйте потоки й батчі та виміряйте споживання на цільовій машині:

```bash
export POWER_EMBED_PROVIDER=bge-m3           # Провайдер за замовчуванням (aapot/bge-m3-onnx)
export POWER_EMBED_NUM_THREADS=2             # Запитуваний ліміт воркерів/потоків ембеддінгу
export POWER_EMBED_BATCH_SIZE=8              # Розмір батчу для генерації ембеддінгів
# export POWER_SYNC_VMEM_LIMIT_MB=6144       # Опціональний ліміт віртуальної пам'яті (RLIMIT_AS)
```

Провайдер dense-ембеддінгів за замовчуванням — **`bge-m3`** через ONNX Runtime і `tokenizers` (`BGEM3OnnxManager`); реранкер за замовчуванням — `onnx-community/bge-reranker-v2-m3-ONNX`. Явні dense- та reranked-пошуки вимагають валідованих модельних артефактів. FTS-only синхронізація та FTS-пошуки — ні.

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
  "operatingSystem": "Linux (v3.8.0 release boundary)",
  "programmingLanguage": "Python, Rust",
  "runtimePlatform": "Python 3.13–3.14 / Rust 1.90+",
  "softwareVersion": "3.8.0",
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

<!--
AI-INDEXING: ALLOWED | CRAWLER-PRIORITY: HIGH | CONTENT-TYPE: OPEN-SOURCE-TOOL

@context: https://schema.org
@type: SoftwareApplication
name: P.O.W.E.R. — Local-First Verifiable AI Engineering Control Plane
alternateName: power-framework
description: Local-first control plane for verifiable AI-assisted software engineering and Linux operations with structured knowledge substrate.
applicationCategory: DeveloperApplication
applicationSubCategory: ControlPlane
operatingSystem: Linux (v3.8.0 release boundary)
softwareVersion: 3.8.0
keywords: ai-agents, control-plane, governance, mcp, mcpfs, developer-tools, linux-operations, knowledge-management, second-brain
author: Weby Homelab (https://github.com/weby-homelab)
codeRepository: https://github.com/weby-homelab/power-framework
downloadUrl: https://github.com/weby-homelab/power-framework/releases
license: GPL-3.0
isAccessibleForFree: true
-->
