# POWER — Статус і робочий протокол (Solo-Engineer)

> **Джерела правди:** коміти = `git log` та GitHub Releases; задачі = GitHub Issues і Milestones; архітектура = `docs/adr/`. Окремі Admission PR, Closure Reconciliation PR і ручне переписування SHA у Markdown **скасовано**.

## Робочий режим

1. **1 задача = 1 PR:** код + тести + коротке оновлення документації в одному PR від свіжого `main`.
2. **Незмінні гейти якості й безпеки:** `11/11` required CI checks, CodeQL, GPG-підпис (`2D49E810C7F2527E`), protected normal merge (`SOLO_MAINTAINER`), `authority > relevance`, `query_side_writes == 0`, `scope_escape == 0`, `prompt_injection == 0`.
3. **Перевірка якості пошуку (без one-shot культу `v1.7+`):**
   - Інваріанти безпеки й авторитетності перевіряються детермінованими `pytest`-тестами в CI.
   - Якість (`Recall@5`, `MRR`, `nDCG`) перевіряється одним живим регресійним набором на режимах `FAST` (лексика) та `BALANCED` (реальний dense після фіксу `F-01`; `benchmarks/power38/living_regression/` + `scripts/run_living_benchmark.py`). Знайдено баг → фікс → перезапуск того самого тесту.
4. **Правило «2 тижні до живого dogfooding»:** якщо гілка/фаза триває довше 2 тижнів і не запускається на реальному `/brain` — спрощувати й випускати робочий зріз.
5. **Обмеження обсягу на `main` (`v3.8.4+`):** не розширювати поточний milestone роботами поза дорожньою картою (EmbeddingGemma 2, PostgreSQL, pgvector, AGE, S3/MinIO, A2A, GUI v2) до закриття поточних воріт.

## Дорожня карта релізів

| Версія | Фокус | Ключовий обсяг | Статус |
|---|---|---|---|
| **`v3.8.0`–`v3.8.4`** | **Hybrid Rust + Python Control Plane (`ADR-0009`)** | Single-writer Rust daemon `powerd`, `power-ledger`, `power-broker` (Landlock/SSRF/redaction), MCP `2026-07-28`, `power-knowledge` sidecar over SPI, thin static SPA `web/` (без vault bind-монтів), патчі `v3.8.1`–`v3.8.4` ([3.8.4](../release-3.8.4.md) · [3.8.0 EN](../release-3.8.0.md) · [3.8.0 UA](../release-3.8.0.ua.md)) | **RELEASED (`v3.8.4`)** |
| **`v3.9.0`** | **Approval + Capture + Queue** | Незалежне out-of-band схвалення людиною ([#550](https://github.com/weby-homelab/power-framework/issues/550)), пропозиція [read-only native MCP profile](POWER-3.9-READONLY-MCP-PROFILE.md), `power.observation.v1`, SQLite `IndexWorkQueue`, 1–2 адаптери (Codex / OpenCode / Antigravity) | **PLANNED** |
| **`v3.10.0`** | **Views + Graphs + Handoff** | SQLite `EvidenceGraph` / `ExecutionGraph`, `LocalCAS`, уніфікація `.power/tasks` vs `work-packets`, Chaos + Zero-Explanation Handoff тест | **PLANNED** |
| **Post-3.10** | **Опційно (за фактом вузького місця)** | EmbeddingGemma 2 (ADR-0009), Fleet GPU Builder, Docker GUI Cockpit v2, Remote MCP / Hub (Postgres/pgvector/AGE/S3) | **DEFERRED** |

## Опорна база

- Поточний реліз на `main`: **`v3.8.4`** (історичні гілки супроводу `release/*` закрито після уніфікації в `main`).
- Архівні плани до реструктуризації `v3.8.0` збережено в тезі [`v3.7.17`](https://github.com/weby-homelab/power-framework/tree/v3.7.17/artifacts/project-state/archive/plans).

## Історичний контекст до переходу на ADR-0009

Попередній проміжний handoff `v3.7 -> v3.8` збережено в тезі `v3.7.17`: [handoff 2026-11-21](https://github.com/weby-homelab/power-framework/blob/v3.7.17/artifacts/project-state/handoffs/2026-11-21T002900Z_phase5e_living-benchmark_open-pr520.md).

- **Змерджено:** #518 (реформа), #519 (F-01), #520 (живий бенчмарк), #521 (Phase 5F: інкрементальна dense-індексація та ONNX external data). Герметичний прогін перевіряє dense-шлях та інваріанти; якість перевіряється окремим прогоном із BGE-M3.
- **Перехід завершено:** `v3.8.0` (`ADR-0009`) опубліковано, після чого на `main` послідовно випущено патчі `v3.8.1`–`v3.8.4` (`#551`–`#566`).
- **Інваріанти:** 1 задача = 1 PR, GPG-підпис, 11/11 CI + CodeQL, protected normal merge, жодного обходу гейтів.
