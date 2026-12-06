"""Controlled A1/A2/B benchmark comparing Native POWER MCP vs POWER MCPFS Bridge."""

from __future__ import annotations

import asyncio
import json
import math
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client

from power_framework.core import ApplicationService, RequestContext, enforce_cpu_throttling_env
from power_framework.core.indexer import run_generate_hierarchical_index
from power_framework.mcpfs.lifecycle import (
    apply_install_plan,
    build_install_plan,
    mount,
    unmount,
)

UPSTREAM_DIR = Path("/home/weby/projects/openai-mcpfs-upstream")
UPSTREAM_BIN = UPSTREAM_DIR / "target" / "release" / "mcpfs-fusefs"


def _estimate_tokens(text: str) -> dict[str, int]:
    """Deterministic token estimate (UTF-8 chars/4 and whitespace words, disclosed)."""
    utf8_bytes = len(text.encode("utf-8"))
    return {
        "utf8_bytes": utf8_bytes,
        "chars_div_4": math.ceil(len(text) / 4),
        "whitespace_words": len(text.split()),
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 3)


def _summarize_latencies(samples_ms: list[float], *, warmup_discard: int = 2) -> dict[str, float]:
    """Separate cold iteration 0 from steady-state warm percentiles."""
    if not samples_ms:
        return {"cold_ms": 0.0, "warm_mean_ms": 0.0, "warm_p50_ms": 0.0, "warm_p95_ms": 0.0}
    warm = (
        samples_ms[1 + warmup_discard :]
        if len(samples_ms) > (1 + warmup_discard)
        else samples_ms[1:]
    )
    if not warm:
        warm = samples_ms
    return {
        "cold_ms": round(samples_ms[0], 3),
        "warm_mean_ms": round(statistics.mean(warm), 3),
        "warm_p50_ms": _percentile(warm, 50.0),
        "warm_p95_ms": _percentile(warm, 95.0),
    }


