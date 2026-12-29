# Інвентаризація документації встановлення та міграції

**Стан на:** 2026-12-29

**Версія коду:** 3.8.4 release

**Оновлення README:** 2026-12-29 (див. останній пункт «Усунений дрейф»)

**Обсяг:** публічні стартові описи, усі безпосередньо пов'язані з ними операційні
документи та виконуваний контракт CLI/MCP.

## Канонічні точки входу

| Документ | Призначення | Перевірений стан |
| --- | --- | --- |
| `README.md` | Англійський огляд і маршрути для агента | Маршрути Start here; вирівняно з `v3.8.4`, посиланнями на latest release і changelog |
| `README.ua.md` | Український огляд і маршрути для агента | Семантично паритетний з `README.md` (`v3.8.4` / робоче дерево `main`) |
| `docs/quick-start-linux.md` | Швидкий старт на Linux | Встановлення `v3.8.4` із hash-pinned lock і перевірка нового vault |
| `docs/guides/user-manual.md` | Посібник користувача (EN) | Щоденні сценарії CLI `power`, 7 MCP-інструментів, Web Cockpit (`v3.8.4`) |
| `docs/guides/user-manual.ua.md` | Посібник користувача (UA) | Семантично паритетний український посібник (`v3.8.4`) |
| `docs/getting-started.md` | Чисте встановлення на POSIX | Повний acceptance gate (`v3.8.4`) |
| `docs/getting-started.ua.md` | Українська чиста установка | Семантично паритетна з `v3.8.4` release |
| `docs/windows-11-installation.md` | Windows 11 25H2 / PowerShell | Окрема інформаційна процедура (`v3.8.4`, поза підтримкою) |
| `docs/windows-11-installation.ua.md` | Українська Windows-процедура | Семантично паритетна (`v3.8.4`) |
| `docs/migration-guide.md` | Міграція наявної бази | Шість fail-closed фаз (`v3.8.4`) |
| `docs/migration-guide.ua.md` | Українська міграція | Семантично паритетна (`v3.8.4`) |
| `docs/guides/agent-deployment.md` | Універсальний посібник розгортання для AI-агентів (EN) | `powerd`, `power mcp-proxy`, MCP `2026-07-28`, `power-knowledge`, SPA Web UI та self-check (`v3.8.4`) |
| `docs/guides/agent-deployment.ua.md` | Універсальний посібник розгортання для AI-агентів (UA) | Семантично паритетний український посібник розгортання (`v3.8.4`) |
| `docs/cli.md` | Виконуваний перехідний Python CLI-контракт | 27 команд |
| `docs/mcp-server.md` | Виконуваний перехідний Python MCP-контракт | 21 інструментів |
| `docs/mcp-client-onboarding.md` | Golden onboarding для чотирьох клієнтів (`power-mcp`) | stdio shape + proposal gate (`v3.8.4`) |
| `docs/mcp-client-onboarding.ua.md` | Український golden onboarding | Семантично паритетний (`v3.8.4`) |
| `docs/support-matrix.md` | Англійська матриця підтримки платформ | Tested / conditional / unsupported boundaries (`v3.8.4`) |
| `docs/support-matrix.ua.md` | Українська матриця підтримки платформ | Семантично паритетна (`v3.8.4`) |
| `deploy/web/README.md` | Контейнер тонкої статичної Web SPA | Без bind-монтів SQLite/vault; локальна збірка `compose.yaml --build` |
| `.agents/AGENTS.md` | Інструкції репозиторію для AI-агентів | Гібридна топологія `v3.8.4` (`ADR-0009`) і перехідний Python runtime |
| `docs/guides/hybrid-fleet-gpu-offloading-guide.md` | Англійський посібник гібридної GPU-архітектури | Універсальний асинхронний offloading |
| `docs/guides/hybrid-fleet-gpu-offloading-guide.ua.md` | Український посібник гібридної GPU-архітектури | Семантично паритетний |
| `docs/mcpfs/POWER-MCPFS-*.md` | Архівна документація `v3.7` FUSE3 MCPFS Bridge | Вилучено з ядра у `v3.8.0`; `plugins/power-plugin-mcpfs/` має лише UDS `doctor` |
| `docs/adr/0006-power-mcpfs-bridge.md` | ADR рішення щодо MCPFS Bridge | Історична ізольована межа політики `v3.7` |

