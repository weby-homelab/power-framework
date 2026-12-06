"""Secret redaction and subprocess environment scrubbing for POWER MCP/MCPFS."""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_REDACTED = "[REDACTED]"

_SECRET_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(authorization\s*:\s*bearer\s+)(?:\"[^\"]+\"|'[^']+'|[^\s\"']+)"),
    re.compile(
        r"(?i)\b(bearer\s+)(?:\"[A-Za-z0-9._~+/=-]{8,}\"|'[A-Za-z0-9._~+/=-]{8,}'|[A-Za-z0-9._~+/=-]{8,})"
    ),
    re.compile(r"\b(?:(?:sk|xox[baprs])-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{16,})\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"),
    re.compile(
        r"(?i)\b([A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*)(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)"
    ),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
)

_SENSITIVE_KEY_MARKERS: tuple[str, ...] = (
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "PRIVATE_KEY",
    "AUTHORIZATION",
    "CREDENTIAL",
    "COOKIE",
    "SESSION_KEY",
)

_SENSITIVE_ENV_PREFIXES: tuple[str, ...] = (
    "MCPFS_BEARER_TOKEN",
    "AWS_",
    "OPENAI_",
    "ANTHROPIC_",
    "GEMINI_",
    "GOOGLE_API_",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "HF_TOKEN",
    "HUGGING_FACE_HUB_TOKEN",
)

_DANGEROUS_PROCESS_ENV_KEYS: frozenset[str] = frozenset(
    {
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "LD_AUDIT",
        "PYTHONPATH",
        "PYTHONINSPECT",
        "PYTHONSTARTUP",
        "PYTHONHOME",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "GIT_ASKPASS",
        "SSH_ASKPASS",
    }
)


def is_sensitive_name(name: str) -> bool:
    """Return True when a field or environment variable name looks secret-bearing."""
    upper = name.upper()
    if upper.startswith(_SENSITIVE_ENV_PREFIXES):
        return True
    return any(marker in upper for marker in _SENSITIVE_KEY_MARKERS)


def redact_secrets(text: str, *, extra_secrets: Sequence[str] = ()) -> str:
    """Redact credentials, bearer tokens, private keys, and known secret literals."""
    redacted = text
    for literal in extra_secrets:
        if literal and len(literal) >= 4:
            redacted = redacted.replace(literal, _REDACTED)
    for pattern in _SECRET_TEXT_PATTERNS:
        if pattern.groups >= 1:
            redacted = pattern.sub(rf"\1{_REDACTED}", redacted)
        else:
            redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def sanitize_value(value: Any, *, extra_secrets: Sequence[str] = ()) -> Any:
    """Recursively sanitize dicts, lists, and strings without leaking secrets."""
    if isinstance(value, str):
        return redact_secrets(value, extra_secrets=extra_secrets)
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if is_sensitive_name(key_str) and not key_str.endswith("_sha256"):
                sanitized[key_str] = _REDACTED
            else:
                sanitized[key_str] = sanitize_value(item, extra_secrets=extra_secrets)
        return sanitized
    if isinstance(value, list):
        return [sanitize_value(item, extra_secrets=extra_secrets) for item in value]
    if isinstance(value, tuple):
        return [sanitize_value(item, extra_secrets=extra_secrets) for item in value]
    return value


def sanitize_mapping(
    data: Mapping[str, Any], *, extra_secrets: Sequence[str] = ()
) -> dict[str, Any]:
    """Return a JSON-safe copy of ``data`` with secret values redacted."""
    return dict(sanitize_value(dict(data), extra_secrets=extra_secrets))


def scrubbed_subprocess_env(
    base_env: Mapping[str, str] | None = None,
    *,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build a subprocess environment with sensitive credentials and loader hooks stripped."""
    source = os.environ if base_env is None else base_env
    cleaned: dict[str, str] = {}
    for key, value in source.items():
        if is_sensitive_name(key) or key.upper() in _DANGEROUS_PROCESS_ENV_KEYS:
            continue
        cleaned[key] = value
    if extra:
        cleaned.update(extra)
    return cleaned
