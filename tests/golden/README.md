# POWER Cross-Language Golden Vectors

These immutable fixtures define the byte-exact parity contract between the
Python Phase-2/3/4 reference implementation and the Rust `power-ledger` crate.

## Canonical Serialization Rules (`POWER Canonical JSON v1`)
- UTF-8 without BOM
- Lexicographically sorted dictionary keys (`sort_keys=True`)
- Compact separators `(",", ":")` with no extra whitespace
- `ensure_ascii=False` (raw UTF-8 characters preserved, never `\uXXXX` escaped)
- Explicit `null` fields preserved in `ProjectEvent` (`session_id`, `correlation_id`,
  `causation_id`, `idempotency_key` MUST NOT be skipped with `skip_serializing_if`)
- Non-finite floats (`NaN`, `+Infinity`, `-Infinity`) rejected fail-closed

## Regeneration
Run from repository root:
```bash
.venv/bin/python scripts/generate_golden_vectors.py
```