def _proc_vm_hwm_kib(pid: int) -> int:
    """Read peak RSS (VmHWM) in KiB from ``/proc/<pid>/status``."""
    try:
        for line in Path(f"/proc/{pid}/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def _proc_cpu_seconds(pid: int) -> float:
    """Read user+sys CPU time in seconds from ``/proc/<pid>/stat``."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split(") ", 1)[1].split()
        utime = int(fields[11])
        stime = int(fields[12])
        ticks = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        return round((utime + stime) / ticks, 4)
    except (OSError, ValueError, IndexError):
        return 0.0


def _find_child_pids(parent_pid: int, *, name_hint: str) -> list[int]:
    children: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat_text = (entry / "stat").read_text(encoding="utf-8")
            ppid = int(stat_text.split(") ", 1)[1].split()[1])
            if ppid != parent_pid:
                continue
            cmd = (entry / "cmdline").read_bytes().decode("utf-8", errors="replace")
            if name_hint in cmd:
                children.append(int(entry.name))
        except (OSError, ValueError, IndexError):
            continue
    return children


def _children_cpu_seconds() -> float:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(usage.ru_utime + usage.ru_stime)


def _prepare_vault(vault: Path) -> None:
    for folder in ("01_Projects/alpha", "02_Areas/infra", "03_Resources"):
        (vault / folder).mkdir(parents=True, exist_ok=True)
    for i in range(12):
        folder = "01_Projects/alpha" if i < 6 else "03_Resources"
        (vault / folder / f"note_{i:02d}.md").write_text(
            "---\n"
            f"type: {'Project' if i < 6 else 'Resource'}\n"
            f'title: "Benchmark Note {i}"\n'
            f'description: "Benchmark fixture note number {i} covering MCPFS and POWER"\n'
            f"tags: [benchmark, {'alpha' if i < 6 else 'ops'}]\n"
            "timestamp: 2026-12-01T10:00:00+00:00\n"
            "---\n\n"
            f"# Benchmark Note {i}\n\n"
            "BenchmarkKeywordVector local-first control plane retrieval and FUSE mount benchmark.\n",
            encoding="utf-8",
        )
    run_generate_hierarchical_index(vault)
    service = ApplicationService(vault)
    service.task(
        action="create",
        task_id="bench-task-1",
        values={
            "title": "Benchmark task status check",
            "objective": "Compare MCP vs MCPFS task status inspection",
            "owner": "benchmark",
            "state": "submitted",
            "next_action": "verify",
        },
        context=RequestContext(actor="benchmark", authority="propose"),
    )
    service.sync_vault(
        fts_only=True,
        context=RequestContext(actor="benchmark", authority="apply"),
    )


async def _run_native_mcp_bench(
    vault: Path,
    *,
    policy_profile: str | None,
    iterations: int = 20,
    warmup_discard: int = 2,
) -> dict[str, Any]:
    env = os.environ.copy()
    env.update(
        {
            "POWER_VAULT_DIR": str(vault),
            "POWER_MODEL_OFFLINE": "1",
            "HF_HUB_OFFLINE": "1",
            "OMP_NUM_THREADS": "4",
            "POWER_EMBED_NUM_THREADS": "4",
        }
    )
    if policy_profile is not None:
        env["POWER_MCP_POLICY_PROFILE"] = policy_profile
    else:
        env.pop("POWER_MCP_POLICY_PROFILE", None)
        env.pop("POWER_MCPFS_PROFILE", None)
        env.pop("POWER_MCPFS_ENABLED", None)

    params = StdioServerParameters(
        command=str(Path(sys.executable).with_name("power-mcp")),
        args=[],
        env=env,
    )
    t_start = time.perf_counter()
    mcp_requests = 0
    errors = 0
    successes = 0
    total_calls = 0
    total_iter = iterations + warmup_discard + 1

    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        startup_ms = round((time.perf_counter() - t_start) * 1000.0, 3)

        server_pids = _find_child_pids(os.getpid(), name_hint="power-mcp")

        # 1. Tool discovery (full catalog exposed under this policy)
        t0 = time.perf_counter()
        tools_resp = await session.list_tools()
        discovery_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        mcp_requests += 1
        total_calls += 1
        successes += 1
        catalog_json = json.dumps(
            [t.model_dump(by_alias=True, exclude_none=True) for t in tools_resp.tools],
            ensure_ascii=False,
        )

        # 2. Memory search
        search_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = await session.call_tool(
                "search_vault_tool",
                {"query": "BenchmarkKeywordVector", "max_results": 5},
            )
            search_lat.append((time.perf_counter() - t0) * 1000.0)
            mcp_requests += 1
            total_calls += 1
            if res.is_error or not res.content:
                errors += 1
            else:
                successes += 1

        # 3. Project context
        ctx_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = await session.call_tool(
                "get_memory_context",
                {"query": "BenchmarkKeywordVector"},
            )
            ctx_lat.append((time.perf_counter() - t0) * 1000.0)
            mcp_requests += 1
            total_calls += 1
            if res.is_error or not res.content:
                errors += 1
            else:
                successes += 1

        # 4. Document / sub-index read
        doc_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = await session.call_tool(
                "read_sub_index",
                {"category": "01_Projects", "page": 1},
            )
            doc_lat.append((time.perf_counter() - t0) * 1000.0)
            mcp_requests += 1
            total_calls += 1
            if res.is_error or not res.content:
                errors += 1
            else:
                successes += 1

        # 5. Task status (when permitted by policy; handoff_work is operator-only in readonly)
        task_lat: list[float] = []
        task_supported = any(t.name == "handoff_work" for t in tools_resp.tools)
        if task_supported:
            for _ in range(total_iter):
                t0 = time.perf_counter()
                res = await session.call_tool("handoff_work", {"action": "list"})
                task_lat.append((time.perf_counter() - t0) * 1000.0)
                mcp_requests += 1
                total_calls += 1
                if res.is_error or not res.content:
                    errors += 1
                else:
                    successes += 1

        # 6. Parallel requests (4 concurrent)
        t0 = time.perf_counter()
        par_results = await asyncio.gather(
            *(
                session.call_tool(
                    "search_vault_tool",
                    {"query": "BenchmarkKeywordVector", "max_results": 3},
                )
                for _ in range(4)
            )
        )
        parallel_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        mcp_requests += 4
        total_calls += 4
        for res in par_results:
            if res.is_error or not res.content:
                errors += 1
            else:
                successes += 1

        rss_kib = sum(_proc_vm_hwm_kib(pid) for pid in server_pids)
        cpu_s = round(sum(_proc_cpu_seconds(pid) for pid in server_pids), 4)

    return {
        "transport": (
            f"native_power_mcp_stdio_{policy_profile}"
            if policy_profile
            else "native_power_mcp_stdio_full"
        ),
        "policy_profile": policy_profile or "unrestricted_native",
        "startup_ms": startup_ms,
        "tool_count_exposed": len(tools_resp.tools),
        "discovery_ms": discovery_ms,
        "discovery_tokens": _estimate_tokens(catalog_json),
        "scenarios": {
            "memory_search": _summarize_latencies(search_lat, warmup_discard=warmup_discard),
            "project_context": _summarize_latencies(ctx_lat, warmup_discard=warmup_discard),
            "document_read": _summarize_latencies(doc_lat, warmup_discard=warmup_discard),
            "task_status": (
                _summarize_latencies(task_lat, warmup_discard=warmup_discard)
                if task_supported
                else None
            ),
            "parallel_4_workers_total_ms": parallel_ms,
        },
        "mcp_request_count": mcp_requests,
        "total_calls": total_calls,
        "errors": errors,
        "success_rate": round(successes / total_calls, 4) if total_calls else 0.0,
        "server_peak_rss_kib": rss_kib,
        "server_cpu_time_s": cpu_s,
    }


def _run_mcpfs_bench(
    vault: Path,
    tmp_dir: Path,
    *,
    iterations: int = 20,
    warmup_discard: int = 2,
) -> dict[str, Any]:
    data_root = tmp_dir / "data"
    runtime_root = tmp_dir / "rt"
    plan = build_install_plan(source_dir=UPSTREAM_DIR, binary=UPSTREAM_BIN, data_root=data_root)
    apply_install_plan(plan, approved=True)

    cpu_children_before = _children_cpu_seconds()
    t_start = time.perf_counter()
    mounted = mount(
        vault,
        scope="bench",
        profile="readonly",
        enable=True,
        runtime_root=runtime_root,
        data_root=data_root,
    )
    startup_ms = round((time.perf_counter() - t_start) * 1000.0, 3)
    mp = Path(mounted["mountpoint"])
    fuse_pid = int(mounted["pid"])
    child_pids = _find_child_pids(fuse_pid, name_hint="power_framework.mcpfs.server")

    errors = 0
    successes = 0
    total_calls = 0
    mcp_tool_calls = 0
    total_iter = iterations + warmup_discard + 1

    try:
        # 1. Progressive tool discovery covering BOTH tools invoked in this benchmark
        t0 = time.perf_counter()
        search_tools_out = subprocess.run(  # noqa: S603
            [str(mp / "search"), "--tools", "search"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        search_mem_out = subprocess.run(  # noqa: S603
            [str(mp / "search"), "--tools", "memory"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        help_search_out = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "search_vault_tool"), "--help"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        help_ctx_out = subprocess.run(  # noqa: S603
            [str(mp / "tools" / "get_memory_context"), "--help"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        discovery_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        total_calls += 4
        successes += 4
        discovery_text = "\n".join(
            [search_tools_out, search_mem_out, help_search_out, help_ctx_out]
        )
        discovery_tokens = _estimate_tokens(discovery_text)

        skill_path = Path(__file__).resolve().parents[1] / "skills" / "power-mcpfs" / "SKILL.md"
        skill_prompt_tokens = _estimate_tokens(skill_path.read_text(encoding="utf-8"))

        # 2. Memory search (shell -> ioctl -> MCP)
        search_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = subprocess.run(  # noqa: S603
                [
                    str(mp / "tools" / "search_vault_tool"),
                    "--query",
                    "BenchmarkKeywordVector",
                    "--max_results=5",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            search_lat.append((time.perf_counter() - t0) * 1000.0)
            mcp_tool_calls += 1
            total_calls += 1
            if res.returncode == 0 and res.stdout.strip():
                successes += 1
            else:
                errors += 1

        # 3. Project context
        ctx_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = subprocess.run(  # noqa: S603
                [str(mp / "tools" / "get_memory_context"), "--query", "BenchmarkKeywordVector"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            ctx_lat.append((time.perf_counter() - t0) * 1000.0)
            mcp_tool_calls += 1
            total_calls += 1
            if res.returncode == 0 and res.stdout.strip():
                successes += 1
            else:
                errors += 1

        # 4. Document read via direct Python POSIX open AND via `cat` subprocess
        doc_path = mp / "resources" / "power" / "catalog" / "01_Projects" / "_index.md"
        doc_inproc_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            try:
                content = doc_path.read_text(encoding="utf-8")
                ok = bool(content)
            except OSError:
                ok = False
            doc_inproc_lat.append((time.perf_counter() - t0) * 1000.0)
            total_calls += 1
            if ok:
                successes += 1
            else:
                errors += 1

        doc_cat_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = subprocess.run(  # noqa: S603
                ["/bin/cat", str(doc_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            doc_cat_lat.append((time.perf_counter() - t0) * 1000.0)
            total_calls += 1
            if res.returncode == 0 and res.stdout:
                successes += 1
            else:
                errors += 1

        # 5. Skill read directly from mounted filesystem (`cat` subprocess)
        mounted_skill_path = mp / "skills" / "power" / "SKILL.md"
        skill_cat_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = subprocess.run(  # noqa: S603
                ["/bin/cat", str(mounted_skill_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            skill_cat_lat.append((time.perf_counter() - t0) * 1000.0)
            total_calls += 1
            if res.returncode == 0 and res.stdout:
                successes += 1
            else:
                errors += 1

        # 6. Task status directly from mounted filesystem (in-proc & `cat`)
        task_path = mp / "resources" / "power" / "tasks" / "index.json"
        task_cat_lat: list[float] = []
        for _ in range(total_iter):
            t0 = time.perf_counter()
            res = subprocess.run(  # noqa: S603
                ["/bin/cat", str(task_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            task_cat_lat.append((time.perf_counter() - t0) * 1000.0)
            total_calls += 1
            if res.returncode == 0 and res.stdout:
                successes += 1
            else:
                errors += 1

        # 7. Parallel requests (4 concurrent workers <= S-Book 4-thread mandate)
        def _run_one(_: int) -> int:
            return subprocess.run(  # noqa: S603
                [
                    str(mp / "tools" / "search_vault_tool"),
                    "--query",
                    "BenchmarkKeywordVector",
                    "--max_results=3",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=False,
            ).returncode

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            par_codes = list(pool.map(_run_one, range(4)))
        parallel_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        mcp_tool_calls += 4
        total_calls += 4
        for code in par_codes:
            if code == 0:
                successes += 1
            else:
                errors += 1

        all_pids = [fuse_pid, *child_pids]
        fuse_rss_kib = _proc_vm_hwm_kib(fuse_pid)
        backend_rss_kib = sum(_proc_vm_hwm_kib(pid) for pid in child_pids)
        server_cpu_s = round(sum(_proc_cpu_seconds(pid) for pid in all_pids), 4)
        tool_count = len(list((mp / "tools").iterdir()))
    finally:
        unmount("bench", runtime_root=runtime_root)

    client_subproc_cpu_s = round(max(0.0, _children_cpu_seconds() - cpu_children_before), 4)
    return {
        "transport": "power_mcpfs_fuse3_bridge",
        "policy_profile": "readonly",
        "startup_ms": startup_ms,
        "tool_count_exposed": tool_count,
        "discovery_ms": discovery_ms,
        "discovery_tokens": discovery_tokens,
        "skill_prompt_tokens_disclosed": skill_prompt_tokens,
        "scenarios": {
            "memory_search": _summarize_latencies(search_lat, warmup_discard=warmup_discard),
            "project_context": _summarize_latencies(ctx_lat, warmup_discard=warmup_discard),
            "document_read_inproc": _summarize_latencies(
                doc_inproc_lat, warmup_discard=warmup_discard
            ),
            "document_read_cat_subproc": _summarize_latencies(
                doc_cat_lat, warmup_discard=warmup_discard
            ),
            "skill_read_cat_subproc": _summarize_latencies(
                skill_cat_lat, warmup_discard=warmup_discard
            ),
            "task_status_cat_subproc": _summarize_latencies(
                task_cat_lat, warmup_discard=warmup_discard
            ),
            "parallel_4_workers_total_ms": parallel_ms,
        },
        "mcp_tool_call_count": mcp_tool_calls,
        "total_calls": total_calls,
        "errors": errors,
        "success_rate": round(successes / total_calls, 4) if total_calls else 0.0,
        "fuse_pid_rss_kib": fuse_rss_kib,
        "backend_rss_kib": backend_rss_kib,
        "combined_unshared_sum_rss_kib": fuse_rss_kib + backend_rss_kib,
        "server_cpu_time_s": server_cpu_s,
        "client_subproc_cpu_time_s": client_subproc_cpu_s,
    }


def main() -> int:
    enforce_cpu_throttling_env()
    os.environ["POWER_MODEL_OFFLINE"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"

    output_path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "mcpfs"
        / "evidence"
        / "benchmark_results.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        vault_a1 = tmp_dir / "vault_a1"
        vault_a2 = tmp_dir / "vault_a2"
        vault_b = tmp_dir / "vault_b"
        for v in (vault_a1, vault_a2, vault_b):
            _prepare_vault(v)

        native_full = asyncio.run(_run_native_mcp_bench(vault_a1, policy_profile=None))
        native_readonly = asyncio.run(_run_native_mcp_bench(vault_a2, policy_profile="readonly"))
        mcpfs = _run_mcpfs_bench(vault_b, tmp_dir)

    full_tok = native_full["discovery_tokens"]["chars_div_4"]
    ro_tok = native_readonly["discovery_tokens"]["chars_div_4"]
    mcpfs_tok = mcpfs["discovery_tokens"]["chars_div_4"]
    mcpfs_plus_skill_tok = mcpfs_tok + mcpfs["skill_prompt_tokens_disclosed"]["chars_div_4"]

    report = {
        "schema_version": "power.mcpfs.benchmark.v2",
        "generated_at": datetime.now(UTC).isoformat(),
        "methodology": {
            "token_estimation": "Deterministic approximation: ceil(len(text)/4) and UTF-8 bytes; not billing tokens.",
            "warm_iterations": 20,
            "warmup_discarded": 2,
            "cold_iterations": 1,
            "parallel_workers": 4,
            "offline_mode": True,
            "isolated_vaults_per_arm": True,
            "vault_notes_per_arm": 12,
            "rss_note": "combined_unshared_sum_rss_kib sums VmHWM across fuse and python backend without deduplicating shared libc pages.",
            "cache_and_threading_note": (
                "mcp==2.2.0 ReadResourceResult emits ttlMs=0 (disabling mcpfs-vfs 30s resource cache), "
                "while FUSE kernel entry/attr TTL=1s remains active; native handoff_work uses run_blocking() "
                "(10ms polling floor), whereas read_sub_index and mcpfs read_scoped_resource run directly."
            ),
        },
        "native_mcp_full": native_full,
        "native_mcp_readonly": native_readonly,
        "mcpfs_bridge": mcpfs,
        "comparison": {
            "discovery_reduction_vs_full_20_tools_pct": (
                round(((full_tok - mcpfs_tok) / full_tok) * 100.0, 2) if full_tok else 0.0
            ),
            "discovery_reduction_vs_matched_readonly_10_tools_pct": (
                round(((ro_tok - mcpfs_tok) / ro_tok) * 100.0, 2) if ro_tok else 0.0
            ),
            "discovery_plus_skill_vs_matched_readonly_pct": (
                round(((ro_tok - mcpfs_plus_skill_tok) / ro_tok) * 100.0, 2) if ro_tok else 0.0
            ),
            "startup_overhead_vs_readonly_ms": round(
                mcpfs["startup_ms"] - native_readonly["startup_ms"], 3
            ),
            "memory_search_warm_p50_delta_vs_readonly_ms": round(
                mcpfs["scenarios"]["memory_search"]["warm_p50_ms"]
                - native_readonly["scenarios"]["memory_search"]["warm_p50_ms"],
                3,
            ),
            "document_read_cat_warm_p50_delta_vs_readonly_ms": round(
                mcpfs["scenarios"]["document_read_cat_subproc"]["warm_p50_ms"]
                - native_readonly["scenarios"]["document_read"]["warm_p50_ms"],
                3,
            ),
            "document_read_inproc_warm_p50_delta_vs_readonly_ms": round(
                mcpfs["scenarios"]["document_read_inproc"]["warm_p50_ms"]
                - native_readonly["scenarios"]["document_read"]["warm_p50_ms"],
                3,
            ),
            "server_rss_delta_vs_readonly_kib": (
                mcpfs["combined_unshared_sum_rss_kib"] - native_readonly["server_peak_rss_kib"]
            ),
        },
    }
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
