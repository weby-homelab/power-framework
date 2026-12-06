# Інвентаризація документації встановлення та міграції

**Стан на:** 2026-12-06

**Версія коду:** 3.8.0 release

**Оновлення README:** 2026-12-06 (див. останній пункт «Усунений дрейф»)

**Обсяг:** публічні стартові описи, усі безпосередньо пов'язані з ними операційні
документи та виконуваний контракт CLI/MCP.

## Канонічні точки входу

| Документ | Призначення | Перевірений стан |
| --- | --- | --- |
| `README.md` | Англійський огляд і маршрути для агента | Маршрути Start here; вирівняно з v3.8.0 та посиланнями на latest release і changelog |
| `README.ua.md` | Український огляд і маршрути для агента | Семантично паритетний з `README.md` (v3.8.0 / робоче дерево `main`) |
| `docs/getting-started.md` | Чисте встановлення на POSIX | Повний acceptance gate |
| `docs/getting-started.ua.md` | Українська чиста установка | Семантично паритетна з 3.8.0 release |
| `docs/windows-11-installation.md` | Windows 11 25H2 / PowerShell | Повна окрема процедура |
| `docs/windows-11-installation.ua.md` | Українська Windows-процедура | Семантично паритетна |
| `docs/migration-guide.md` | Міграція наявної бази | Шість fail-closed фаз |
| `docs/migration-guide.ua.md` | Українська міграція | Семантично паритетна |
| `docs/cli.md` | Виконуваний CLI-контракт | 27 команд |
| `docs/mcp-server.md` | Виконуваний MCP-контракт | 21 інструментів |
| `docs/mcp-client-onboarding.md` | Golden onboarding для чотирьох клієнтів | stdio shape + proposal gate |
| `docs/mcp-client-onboarding.ua.md` | Український golden onboarding | Семантично паритетний |
| `docs/support-matrix.md` | Англійська матриця підтримки платформ | Tested / conditional / unsupported boundaries |
| `docs/support-matrix.ua.md` | Українська матриця підтримки платформ | Семантично паритетна |
| `docs/guides/hybrid-fleet-gpu-offloading-guide.md` | Англійський посібник гібридної GPU-архітектури | Універсальний асинхронний offloading |
| `docs/guides/hybrid-fleet-gpu-offloading-guide.ua.md` | Український посібник гібридної GPU-архітектури | Семантично паритетний |
| `docs/mcpfs/POWER-MCPFS-*.md` | Архітектура, встановлення, безпека, агентський гайд, бенчмарк і відкат MCPFS Bridge | Опційний Linux FUSE3 міст (`openai/mcpfs@48b359f59fb5`) |
| `docs/adr/0006-power-mcpfs-bridge.md` | ADR рішення щодо MCPFS Bridge | Зафіксовано ізольовану межу політики |

## Пов'язані документи

| Документ або посилання | Класифікація | Результат аудиту |
| --- | --- | --- |
| `CONTRIBUTING.md` | Поточний development workflow | Існує; не є інструкцією кінцевого користувача |
| `docs/release-3.8.0.md` | Поточні release notes `3.8.0` | Гібридна Rust + Python контрольна площина (`powerd`, `power-broker`, `power-mcp`, `power-knowledge`, SPA, `ADR-0009`) |
| `docs/release-3.7.17.md` | Попередні release notes `3.7.17` | Крос-серверний автовибір ONNX, OpenVINO FP16 і сортований бакетний батчинг |
| `docs/release-3.7.16.md` | Попередні release notes `3.7.16` | Linux core, CLI, MCP та опційний MCPFS Bridge (`core-cli-mcp-v1`) |
| `docs/benchmarks/embedding-accelerators*.md` | Бенчмарки Intel Iris Xe iGPU vs CPU | Відтворюваний замір `scripts/benchmark_embed_accelerators.py` (EN/UA) |
| `docs/release-3.7.15.md` | Попередні release notes `3.7.15` | Native Linux publication без Web-образу (`core-cli-mcp-v1`) |
| `docs/release-3.6.3.md` | Історичні release notes | Task v2, typed decisions, search ranking та evidence boundary |
| `docs/release-3.6.1.md` | Історичні release notes | Суворий CPU throttling і Linux-first release contract |
| `docs/release-3.6.0.md` | Історичні release notes | Linux-first architecture, evidence та upgrade contract |
| `docs/release-3.5.0.md` | Історичні release notes | Опублікований release contract; receipt і remote readback перевірені |
| `docs/hierarchical-index-migration*.md` | Звіт v1.6 | Позначено історичним; прибрано загальні `O(log n)` і руйнівну Git-пораду |
| `docs/tests/P.O.W.E.R.3.2.1-TEST-2.md` | Історичний тестовий артефакт | Залишено з явною версією у назві |
| `docs/tests/P.O.W.E.R.3.0.0-TEST.md` | Історичний search-quality звіт | Залишено з явною версією у назві |
| Документаційний сайт | Опублікований рендер | URL відповідав під час аудиту |
| Release wheel `v3.8.0` | Unified install artifact | Tag-bound wheel + `power-knowledge` + `powerd`/`power` Linux archive; signed tag/readback перевірятиме GitHub Release workflow |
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

## Межі перевірки

Локальний smoke test підтверджує створення чистої бази, ingest, strict index, lint,
Markdown-перевірку, FTS sync/search і status. Фізична перевірка Windows 11 25H2
для follow-up revision `4e5b2b9` є історичною; результати наведено у [звіті
перевірки](tests/windows-11-25h2-validation.md). `v3.8.0` не запускає
`windows-latest` або `macos-latest`: обидві платформи відкладені на невизначений
строк і не мають release certification. Межі та заборонені inference claims
зведені у [матриці підтримки](support-matrix.ua.md).

Автоматичний gate `scripts/check_doc_drift.py` перевіряє поточні кількості CLI/MCP,
пошуковий контракт, заборонені застарілі шаблони та всі локальні Markdown-посилання
у канонічному наборі документів. Окремий client-onboarding gate перевіряє всі
чотири конфігураційні форми та забороняє старий wrapper/небезпечну межу vault.
