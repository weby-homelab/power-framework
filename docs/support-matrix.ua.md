# Матриця підтримки платформ P.O.W.E.R.

Ця матриця визначає операційні межі контракту релізу `v3.8.4` (`core-cli-mcp-v1`). Вона
відділяє автоматизоване покриття життєвого циклу від доказів для model-backed
режимів, фізичних хостів, GPU та якості пошуку. Зелений CI не сертифікує інший
хост, провайдер, корпус або envelope продуктивності.

## Поточна межа підтримки

| Платформа / середовище | Перевірено зараз | Умовно підтримується | Ця матриця не сертифікує |
| --- | --- | --- | --- |
| Linux, Python 3.13–3.14 і Rust 1.90+ | Ubuntu CI запускає Rust (`fmt`, `clippy`, `test`), повний Python suite, Ruff, MyPy, `tach`, documentation і release-contract gates; package smoke перевіряє wheel/sdist поза checkout. | Dense, reranked і provider-backed workflows потребують локального model cache або зовнішнього OpenAI-сумісного HTTP SPI і реально прив'язаного provider. | Host-independent latency, GPU benefit, ANN recall і якість reranker поза опублікованими release receipts. |
| POWER MCPFS Bridge (опційний плагін) | Винесений опційний плагін (`plugins/power-plugin-mcpfs/`) перевіряється в CI через UDS `SO_PEERCRED` делегування до `powerd` (без FUSE3-адаптера монтування); вбудовану FUSE3-обгортку та `tests/mcpfs/` вилучено з ядра у `v3.8.0`. | Лише opt-in (вимкнено за замовчуванням); делегує діагностику `powerd` через автентифікований UDS замість монолітних обробників у процесі. | Історичний живий бенчмарк `openai/mcpfs@48b359f59fb5` у `docs/mcpfs/evidence/benchmark_results.json` передує винесенню у `v3.8.0`; інтерактивний OAuth, sampling, prompts і elicitation залишаються непідтримуваними в upstream. |
| macOS | Відкладено на невизначений строк для `v3.8.4`; macOS CI та release upgrade evidence не заявляються. | Цільового релізу не заплановано. Майбутня пропозиція потребує названого runner, owner і свіжих receipts. | Усі claims сумісності, продуктивності, GPU, dense real-vault і reranker для macOS. |
| Hosted Windows CI | Відкладено на невизначений строк для `v3.8.4`; Windows CI та release upgrade evidence не заявляються. | Цільового релізу не заплановано. Майбутня пропозиція потребує названого runner, owner і свіжих receipts. | Усі claims lifecycle, provider, performance, GPU, dense real-vault і quality для Windows. |
| Фізичний Windows 11 25H2 | Відкладено на невизначений строк для `v3.8.4`; installation guide є лише інформаційним і не є release certification. | Цільового релізу не заплановано. Майбутня пропозиція потребує точних host/artifact receipts. | Фізична сумісність Windows, GPU performance, CUDA availability і latency claims. |

## Офіційні профілі розгортання

| Профіль | Обов'язковий runtime | Вимога Docker | Контракт canonical vault | Підтримуваний scope |
| --- | --- | --- | --- | --- |
| **A — headless / agent server** | Нативний Rust `powerd` (`powerd.sock`, `SO_PEERCRED`), CLI `power` із `power mcp-proxy` (або HTTP MCP `2026-07-28`), sidecar `power-knowledge` (обов'язковий для нативного lexical/hybrid пошуку) та/або перехідний `power-framework[mcp]` (`power-mcp` stdio) із host-side POWER Skill і одним canonical vault. | Немає. Docker і Web UI не є передумовами. | `powerd` володіє канонічним журналом SQLite WAL; sidecar і перехідні інструменти працюють у тій самій межі vault. Web container відсутній. | Повна POWER-інсталяція для налаштованого local MCP і лексичного пошуку (нативні маршрути пошуку `powerd` потребують запущеного `power-knowledge` sidecar — без нього повертають degraded порожні `hits`; перехідний `power-framework[mcp]` виконує FTS напряму). Semantic/reranked залишається умовним до явного evidence моделей/SPI provider. |
| **B — full human + agent server** | Усе з Profile A плюс один окремо зібраний тонкий статичний SPA-контейнер `power-web` із `deploy/web/` (релізи `v3.7.15`–`v3.8.4` `core-cli-mcp-v1` не публікують готовий Web-образ; код живе в `web/` і `deploy/web/`). | Потрібен лише для Web UI. | Нуль bind-монтів хостового vault (`:/brain`) або SQLite. Контейнер віддає статичні асети + `/healthz` і same-origin проксіює `/api/*` та `/mcp` до хостового `powerd` (`POWERD_API_URL=http://host.docker.internal:7420`). | Автентифікований non-root Web UI на host loopback `127.0.0.1:8080`; HTTP `POST /api/v1/exec` заблоковано на `readonly` (`403` для `workspace_write`). Web MCP-сервіси відсутні. |

У розгортаннях Profile B запис у журнал `powerd` серіалізується всередині
хостового `powerd` без контейнерного SQLite WAL чи bind-монту vault (якщо
також увімкнено перехідний `power-mcp`, його схвалені записи нотаток vault
йдуть через `ApplicationService`, а не через актор журналу `powerd`). Віддалений
доступ до Web потребує authenticated reverse proxy, Tailscale або еквівалентного
trusted access layer.

## Правила доказів для агентів

- `tested` означає лише lifecycle coverage. Це доказ названого command path на
  названому runner і версії Python.
- `conditional` означає precondition, а не успішний runtime claim. Перед dense
  роботою перевіряйте `power doctor --json` і вимагайте active provider readback.
- `unsupported` або відсутній evidence — stop condition. Не робіть мовчазний
  fallback з явно запитаного GPU provider на CPU.
- Для real vault потрібні immutable generation, повне coverage, content-free
  retrieval receipt, cold/warm/process/MCP controls і resource attribution,
  перш ніж робити latency або ranking claims.

## Джерело правди

Виконувані перевірки живуть у [CI](https://github.com/weby-homelab/power-framework/blob/main/.github/workflows/ci.yml), release
workflow — у [release.yml](https://github.com/weby-homelab/power-framework/blob/main/.github/workflows/release.yml), а фізична
процедура Windows — у [windows-11-installation.ua.md](windows-11-installation.ua.md),
але Windows і macOS не входять до межі `v3.8.4` та не мають запланованого
release target.
Архітектурні рішення, поточний стан і межі релізу зафіксовані в
[ADR-0009](adr/0009-hybrid-rust-powerd-control-plane.md),
[`release-3.8.4.md`](release-3.8.4.md) та [`plans/STATUS.md`](plans/STATUS.md).
