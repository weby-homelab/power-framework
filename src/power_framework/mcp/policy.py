"""Shared fail-closed authorization and scope policy boundary for POWER MCP surfaces."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import unquote, urlparse

from power_framework.core import PARA_FOLDERS, validate_vault_path

from .redaction import redact_secrets, sanitize_mapping

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

CapabilityProfile = Literal["disabled", "readonly", "operator"]

VALID_PROFILES: frozenset[str] = frozenset({"disabled", "readonly", "operator"})
SCOPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,47}$")
TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
DEFAULT_MAX_ARG_BYTES = 256 * 1024

# Explicit capability allowlists. Never rely on MCP annotations (readOnlyHint).
READONLY_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "get_server_info",
        "lint_vault",
        "read_sub_index",
        "get_memory_context",
        "validate_memory_state",
        "read_memory_history",
        "search_vault_tool",
        "suggest_related_tool",
        "check_markdown_tool",
        "rot_audit",
    }
)

OPERATOR_ADDITIONAL_TOOLS: frozenset[str] = frozenset(
    {
        "generate_index",
        "sync_vault",
        "ensure_sub_index",
        "propose_memory_change",
        "handoff_work",
        "ingest_note",
        "synthesize_session",
    }
)

# Destructive or approval-gated mutations stay blocked across all MCPFS profiles.
FORBIDDEN_TOOLS: frozenset[str] = frozenset(
    {
        "apply_memory_change",
        "archive_notes",
        "heal_frontmatter_tool",
    }
)

# Tools strictly safe under project-scoped mounts (never leak sibling projects
# via whole-vault lint/catalog/relations scans or match-count oracles).
PROJECT_SCOPED_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "get_server_info",
        "get_memory_context",
        "validate_memory_state",
        "search_vault_tool",
        "propose_memory_change",
    }
)

ALLOWED_SKILLS: frozenset[str] = frozenset({"power", "power-mcpfs"})
SECRET_PATH_BASENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "id_rsa",
        "id_ed25519",
    }
)
SECRET_PATH_SUFFIXES: tuple[str, ...] = (
    ".env",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".asc",
    ".gpg",
    ".kdbx",
)


class PolicyError(PermissionError):
    """Raised when an operation violates POWER MCP/MCPFS security policy."""


def validate_scope_name(scope: str) -> str:
    """Validate an isolated mount scope identifier."""
    if not isinstance(scope, str) or not SCOPE_PATTERN.fullmatch(scope):
        raise ValueError("Invalid MCPFS scope name; expected lowercase [a-z0-9._-], 1-48 chars")
    if scope in {".", ".."} or ".." in scope:
        raise ValueError("Invalid MCPFS scope name")
    return scope


def validate_profile_name(profile: str) -> CapabilityProfile:
    """Validate and narrow a capability profile name."""
    if profile not in VALID_PROFILES:
        raise ValueError(f"Unsupported MCPFS profile: {profile!r}")
    if profile == "disabled":
        return "disabled"
    if profile == "operator":
        return "operator"
    return "readonly"


def _normalize_relative_subpath(raw_path: str) -> str:
    """Validate a safe relative POSIX path without traversal or backslashes."""
    decoded = unquote(raw_path)
    if not raw_path or not decoded:
        raise PolicyError("Empty path is not allowed")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in decoded):
        raise PolicyError("Control characters in path are not allowed")
    if "\\" in decoded or decoded.startswith("/") or (len(decoded) >= 2 and decoded[1] == ":"):
        raise PolicyError("Absolute paths and backslashes are not allowed")
    parts = [part for part in decoded.split("/") if part != ""]
    if not parts or any(part in {".", ".."} for part in parts):
        raise PolicyError("Path traversal is not allowed")
    return "/".join(parts)


def is_secret_rel_path(rel_path: str) -> bool:
    """Return True if a vault-relative path targets credentials or internal secrets."""
    lower = rel_path.lower()
    parts = [part for part in lower.split("/") if part]
    if not parts:
        return True
    if ".git" in parts or ".ssh" in parts or ".gnupg" in parts:
        return True
    if len(parts) >= 2 and parts[0] == ".power" and parts[1] in {"secrets", "keys", "tokens"}:
        return True
    basename = parts[-1]
    if basename in SECRET_PATH_BASENAMES or basename.startswith(".env."):
        return True
    return basename.endswith(SECRET_PATH_SUFFIXES)


def _contains_null_byte(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_contains_null_byte(k) or _contains_null_byte(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_null_byte(item) for item in value)
    return False


def _is_strict_false(value: Any) -> bool:
    return type(value) is bool and value is False


def _is_strict_true(value: Any) -> bool:
    return type(value) is bool and value is True


def sanitize_doctor_report_for_policy(
    report: dict[str, Any],
    *,
    project_scope: str | None,
) -> dict[str, Any]:
    """Redact host paths and cross-project metadata from a doctor report."""
    sanitized = sanitize_mapping(report)
    vault_info = sanitized.get("vault")
    if isinstance(vault_info, dict):
        vault_info["path"] = "<configured-vault>"
        if vault_info.get("database_path"):
            vault_info["database_path"] = "<redacted-db>"
        if project_scope is not None:
            excluded = vault_info.get("excluded_notes")
            if isinstance(excluded, list):
                scoped_excluded = [
                    item
                    for item in excluded
                    if isinstance(item, dict)
                    and isinstance(item.get("path"), str)
                    and (
                        item["path"] == project_scope
                        or item["path"].startswith(f"{project_scope}/")
                    )
                ]
                vault_info["excluded_notes"] = scoped_excluded
                vault_info["excluded_outside_scope_count"] = len(excluded) - len(scoped_excluded)

    runtime_info = sanitized.get("runtime")
    if isinstance(runtime_info, dict) and runtime_info.get("executable"):
        runtime_info["executable"] = Path(str(runtime_info["executable"])).name

    capabilities = sanitized.get("capabilities")
    if isinstance(capabilities, dict):
        storage = capabilities.get("storage")
        if isinstance(storage, dict):
            for key in ("cache_root", "database_path_template"):
                if key in storage:
                    storage[key] = "<cache-root>"

    bootstrap = sanitized.get("bootstrap")
    if isinstance(bootstrap, dict) and project_scope is not None:
        # Active work packets span the whole vault; withhold them in project-scoped mounts.
        bootstrap["active_work"] = []
    return sanitized


@dataclass(frozen=True)
class MCPFSPolicyContext:
    """Immutable security boundary bound to one verified execution context."""

    vault_root: Path
    profile: CapabilityProfile = "readonly"
    scope: str = "default"
    enabled: bool = False
    project_scope: str | None = None
    revocation_file: Path | None = None
    state_file: Path | None = None
    max_arg_bytes: int = DEFAULT_MAX_ARG_BYTES

    def __post_init__(self) -> None:
        resolved_vault = validate_vault_path(str(self.vault_root))
        object.__setattr__(self, "vault_root", resolved_vault)
        object.__setattr__(self, "profile", validate_profile_name(self.profile))
        object.__setattr__(self, "scope", validate_scope_name(self.scope))
        if self.max_arg_bytes <= 0:
            raise ValueError("max_arg_bytes must be positive")
        if self.project_scope is not None:
            normalized = _normalize_relative_subpath(self.project_scope)
            project_dir = (resolved_vault / normalized).resolve()
            try:
                project_dir.relative_to(resolved_vault)
            except ValueError as exc:
                raise PolicyError("Project scope escapes vault root") from exc
            if (resolved_vault / normalized).is_symlink() or not project_dir.is_dir():
                raise PolicyError("Project scope must reference an existing regular directory")
            object.__setattr__(self, "project_scope", normalized)

    def allowed_tools(self) -> frozenset[str]:
        """Return the exact set of tools permitted by the active policy."""
        if not self.enabled or self.profile == "disabled":
            return frozenset()
        if self.profile == "readonly":
            tools = READONLY_ALLOWED_TOOLS
        else:
            tools = READONLY_ALLOWED_TOOLS | OPERATOR_ADDITIONAL_TOOLS
        if self.project_scope is not None:
            tools = tools & PROJECT_SCOPED_ALLOWED_TOOLS
        return tools - FORBIDDEN_TOOLS

    def check_active(self) -> None:
        """Fail closed if disabled, running as root, revoked, or scope-drifted."""
        if os.geteuid() == 0:
            raise PolicyError("POWER MCPFS refuses to run as root (UID 0)")
        if not self.enabled or self.profile == "disabled":
            raise PolicyError("POWER MCPFS bridge is disabled by policy")
        if self.revocation_file is not None and self.revocation_file.exists():
            raise PolicyError("POWER MCPFS session has been revoked; remount required")
        if self.state_file is not None and self.state_file.exists():
            try:
                payload = json.loads(self.state_file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise PolicyError("POWER MCPFS state metadata is unreadable") from exc
            if payload.get("revoked") is True:
                raise PolicyError("POWER MCPFS session has been revoked")
            if (
                payload.get("scope") != self.scope
                or payload.get("profile") != self.profile
                or payload.get("vault_root") != str(self.vault_root)
                or payload.get("project_scope") != self.project_scope
            ):
                raise PolicyError("POWER MCPFS bound scope/profile mismatch detected")

    def authorize_tool_list(self, tools: Iterable[Any]) -> list[Any]:
        """Filter an MCP tool catalog to authorized entries only."""
        self.check_active()
        allowed = self.allowed_tools()
        return [tool for tool in tools if getattr(tool, "name", None) in allowed]

    def authorize_tool_call(self, name: str, arguments: Mapping[str, Any] | None) -> dict[str, Any]:
        """Validate execution context, tool allowlist, and arguments before dispatch."""
        self.check_active()
        args = dict(arguments or {})
        if not isinstance(name, str) or name in FORBIDDEN_TOOLS or name not in self.allowed_tools():
            raise PolicyError(f"Tool '{name}' is not permitted under profile '{self.profile}'")

        try:
            encoded = json.dumps(args, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise PolicyError("Tool arguments must be JSON serializable") from exc
        if len(encoded) > self.max_arg_bytes:
            raise PolicyError(
                f"Tool arguments exceed policy limit ({len(encoded)} > {self.max_arg_bytes} bytes)"
            )
        if _contains_null_byte(args):
            raise PolicyError("Tool arguments must not contain NUL bytes")

        vault_arg = args.get("vault_path")
        if vault_arg is not None:
            if not isinstance(vault_arg, str):
                raise PolicyError("vault_path must be a string")
            try:
                requested = validate_vault_path(vault_arg, allowed_root=str(self.vault_root))
            except (FileNotFoundError, NotADirectoryError, ValueError) as exc:
                raise PolicyError("vault_path must match the configured vault root") from exc
            if requested != self.vault_root:
                raise PolicyError("vault_path substitution is denied")

        self._validate_tool_specific_args(name, args)
        return args

    def _validate_tool_specific_args(self, name: str, args: dict[str, Any]) -> None:
        # Never trust readOnlyHint or Pydantic bool coercion: enforce strict bools.
        if name == "rot_audit":
            for flag in ("allow_link_rot", "allow_remote_llm"):
                if flag in args and args[flag] is not None and not _is_strict_false(args[flag]):
                    raise PolicyError("Remote ROT options are denied in MCPFS policy")
        elif name == "sync_vault":
            if "fts_only" in args and not _is_strict_true(args["fts_only"]):
                raise PolicyError("sync_vault with fts_only=False is denied in MCPFS policy")
        elif name in {"read_sub_index", "ensure_sub_index"}:
            category = args.get("category")
            if not isinstance(category, str) or category not in PARA_FOLDERS:
                raise PolicyError("Invalid PARA category")
        elif name == "suggest_related_tool":
            target_path = args.get("target_path")
            if target_path is not None:
                if not isinstance(target_path, str):
                    raise PolicyError("target_path must be a string")
                self.validate_vault_relative_target(target_path)
            elif self.project_scope is not None:
                raise PolicyError("target_path inside project scope is required")
        elif name == "propose_memory_change":
            rel_path = args.get("path")
            if not isinstance(rel_path, str):
                raise PolicyError("path must be a string")
            self.validate_vault_relative_target(rel_path, require_file_inside_project=True)
        elif name in {"ingest_note", "synthesize_session"}:
            note_name = args.get("name")
            if not isinstance(note_name, str):
                raise PolicyError("name must be a string")
            rel = _normalize_relative_subpath(note_name)
            if is_secret_rel_path(rel):
                raise PolicyError("Target path is forbidden by secret protection policy")
            if self.project_scope is not None and not rel.startswith(f"{self.project_scope}/"):
                # Strict prefix with trailing slash prevents writing <project_scope>.md in parent!
                raise PolicyError("Target note escapes active project scope")

    def validate_vault_relative_target(
        self,
        rel_path: str,
        *,
        require_file_inside_project: bool = False,
    ) -> Path:
        """Resolve and validate a vault-relative file path against scope and secret rules."""
        self.check_active()
        normalized = _normalize_relative_subpath(rel_path)
        if is_secret_rel_path(normalized):
            raise PolicyError("Access to secret-like paths is denied")
        if self.project_scope is not None:
            in_project = (
                normalized.startswith(f"{self.project_scope}/")
                if require_file_inside_project
                else (
                    normalized == self.project_scope
                    or normalized.startswith(f"{self.project_scope}/")
                )
            )
            if not in_project:
                raise PolicyError("Access outside active project scope is denied")

        candidate = self.vault_root / normalized
        if candidate.is_symlink():
            raise PolicyError("Symlink targets are denied")
        try:
            resolved = candidate.resolve(strict=False)
            resolved.relative_to(self.vault_root)
        except ValueError as exc:
            raise PolicyError("Path resolves outside vault root") from exc

        for parent in [candidate, *candidate.parents]:
            if parent == self.vault_root:
                break
            if parent.is_symlink():
                raise PolicyError("Symlinked ancestor directories are denied")
        return resolved

    def is_rel_path_in_scope(self, rel_path: str) -> bool:
        """Return True if a vault-relative path belongs to the active scope and is non-secret."""
        try:
            normalized = _normalize_relative_subpath(rel_path)
        except PolicyError:
            return False
        if is_secret_rel_path(normalized):
            return False
        if self.project_scope is None:
            return True
        return normalized.startswith(f"{self.project_scope}/")

    def authorize_resource_uri(self, uri: str) -> tuple[str, str]:
        """Authorize a ``power://`` or ``skill://`` resource URI prior to disk access."""
        self.check_active()
        if not isinstance(uri, str) or "\x00" in uri or "\\" in uri:
            raise PolicyError("Malformed resource URI")
        parsed = urlparse(uri)
        if parsed.query or parsed.fragment:
            raise PolicyError("Query and fragment components are not allowed in resource URIs")

        if parsed.scheme == "skill":
            skill_name = parsed.netloc
            if skill_name not in ALLOWED_SKILLS:
                raise PolicyError(f"Unauthorized skill namespace: {skill_name!r}")
            rel = _normalize_relative_subpath(parsed.path.lstrip("/"))
            return "skill", f"{skill_name}/{rel}"

        if parsed.scheme != "power":
            raise PolicyError(f"Unsupported resource scheme: {parsed.scheme!r}")

        category = parsed.netloc
        subpath = parsed.path.lstrip("/")
        if category == "system" and subpath == "info.json":
            return "system", "info.json"
        if self.project_scope is not None and category != "notes":
            # In project-scoped mounts, only scoped notes and system info are exposed.
            raise PolicyError(f"Resource category '{category}' is denied in project scope")
        if category == "control" and subpath == "status.md":
            return "control", "status.md"
        if category == "tasks":
            norm = _normalize_relative_subpath(subpath)
            if norm == "index.json":
                return "tasks", "index.json"
            if norm.endswith(".json") and "/" not in norm:
                task_id = norm[:-5]
                if TASK_ID_PATTERN.fullmatch(task_id):
                    return "tasks", norm
            raise PolicyError("Invalid task resource path")
        if category == "catalog":
            norm = _normalize_relative_subpath(subpath)
            if norm == "index.md":
                return "catalog", "index.md"
            parts = norm.split("/")
            if len(parts) == 2 and parts[0] in PARA_FOLDERS and parts[1] == "_index.md":
                return "catalog", norm
            raise PolicyError("Invalid catalog resource path")
        if category == "notes":
            norm = _normalize_relative_subpath(subpath)
            if not norm.endswith(".md"):
                raise PolicyError("Only Markdown notes are exposed under power://notes/")
            self.validate_vault_relative_target(norm, require_file_inside_project=True)
            return "notes", norm
        raise PolicyError(f"Unauthorized resource URI: {redact_secrets(uri)}")

    def filter_tool_result(self, tool_name: str, result_text: str) -> str:
        """Enforce post-execution project isolation on multi-note query outputs."""
        if self.project_scope is None:
            return result_text
        if tool_name == "get_server_info":
            try:
                report = json.loads(result_text)
            except ValueError:
                return result_text
            if isinstance(report, dict):
                return json.dumps(
                    sanitize_doctor_report_for_policy(report, project_scope=self.project_scope),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
        elif tool_name == "search_vault_tool":
            try:
                payload = json.loads(result_text)
            except ValueError:
                return result_text
            if isinstance(payload, dict) and isinstance(payload.get("results"), list):
                filtered = [
                    item
                    for item in payload["results"]
                    if isinstance(item, dict)
                    and isinstance(item.get("source"), dict)
                    and isinstance(item["source"].get("path"), str)
                    and self.is_rel_path_in_scope(item["source"]["path"])
                ]
                payload["results"] = filtered
                payload["result_count"] = len(filtered)
                return json.dumps(payload, ensure_ascii=False, sort_keys=True)
        elif tool_name == "get_memory_context":
            try:
                paths = json.loads(result_text)
            except ValueError:
                return result_text
            if isinstance(paths, list):
                filtered_paths = [
                    item
                    for item in paths
                    if isinstance(item, str) and self.is_rel_path_in_scope(item)
                ]
                return json.dumps(filtered_paths, ensure_ascii=False)
        return result_text


def apply_policy_result_filter(
    policy: MCPFSPolicyContext,
    tool_name: str,
    result: Any,
    text_content_cls: type[Any],
    result_cls: type[Any],
) -> Any:
    """Filter both ``content`` and ``structured_content`` of an MCP tool result."""
    if not isinstance(result, result_cls) or getattr(result, "is_error", False):
        return result
    filtered_blocks: list[Any] = []
    for block in result.content:
        if isinstance(block, text_content_cls):
            filtered_blocks.append(
                text_content_cls(
                    type="text",
                    text=policy.filter_tool_result(tool_name, block.text),
                )
            )
        else:
            filtered_blocks.append(block)
    structured = result.structured_content
    if (
        isinstance(structured, dict)
        and "result" in structured
        and isinstance(structured["result"], str)
    ):
        structured = {
            **structured,
            "result": policy.filter_tool_result(tool_name, structured["result"]),
        }
    return result_cls(
        content=filtered_blocks,
        structured_content=structured,
        is_error=result.is_error,
        meta=result.meta,
    )


def policy_from_env(
    environ: Mapping[str, str] | None = None,
    *,
    require_explicit_enable: bool = True,
) -> MCPFSPolicyContext | None:
    """Build an ``MCPFSPolicyContext`` from process environment, if configured."""
    env = os.environ if environ is None else environ
    profile_raw = env.get("POWER_MCP_POLICY_PROFILE") or env.get("POWER_MCPFS_PROFILE")
    enabled_raw = env.get("POWER_MCPFS_ENABLED")

    if require_explicit_enable:
        if not profile_raw and enabled_raw is None:
            return None
        enabled = enabled_raw == "1"
    else:
        # In native power-mcp mode, POWER_MCPFS_ENABLED=0 without a policy profile
        # means "MCPFS is disabled", NOT "lock down native power-mcp".
        if not profile_raw and enabled_raw != "1":
            return None
        enabled = enabled_raw != "0"

    vault_raw = env.get("POWER_VAULT_DIR")
    if not vault_raw:
        raise PolicyError("POWER_VAULT_DIR must be set when MCPFS policy is active")

    profile = validate_profile_name(profile_raw or "readonly")
    scope = validate_scope_name(env.get("POWER_MCPFS_SCOPE") or "default")
    project_scope = env.get("POWER_MCPFS_PROJECT") or None
    rev_raw = env.get("POWER_MCPFS_REVOCATION_FILE") or None
    state_raw = env.get("POWER_MCPFS_STATE_FILE") or None
    return MCPFSPolicyContext(
        vault_root=Path(vault_raw),
        profile=profile,
        scope=scope,
        enabled=enabled,
        project_scope=project_scope,
        revocation_file=Path(rev_raw) if rev_raw else None,
        state_file=Path(state_raw) if state_raw else None,
    )
