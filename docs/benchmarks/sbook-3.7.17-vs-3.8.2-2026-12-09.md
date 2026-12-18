# S-Book benchmark: POWER 3.7.17 and 3.8.2

Date: 2026-12-09 UTC. This is a synthetic, single-host comparison, not a
production capacity claim. Both versions ran on the **same S-Book**; no
benchmark was run on PRXMX-01 and no production vault or service was used.

## Executive summary

The Python retrieval paths returned identical quality metrics on both synthetic
datasets. Three measured runs per version do not establish a statistically
reliable performance winner. The 3.8.2 Rust daemon was also tested separately;
its status operation is **not equivalent** to the 3.7.17 Python retrieval or
CLI-help operations and must not be used to calculate a version speedup.

## Environment and methodology

- Intel Core i7-1165G7, 8 logical CPUs, Linux, Python 3.14.4.
- Releases: `v3.7.17` commit `bc18ea03a5de5e76b0e24e8f1bfe3a36a3a9d6a8`;
  `v3.8.2` commit `6fea136160bbb5666b11ed170fb73e0621545ecc`.
- Isolated virtual environments, source archives, temporary vaults and caches;
  production `/brain`, sockets and indexes were not used. Identical dependency
  versions included NumPy 2.4.6, Pydantic 2.14.4 and PyYAML 6.0.4.
- M2-AUTO and CLI startup used the installed release wheels. The Living runner
  prepends the extracted tag's `src` directory to `sys.path`, so its tested
  implementation came from the source archive, not the installed wheel.
