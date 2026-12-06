# POWER — Статус і робочий протокол (Solo-Engineer)

> **Джерела правди:** коміти = `git log` та GitHub Releases; задачі = GitHub Issues і Milestones; архітектура = `docs/adr/`. Окремі Admission PR, Closure Reconciliation PR і ручне переписування SHA у Markdown **скасовано**.

## Робочий режим

1. **1 задача = 1 PR:** код + тести + коротке оновлення документації в одному PR від свіжого `main`.
2. **Незмінні гейти якості й безпеки:** `11/11` required CI checks, CodeQL, GPG-підпис (`2D49E810C7F2527E`), protected normal merge (`SOLO_MAINTAINER`), `authority > relevance`, `query_side_writes == 0`, `scope_escape == 0`, `prompt_injection == 0`.
3. **Перевірка якості пошуку (без one-shot культу `v1.7+`):**
   - Інваріанти безпеки й авторитетності перевіряються детермінованими `pytest`-тестами в CI.
   - Якість (`Recall@5`, `MRR`, `nDCG`) перевіряється одним живим регресійним набором на режимах `FAST` (лексика) та `BALANCED` (реальний dense після фіксу `F-01`; `benchmarks/power38/living_regression/` + `scripts/run_living_benchmark.py`). Знайдено баг → фікс → перезапуск того самого тесту.
4. **Правило «2 тижні до живого dogfooding»:** якщо гілка/фаза триває довше 2 тижнів і не запускається на реальному `/brain` — спрощувати й випускати робочий зріз.
5. **Жорсткий мораторій до релізу `v3.8.0` на S-Book:** 0 годин на EmbeddingGemma 2, PostgreSQL, pgvector, AGE, S3/MinIO, A2A, GUI, нові мета-промпти та переписування старих handoff-ів.

## Дорожня карта релізів

| Версія | Фокус | Ключовий обсяг | Статус |
|---|---|---|---|
| **`v3.8.0`** | **Hybrid Rust + Python Control Plane (`ADR-0009`)** | Single-writer Rust daemon `powerd`, `power-ledger`, `power-broker` (Landlock/SSRF/redaction), MCP `2026-07-28`, `power-knowledge` sidecar over SPI, thin static SPA `web/` (без vault bind-монтів). Реліз `v3.8.0` ([English](../release-3.8.0.md) / [UA](../release-3.8.0.ua.md)) | **READY FOR RELEASE** |
| **`v3.9.0`** | **Capture + Queue** | `power.observation.v1`, SQLite `IndexWorkQueue`, 1–2 адаптери (Codex / OpenCode / Antigravity) | **PLANNED** |
| **`v3.10.0`** | **Views + Graphs + Handoff** | SQLite `EvidenceGraph` / `ExecutionGraph`, `LocalCAS`, уніфікація `.power/tasks` vs `work-packets`, Chaos + Zero-Explanation Handoff тест | **PLANNED** |
| **Post-3.10** | **Опційно (за фактом вузького місця)** | EmbeddingGemma 2 (ADR-0009), Fleet GPU Builder, Docker GUI Cockpit v2, Remote MCP / Hub (Postgres/pgvector/AGE/S3) | **DEFERRED** |

## Опорна база

- Активна гілка супроводу попередньої серії: `release/3.7` (`v3.7.17`).
- Архівні плани до реструктуризації `v3.8.0` збережено в тезі [`v3.7.17`](https://github.com/weby-homelab/power-framework/tree/v3.7.17/artifacts/project-state/archive/plans).

## Історичний контекст до переходу на ADR-0009

Попередній проміжний handoff `v3.7 -> v3.8` збережено в тезі `v3.7.17`: [handoff 2026-11-21](https://github.com/weby-homelab/power-framework/blob/v3.7.17/artifacts/project-state/handoffs/2026-11-21T002900Z_phase5e_living-benchmark_open-pr520.md).

- **Змерджено:** #518 (реформа), #519 (F-01), #520 (живий бенчмарк), #521 (Phase 5F: інкрементальна dense-індексація та ONNX external data). Герметичний прогін перевіряє dense-шлях та інваріанти; якість перевіряється окремим прогоном із BGE-M3.
- **PR 5 (#522):** discovery (#468), MCP stdio через SSH (#469), свіжість індексу (#470).
- **Далі після PR 5:** PR 6 (Phase 5G + #474) → PR 7 (реліз `v3.8.0`, dogfooding 2 тижні).
- **Інваріанти:** 1 задача = 1 PR, GPG-підпис, 11/11 CI + CodeQL, protected normal merge, жодного обходу гейтів.
