# Contributing

See the full repository guide in [`CONTRIBUTING.md`](https://github.com/weby-homelab/power-framework/blob/main/CONTRIBUTING.md).

## Setup

```bash
git clone https://github.com/weby-homelab/power-framework.git
cd power-framework
python3 -m venv .venv && source .venv/bin/activate
python -m pip install uv==0.11.33
uv sync --locked --group dev
```

## Running tests

```bash
cargo test --workspace
pytest tests/ -v --tb=short
```

Coverage threshold: **70%**.

## Linting

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
ruff check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
ruff format --check src/ tests/ scripts/ benchmarks/power35/ python/power-knowledge/ plugins/power-plugin-mcpfs/ web/
mypy src/power_framework/
tach check --exact
python scripts/check_doc_drift.py
```

## Pre-commit

Install hooks:

```bash
pre-commit install
```

## Making changes

1. Create an issue describing the change
2. Create a branch (`feature/*` or `fix/*`)
3. Make changes with tests
4. GPG-sign your commits
5. Open a pull request

## License

GPLv3 — Built in Ukraine ⚡
