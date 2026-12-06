# POWER MCPFS Bridge — Performance & Token-Efficiency Benchmark

## Historical Methodology (v3.7.x Pre-Extraction Baseline)

Controlled three-arm A1/A2/B comparison originally executed on `s-book` (Linux x86_64, `POWER_MODEL_OFFLINE=1`, `HF_HUB_OFFLINE=1`, `OMP_NUM_THREADS=4`, isolated 12-note FTS-indexed temp vault per arm, 1 cold + 2 warmup discarded + 20 warm measured iterations per scenario, 4 parallel workers) using the retired v3.7 monolith benchmark harness (`scripts/benchmark_mcpfs_vs_mcp.py`, removed in v3.8 when MCPFS moved into detached `plugins/power-plugin-mcpfs/`).

- **Baseline A1 (Unrestricted Native MCP):** v3.7 `power-mcp` over `stdio` (20 tools exposed).
- **Baseline A2 (Policy-Matched Native MCP):** v3.7 `power-mcp` over `stdio` with `POWER_MCP_POLICY_PROFILE=readonly` (10 tools exposed — identical policy to B).
- **Candidate B (POWER MCPFS Bridge):** `mcpfs-fusefs` (pinned `48b359f59fb5`) mounted over legacy `power_framework.mcpfs.server` (`readonly`, 10 tools exposed). For v3.8+, native compact MCP (`7` tools via Rust `power-mcp`) and detached `plugins/power-plugin-mcpfs/` delegating to `powerd` replace this experimental server.
- **Token estimation method (disclosed):** Deterministic approximation `ceil(len(text) / 4)` and raw UTF-8 byte count (not a vendor billing tokenizer).
- **Cache & threading disclosure:** `mcp==2.2.0` `ReadResourceResult` emits `ttlMs=0` (disabling `mcpfs-vfs`'s 30s in-memory resource cache), while FUSE kernel `entry`/`attr` TTL (`1s`) remains active. `mcpfs` resource handlers and `handoff_work` dispatch via `run_blocking()` (10ms polling floor), whereas native `read_sub_index` reads directly on the async event loop.
- **Evidence JSON:** [`docs/mcpfs/evidence/benchmark_results.json`](evidence/benchmark_results.json) (`schema_version: power.mcpfs.benchmark.v2`).

## Empirical Results

| Metric | A1: Native `power-mcp` (20 tools) | A2: Native `power-mcp` `readonly` (10 tools) | B: POWER MCPFS Bridge (`readonly`, 10 tools) |
| --- | --- | --- | --- |
| Startup / Mount Readiness | `537.629 ms` | `500.509 ms` | `823.734 ms` (`+323.225 ms` vs A2) |
| Discovery Payload (Bytes / Tokens `chars/4`) | `21,220 B` / `5,304` | `8,863 B` / `2,216` | `2,481 B` / `621` (`search` x2 + `--help` x2) |
| Discovery + `SKILL.md` (`4,030 B` / `1,004` tok) | `5,304` | `2,216` | `1,625` (`-26.67%` vs A2; `-69.36%` vs A1) |
| Discovery Latency | `3.408 ms` | `2.312 ms` | `16.587 ms` |
| Memory Search (cold / warm p50 / warm p95) | `37.558` / `12.464` / `13.240 ms` | `13.070` / `12.179` / `13.184 ms` | `15.002` / `17.709` / `19.754 ms` (`+5.530 ms` vs A2) |
| Project Context (cold / warm p50 / warm p95) | `12.993` / `12.582` / `14.001 ms` | `14.259` / `13.077` / `13.792 ms` | `19.302` / `19.412` / `20.180 ms` |
| Document Read (in-proc vs `cat`) | `1.504` / `0.751` / `0.995 ms` | `4.871` / `1.404` / `2.939 ms` | In-proc: `14.659` / `14.264` / `14.621 ms`; `/bin/cat`: `19.534` / `19.402` / `19.811 ms` |
| Skill Read (`cat skills/power/SKILL.md`) | N/A (`0` native resources) | N/A | `19.558` / `18.369` / `19.608 ms` |
| Task Status (`cat resources/power/tasks/index.json`) | `13.514` / `15.249` / `15.515 ms` | Denied in `readonly` | `18.517` / `18.555` / `19.099 ms` |
| 4-Worker Parallel Search | `36.623 ms` | `23.110 ms` | `42.642 ms` |
| Server Peak RSS (`VmHWM`) | `83,492 KiB` | `83,444 KiB` | `103,180 KiB` sum (`13,856` FUSE + `89,324` Python) |
| Server / Client CPU Time | `1.10 s` / `0 s` | `0.96 s` / `0 s` | `1.78 s` server + `0.5959 s` client subprocesses |
| Errors / Success Rate | `0` / `1.0` | `0` / `1.0` | `0` / `1.0` (`146` total calls) |

## Honest Trade-Off Analysis

- **Where MCPFS clearly wins:**
  - **Initial catalog context footprint:** Progressive discovery shrinks tool discovery schemas by **88.29%** vs unrestricted 20-tool `power-mcp` (`5,304` → `621` tokens) and by **71.98%** vs policy-matched 10-tool `power-mcp` (`2,216` → `621` tokens), remaining **26.67% smaller** even when including the entire static `skills/power-mcpfs/SKILL.md` prompt (`1,004` tokens). Savings grow further if POWER adds more tools or multiple MCP servers are mounted.
  - **Shell-native agent ergonomics & skill exposure:** Agents with terminal-only access (`bash`, `cat`, `ls`) gain read-only access to scoped `resources/` and verified `skills/` without needing native MCP client integration.
- **Where Native MCP wins (honest non-advantage scenarios):**
  - **Per-call latency & CPU:** With `ttlMs=0` (fresh reads, no stale 30s resource cache) and `run_blocking()`, every MCPFS file/tool call pays FUSE + stdio + shell/subprocess spawn overhead (`+5.53 ms` p50 on search, `+12.86–18.00 ms` p50 on single document reads, plus `0.5959 s` client subprocess CPU across 146 calls).
  - **LLM turn overhead:** Progressive discovery (`$MOUNT/search` + `--help`) requires extra shell turns in an agent's reasoning loop, which consume model input/output tokens if used for many tiny calls.
  - **Startup & memory:** Mounting FUSE3 adds `+323.2 ms` startup time and `+19,736 KiB` unshared `VmHWM` sum (`~13.5 MiB` for `mcpfs-fusefs`).
  - **Conclusion:** Native `power-mcp` remains faster and lighter per-RPC for frequent tool invocations; MCPFS Bridge is beneficial when upfront tool-schema context budget or uniform Linux filesystem access across heterogeneous CLI agents is the bottleneck.
