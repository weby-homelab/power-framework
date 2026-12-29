# Contributing to P.O.W.E.R.

Thank you for your interest in contributing to the P.O.W.E.R. Framework!

## Development Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/weby-homelab/power-framework.git
   cd power-framework
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   python -m pip install uv==0.11.33
   uv sync --locked --group dev
   ```

3. Run tests to verify setup:
   ```bash
   pytest tests/ -v
   ```

## Architectural Context & North-Star

P.O.W.E.R. is an authoritative local-first control plane for verifiable AI-assisted software
engineering and Linux infrastructure operations. All design decisions and PRs must align with
[ADR-0007: North-Star Control Plane Architecture](docs/adr/0007-power-3.8-north-star-control-plane-architecture.md)
and [ADR-0009: Hybrid Rust `powerd` Control Plane](docs/adr/0009-hybrid-rust-powerd-control-plane.md)
and preserve the two core invariants:
1. `LLM OUTPUT NEVER GRANTS AUTHORITY`
2. `DERIVED STATE MUST NEVER SILENTLY BECOME CANONICAL AUTHORITY`

## Code Standards

- **Python**: 3.13 or 3.14 with explicit type hints
- **Rust**: 1.90+ workspace (`crates/powerd`, `power-ledger`, `power-broker`, `power-mcp`, `power-cli`; `#![forbid(unsafe_code)]`)
- **Formatting**: Ruff (line-length 100) and `cargo fmt`
- **Types**: MyPy strict mode and `cargo clippy --workspace --all-targets -- -D warnings`
- **Style**: Follow PEP 8, preserve contracts, avoid symptom masking
- **Concurrency**: Hard 50% CPU throttling (`os.cpu_count() // 2`) on all indexing/retrieval paths

## Workflow & Gate Discipline

1. Create a focused branch from `main`: `git checkout -b feature/your-feature` (or `docs/*`, `fix/*`).
2. Implement one bounded concern per PR. Never mix architectural gates or refactoring with feature code.
3. Run quality checks locally:
   ```bash
   cargo fmt --all -- --check
   cargo clippy --workspace --all-targets -- -D warnings
   cargo test --workspace
   ruff check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
   ruff format --check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
   mypy src/power_framework/
   tach check --exact
   python scripts/check_doc_drift.py
   pytest tests/ -v
   ```
4. Commit with descriptive messages and mandatory GPG signing (`git commit -S`).
5. Open a Pull Request against `main`.

## Pull Request Process

- All changes land through PRs (no direct pushes to `main`).
- All CI checks must pass (tests, lint, types, doc-drift, packaging, strict docs build).
- Review policy is mode-aware: technical gates run in
  [`.github/workflows/ci.yml`](.github/workflows/ci.yml), current status is
  tracked in [`docs/plans/STATUS.md`](docs/plans/STATUS.md), and review-mode /
  approval requirements are enforced by branch protection and manual maintainer
  process (not by CI).
  In `SOLO_MAINTAINER` mode, a maintainer-authored PR does not require a human GitHub
  `APPROVED` review and must never self-approve; it must pass the solo-maintainer technical
  gates, record the maintainer attestation, use an exact-head merge, and pass post-merge
  verification. External-contributor PRs require human maintainer review. In
  `MULTI_MAINTAINER` mode, maintainer-authored gates require at least one non-author maintainer
  GitHub `APPROVED` review, subject to any stronger live GitHub policy.
- This policy becomes canonical only after PR #475's protected normal merge and applies
  prospectively. The one-time bootstrap must not claim the legacy approval rule was satisfied.
- Governance, dependency, architecture, and release gates use a protected normal merge commit;
  squash merge is reserved for atomic single-commit feature branches.

## Maintenance and Backport Policy

- **Main-First Development**: Active development, releases, and architectural gates land sequentially on `main` through standard PR and CI validation.
- **Retired Maintenance Lines**: Historical `release/*` maintenance lines are closed after unification into `main`.
- **Architectural Gate Policy**: Executable gate contracts and status reside in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and [`docs/plans/STATUS.md`](docs/plans/STATUS.md).


## Reporting Issues

- Use GitHub Issues for bugs and feature requests
- Include reproduction steps for bugs
- Specify Python version and OS

## License

By contributing, you agree that your contributions will be licensed under the
GNU General Public License v3.0 (GPLv3), matching `pyproject.toml` and `LICENSE`.