- `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and
  `POWER_EMBED_NUM_THREADS` were set to 2. The Python benchmarks also set
  `POWER_MODEL_OFFLINE=1` and `POWER_EGRESS_POLICY=deny`. This is a thread
  configuration, not a measured system-wide CPU quota.
- GitHub release wheel SHA-256 values were verified before installation:
  `3.7.17`:
  `e07bd4655e62675cb07f603bf7ab64593db6b9c1011ab86a94f30357fbe98f9a`;
  `3.8.2`:
  `6d506444bb8ee3ff56505475bb26f5f4ac6db39c4631b880fdd371c26b8ee80d`.
  The 3.8.2 Linux native archive SHA-256 was
  `0cb3390d671146084d70c18a2c3bc05081d7a37196e926c23f4fd8b3ee61d412`.
- The M2 runner and Living runner had identical SHA-256 values across the two
  source tags: `bd0dbee259e1f694116bee62bb9cdc1837eaac6cf44876cbfb25a23826060b15`
  and `66e159c3496ae08db345b994d2e69a678f6f03c7181323e8b02e6d684fb63cd5`,
  respectively. The shared M2 dataset manifest SHA-256 was
  `dd83b2f47dddf210d6c8799b511fd16708529842a0d8fb839943995a8a0d3700`.
- The system was not dedicated or tuned for benchmarking. Cache state,
  background activity, fixed run order and thermal effects can affect results.
  The small number of runs does not support a confidence interval or causal
  performance claim.

Guidance: [Google SRE on latency distributions and SLIs](https://sre.google/sre-book/service-level-objectives/)
and [pyperf on warmups, repetitions and system noise](https://pyperf.readthedocs.io/en/latest/run_benchmark.html).

## Results

### 1. M2-AUTO: synthetic FTS versus model-free hybrid

The same frozen corpus contains 100 documents, 228 queries and 416 qrels. Each
version ran the full gate three times after NumPy was installed in both venvs.
Each run passed the runner's configured gate; the reported elapsed time includes
index construction and both retrieval modes. Source archives have no `.git`
directory, so the separate evidence verifier rejected these three receipts per
version due to missing commit SHA. The runner's clean-tree field is **not** an
independent Git provenance check for those runs.

| Metric | 3.7.17 | 3.8.2 |
| --- | --- | --- |
| Runtime, seconds, all three runs | 39.817, 37.729, 37.091 | 39.139, 39.449, 36.960 |
| Median runtime, seconds | 37.729 | 39.139 |
| FTS nDCG@10 / MRR@10 / recall@5 | 0.5765 / 0.7067 / 0.6154 | 0.5765 / 0.7067 / 0.6154 |
| Hybrid nDCG@10 / MRR@10 / recall@5 | 0.5813 / 0.7138 / 0.6202 | 0.5813 / 0.7138 / 0.6202 |
| No-answer queries returning hits, FTS / hybrid | 14/20 / 20/20 | 14/20 / 20/20 |

No-answer counts are diagnostic rather than a gate. These qrels and relevance
judgments are synthetic, not human labels.

A separate control run from a clean detached worktree for each tag produced
38.737 s for 3.7.17 and 37.536 s for 3.8.2; both passed the runner and
`verify_m2_auto.py`, including commit-SHA validation. These control runs are
not included in the three-run timing table.

### 2. Living retrieval benchmark: deterministic embeddings

Each version ran three times with 36 queries per mode, 35 of which are scored
for ranking. The benchmark's `hermetic` embedder is fitted to the fixture and
is not BGE-M3. Query times below pool 108 observations per version and mode
(the same 36 queries repeated three times); p95 uses nearest rank. Observations
are correlated, so the tail numbers are descriptive, not production percentiles.

| Mode and metric | 3.7.17 | 3.8.2 |
| --- | --- | --- |
| FAST recall@5 / MRR / nDCG@10 | 0.7714 / 0.7714 / 0.7704 | 0.7714 / 0.7714 / 0.7704 |
| FAST p50 / p95, ms | 19.655 / 61.78 | 17.86 / 59.21 |
| BALANCED recall@5 / MRR / nDCG@10 | 1.0000 / 1.0000 / 0.9990 | 1.0000 / 1.0000 / 0.9990 |
| BALANCED p50 / p95, ms | 47.23 / 169.79 | 45.655 / 161.98 |
| Dense used, BALANCED | 36/36 each run | 36/36 each run |
| Invariants and degradation | zero / zero each run | zero / zero each run |

FAST recall@5 on the eight synthetic Ukrainian queries was 0.0 in both
versions; do not generalize this small fixture result to all Ukrainian search.
All six runs passed `--enforce-gates`. The first attempt failed because the
minimal venv lacked NumPy; the dependency was then installed in both venvs.

### 3. Python CLI process startup

Command: isolated `power --help`, stdout discarded, successful exit required.
After two discarded warmups per version, 20 new processes were timed per
version, with paired order shuffled using seed `20261209`. This measures
process startup **plus help rendering**, not an MCP request. Filesystem caches
were warm; p95 is nearest rank and is unstable with only 20 samples.

| Metric | 3.7.17 | 3.8.2 |
| --- | --- | --- |
| Median / p95, ms | 283.169 / 289.352 | 281.906 / 286.751 |
| Minimum / maximum, ms | 281.298 / 289.699 | 280.351 / 289.254 |

### 4. Native Rust 3.8.2 daemon status, standalone

The release archive's `powerd` was started with a **temporary** socket, ledger
and workspace, without a knowledge sidecar. After two discarded warmups,
20 separate `power --socket "$SOCKET" --json status` processes returned `status=ok`
and `version=3.8.2`: median 0.576 ms, nearest-rank p95 0.627 ms, range
0.539–0.662 ms. The sidecar was unavailable by design. This checks only the
isolated control-plane status path; it does not measure search, MCP, sidecar,
production behavior, or an equivalent 3.7.17 operation.

## Reproduction

Use separate trusted release archives and virtual environments for each tag.
Verify artifact hashes and make sure no environment variable points at a real
vault or index. Run the following in each extracted tag, setting `PYTHON` to
that tag's isolated venv interpreter and `OUT` to a fresh external directory:

```bash
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
export POWER_EMBED_NUM_THREADS=2 POWER_MODEL_OFFLINE=1 POWER_EGRESS_POLICY=deny
export HOME="$OUT/home" XDG_CACHE_HOME="$OUT/cache" TMPDIR="$OUT/tmp"
mkdir -p "$HOME" "$XDG_CACHE_HOME" "$TMPDIR"
"$PYTHON" benchmarks/power31/scripts/evaluation/run_m2_auto.py --output "$OUT/m2.json"
"$PYTHON" scripts/run_living_benchmark.py \
  --embedder hermetic --enforce-gates --output "$OUT/living.json"
```

Repeat the runs, record failures as well as successes, retain raw samples
privately, and report Python/dependency versions and actual artifact hashes.
The benchmark itself creates temporary data. Neither synthetic result proves
real-model quality, production-vault correctness, throughput under concurrent
load, or end-to-end MCP performance.