## Пов'язані документи

| Документ або посилання | Класифікація | Результат аудиту |
| --- | --- | --- |
| `CONTRIBUTING.md` | Поточний development workflow | Існує; не є інструкцією кінцевого користувача |
| `docs/release-3.8.4.md` | Поточні release notes `3.8.4` (EN) | Виправлення кешу активної генерації та pre-ranked top-K векторного пошуку |
| `docs/release-3.8.3.md` | Release notes `3.8.3` (EN) | Жорстка валідація boolean `approved`, паритет OKF і ресіпт свіжості індексів |
| `docs/release-3.8.2.md` | Release notes `3.8.2` (EN) | Виправлення MCP stdio/HTTP handshake, двомовні посібники користувача EN/UA |
| `docs/release-3.8.1.md` | Release notes `3.8.1` (EN) | Узгодження skills/CLI, межа безпеки й людського схвалення |
| `docs/release-3.8.0.md` | Release notes `3.8.0` (EN) | Гібридна Rust + Python контрольна площина (`powerd`, `power-broker`, `power-mcp`, `power-knowledge`, SPA, `ADR-0009`) |
| `docs/release-3.8.0.ua.md` | Release notes `3.8.0` (UA) | Українські нотатки релізу `3.8.0` з міграційними кроками |
| `docs/release-3.7.17.md` | Попередні release notes `3.7.17` | Крос-серверний автовибір ONNX, OpenVINO FP16 і сортований бакетний батчинг |
| `docs/adr/0009-hybrid-rust-powerd-control-plane.md` | ADR-0009 | Архітектурне рішення переходу до гібридного Rust `powerd` |
| `docs/benchmarks/embedding-accelerators*.md` | Бенчмарки Intel Iris Xe iGPU vs CPU | Відтворюваний замір `scripts/benchmark_embed_accelerators.py` (EN/UA) |
| `docs/benchmarks/real-vault-retrieval.md` | Real-vault retrieval receipt | Зафіксований замір пошуку на реальному сховищі |
| `docs/hierarchical-index-migration*.md` | Звіт v1.6 | Позначено історичним; прибрано загальні `O(log n)` і руйнівну Git-пораду |
| Документаційний сайт | Опублікований рендер | URL відповідав під час аудиту |
| Release wheel `v3.8.4` | Unified install artifact | Tag-bound wheel + `power-knowledge` + `powerd`/`power` Linux archive; signed tag/readback перевіряється GitHub Release workflow |
| Python, Git, Microsoft, ONNX Runtime | Зовнішні prerequisites | Посилання ведуть на офіційні джерела |

## Усунений дрейф

- Старий MCP-інвентар замінено на фактичні `21` інструментів; CLI
  задокументовано як `27` top-level команд.
- До surface додано `power integrations` (включно з опційним `mcpfs` мостом
  для Linux FUSE3) для unified native, Skill і launcher plans.
- Документовано `power infra` та MCP `infra_action`, а також синхронізовано
  посилання на реліз `v3.8.0` у `README.md`, `README.ua.md`, стартових та
  міграційних ґайдах, CLI/MCP довідниках і інструкціях агентів; прибрано
  застарілий локальний шлях `/root/geminicli/brain` та додано відсутні в
  `README*` команди `power task` і `power integrations`.
- `reranked` більше не називається стандартним режимом: код використовує `auto`,
  а reranking вмикається явно.
- Видалено небезпечне оновлення через destructive reset, непереносний `/tmp`,
  `%USERPROFILE%` у PowerShell і запуск MCP через глобальний `py` замість точного
  інтерпретатора venv.
- Встановлення прив'язано до release wheel `v3.8.0`, а не до
  рухомої гілки; tag, assets і release receipts перевірені через GitHub Release.
- Міграція більше не обіцяє автоматичне розпізнавання довільних папок, переписування
  всіх посилань або відновлення тексту через LLM. Додано manifest/hash reconciliation,
  вкладення, неоднозначні посилання, rollback і заборону автоматичного cutover.
- Приватний roadmap іншої бази знань вилучено з публічної навігації MkDocs.
- `README.ua.md` повторно вирівняно з англійським описом після ребейзлайну
  ідентичності 3.8: додано межу «Web UI не є MCP-транспортом», параграф про
  часткове впровадження, порядок таблиці функцій і machine-readable JSON-LD.
- 2026-12-05: після переписування `README.md` на `main` український опис
  синхронізовано повторно: новий hero, блок `Start here`, видалені матриця
  функцій, контракт `v3.7.11` і розділ тестових звітів, швидкий старт замінено
  посиланням на `docs/quick-start-linux.md`, оновлено `Migrate an existing
  vault`, OpenCode-конфігурацію, low-RAM контракт і JSON-LD без
  `softwareVersion`/release-boundary. Це також знімає три зауваження CodeRabbit:
  per-folder indexing claim, `sub-second` і розмежування fail-closed dense проти
  `auto` fallback.

- 2026-12-06: для `v3.7.17` усунено дрейф між `README.md` і `README.ua.md`
  (додано `Codex` до списку агентів і посилання на `src/power_framework/web/NOTICE.md`
  в українській версії), додано документацію та двомовні бенчмарки
  `docs/benchmarks/embedding-accelerators*.md` і оновлено `skills/power/references/runtime-contract.md`
  (додано `openvino` та `POWER_OPENVINO_PRECISION`, `POWER_OPENVINO_CACHE_DIR`, `POWER_EMBED_PAD_MULTIPLE`).
- 2026-12-29: аудит і виправлення дрейфу під `v3.8.4` (`3f0bf41`): виправлено
  синтаксис `power cache list|prune`, тег матриці та уточнення `v3.8.2`–`v3.8.3` у
  `README.md`/`README.ua.md`; актуалізовано версії та прапорці в `docs/cli.md`,
  `docs/mcp-server.md` (включно з `20` → `21 tools`, `approved` boolean,
  межа stdio vs `powerd` HTTP `/mcp`), `docs/getting-started*.md`,
  `docs/mcp-client-onboarding*.md`, `docs/windows-11-installation*.md`
  (rollback `v3.4.5` → `v3.8.3`), `docs/migration-guide*.md`,
  `docs/support-matrix*.md` (видалено 404 посилання на `ROADMAP_POWER.md` і
  застарілий Profile B з bind-монтом vault), `docs/architecture.md`,
  `docs/architecture/unified-runtime.md`, `docs/index.md`, `CONTRIBUTING.md`
  (замінено биті посилання на `POWER_3.8_DEVELOPMENT_PROTOCOL.md`),
  `deploy/web/README.md` та `.agents/AGENTS.md`; додано архівні банери `v3.7`
  FUSE3 у `docs/mcpfs/POWER-MCPFS-{AGENT-GUIDE,INSTALLATION,SECURITY}.md`.

## Межі перевірки

Локальний smoke test, Rust workspace тести та контейнерна перевірка підтверджують створення чистої бази, `powerd` UDS/HTTP/WS lifecycle, Landlock/SSRF обмеження брокера (`403` на HTTP `workspace_write`), MCP `2026-07-28` (`7` компактних операцій), `power-knowledge` SPI та FTS/lint/index. Старі історичні звіти до `v3.7.16` та застарілі `docs/tests/*` вилучені з активного дерева репозиторію при підготовці релізу `v3.8.0`. `v3.8.0` не запускає `windows-latest` або `macos-latest`: обидві платформи відкладені на невизначений строк і не мають release certification. Межі та заборонені inference claims зведені у [матриці підтримки](support-matrix.ua.md).

Автоматичний gate `scripts/check_doc_drift.py` перевіряє поточні кількості CLI/MCP,
пошуковий контракт, заборонені застарілі шаблони та всі локальні Markdown-посилання
у канонічному наборі документів. Окремий client-onboarding gate перевіряє всі
чотири конфігураційні форми та забороняє старий wrapper/небезпечну межу vault.
