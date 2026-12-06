"""Scoped read-only MCP resources and MCP Skills Extension provider."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from power_framework.core import (
    PARA_FOLDERS,
    ApplicationService,
    __version__,
)
from power_framework.core.control_plane import build_control_plane
from power_framework.core.doctor import report_as_json, run_doctor
from power_framework.core.ignore import should_skip
from power_framework.core.integrations import packaged_skill_tree
from power_framework.core.utils import is_regular_vault_file, iter_vault_markdown_files

from . import MCPFS_SCHEMA_VERSION, UPSTREAM_MCPFS_COMMIT
from .policy import (
    MCPFSPolicyContext,
    PolicyError,
    is_secret_rel_path,
    sanitize_doctor_report_for_policy,
)
from .redaction import redact_secrets, sanitize_mapping

MAX_RESOURCE_BYTES = 1024 * 1024
MAX_LISTED_NOTES = 500
SKILLS_EXTENSION_ID = "io.modelcontextprotocol/skills"


@dataclass(frozen=True)
class ResourceDescriptor:
    """Metadata for an advertised MCP resource."""

    uri: str
    name: str
    description: str
    mime_type: str
    size: int | None = None


@dataclass(frozen=True)
class ResourcePayload:
    """Bounded read-only resource payload."""

    uri: str
    content: str | bytes
    mime_type: str
    sha256: str


@dataclass(frozen=True)
class SkillPackage:
    """Content-addressed skill package exposed through the MCP Skills Extension."""

    name: str
    entry_uri: str
    frontmatter: dict[str, Any]
    files: dict[str, bytes]
    hashes: dict[str, str]


def _extract_frontmatter(raw: bytes, fallback_name: str) -> dict[str, Any]:
    """Parse YAML frontmatter safely as untrusted data without executing tags."""
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for idx, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                try:
                    loaded = yaml.safe_load("\n".join(lines[1:idx]))
                except yaml.YAMLError:
                    loaded = None
                if isinstance(loaded, dict):
                    name = str(loaded.get("name") or fallback_name)
                    desc = str(loaded.get("description") or f"POWER skill: {name}")
                    return {"name": name, "description": desc}
                break
    return {"name": fallback_name, "description": f"POWER skill: {fallback_name}"}


def _load_local_skill_files(skill_name: str) -> dict[str, bytes] | None:
    """Load an additional packaged skill directory from repo checkout if present."""
    repo_root = Path(__file__).resolve().parents[3]
    for base in (repo_root / "skills" / skill_name, repo_root / ".agents" / "skills" / skill_name):
        if base.is_dir() and (base / "SKILL.md").is_file():
            files: dict[str, bytes] = {}
            for path in sorted(base.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                    if path.is_symlink():
                        continue
                    files[path.relative_to(base).as_posix()] = path.read_bytes()
            if "SKILL.md" in files:
                return files
    return None


def load_skill_packages() -> dict[str, SkillPackage]:
    """Load content-addressed skill packages permitted by POWER MCPFS."""
    packages: dict[str, SkillPackage] = {}

    power_tree = packaged_skill_tree()
    power_files = dict(power_tree.files)
    if "SKILL.md" in power_files:
        packages["power"] = SkillPackage(
            name="power",
            entry_uri="skill://power/SKILL.md",
            frontmatter=_extract_frontmatter(power_files["SKILL.md"], "power"),
            files=power_files,
            hashes={
                rel: f"sha256:{hashlib.sha256(data).hexdigest()}"
                for rel, data in sorted(power_files.items())
            },
        )

    mcpfs_files = _load_local_skill_files("power-mcpfs")
    if mcpfs_files is not None and "SKILL.md" in mcpfs_files:
        packages["power-mcpfs"] = SkillPackage(
            name="power-mcpfs",
            entry_uri="skill://power-mcpfs/SKILL.md",
            frontmatter=_extract_frontmatter(mcpfs_files["SKILL.md"], "power-mcpfs"),
            files=mcpfs_files,
            hashes={
                rel: f"sha256:{hashlib.sha256(data).hexdigest()}"
                for rel, data in sorted(mcpfs_files.items())
            },
        )
    return packages


def list_skills_payload(policy: MCPFSPolicyContext) -> dict[str, Any]:
    """Build the ``skills/list`` JSON-RPC response for authorized clients."""
    policy.check_active()
    packages = load_skill_packages()
    skills: list[dict[str, Any]] = []
    for name in sorted(packages):
        pkg = packages[name]
        manifest = [
            {
                "uri": f"skill://{pkg.name}/{rel}",
                "size": len(pkg.files[rel]),
                "digest": pkg.hashes[rel],
            }
            for rel in sorted(pkg.files)
        ]
        skills.append(
            {
                "uri": pkg.entry_uri,
                "frontmatter": pkg.frontmatter,
                "resources": manifest,
            }
        )
    return {
        "resultType": "complete",
        "ttlMs": 0,
        "cacheScope": "private",
        "skills": skills,
    }


def _bounded_read_text(vault_root: Path, path: Path) -> str:
    """Read a regular UTF-8 file safely with ``O_NOFOLLOW`` and size cap."""
    rel_parts = path.relative_to(vault_root).parts
    if not rel_parts:
        raise PolicyError("Empty relative resource path")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW
    current_fd = os.open(vault_root, dir_flags)
    try:
        for segment in rel_parts[:-1]:
            next_fd = os.open(segment, dir_flags, dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
        file_fd = os.open(rel_parts[-1], file_flags, dir_fd=current_fd)
    except OSError as exc:
        raise PolicyError(
            "Unable to safely open regular resource without following symlinks"
        ) from exc
    finally:
        os.close(current_fd)

    try:
        st = os.fstat(file_fd)
        if not stat.S_ISREG(st.st_mode):
            raise PolicyError("Resource target must be a regular file")
        if st.st_size > MAX_RESOURCE_BYTES:
            raise PolicyError(f"Resource exceeds {MAX_RESOURCE_BYTES} byte limit")
        chunks: list[bytes] = []
        total = 0
        while total <= MAX_RESOURCE_BYTES:
            chunk = os.read(file_fd, min(65536, MAX_RESOURCE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        if total > MAX_RESOURCE_BYTES:
            raise PolicyError(f"Resource exceeds {MAX_RESOURCE_BYTES} byte limit")
        return b"".join(chunks).decode("utf-8")
    finally:
        os.close(file_fd)


def list_scoped_resources(policy: MCPFSPolicyContext) -> list[ResourceDescriptor]:
    """List authorized ``power://`` resources within the active scope."""
    policy.check_active()
    vault = policy.vault_root
    info_payload = read_scoped_resource(policy, "power://system/info.json").content
    info_bytes = len(
        info_payload.encode("utf-8") if isinstance(info_payload, str) else info_payload
    )
    descriptors: list[ResourceDescriptor] = [
        ResourceDescriptor(
            uri="power://system/info.json",
            name="POWER System Info",
            description="Read-only redacted runtime, doctor, and MCPFS policy status",
            mime_type="application/json",
            size=info_bytes,
        )
    ]

    if policy.project_scope is None:
        status_bytes = len(redact_secrets(build_control_plane(vault)).encode("utf-8"))
        descriptors.append(
            ResourceDescriptor(
                uri="power://control/status.md",
                name="POWER Control Status",
                description="Content-free control-plane status summary",
                mime_type="text/markdown",
                size=status_bytes,
            )
        )
        tasks_data = ApplicationService(vault).task(action="list").data
        packets: list[Any] = tasks_data if isinstance(tasks_data, list) else []
        tasks_index_text = (
            json.dumps(
                sanitize_mapping({"tasks": packets}),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        descriptors.append(
            ResourceDescriptor(
                uri="power://tasks/index.json",
                name="POWER Tasks Index",
                description="Task v2 list (content-free metadata)",
                mime_type="application/json",
                size=len(tasks_index_text.encode("utf-8")),
            )
        )
        for packet in packets[:200]:
            if isinstance(packet, Mapping):
                task_id = packet.get("task_id")
                if isinstance(task_id, str) and task_id:
                    task_text = (
                        json.dumps(
                            sanitize_mapping(packet),
                            ensure_ascii=False,
                            indent=2,
                            sort_keys=True,
                        )
                        + "\n"
                    )
                    descriptors.append(
                        ResourceDescriptor(
                            uri=f"power://tasks/{task_id}.json",
                            name=f"Task {task_id}",
                            description=f"Task v2 record for {task_id}",
                            mime_type="application/json",
                            size=len(task_text.encode("utf-8")),
                        )
                    )
        root_index = vault / "index.md"
        if is_regular_vault_file(vault, root_index):
            descriptors.append(
                ResourceDescriptor(
                    uri="power://catalog/index.md",
                    name="Vault Root Index",
                    description="Hierarchical root index.md",
                    mime_type="text/markdown",
                    size=root_index.stat().st_size,
                )
            )
        for folder in PARA_FOLDERS:
            sub_index = vault / folder / "_index.md"
            if is_regular_vault_file(vault, sub_index):
                descriptors.append(
                    ResourceDescriptor(
                        uri=f"power://catalog/{folder}/_index.md",
                        name=f"{folder} Sub-Index",
                        description=f"Hierarchical sub-index for {folder}",
                        mime_type="text/markdown",
                        size=sub_index.stat().st_size,
                    )
                )

    note_count = 0
    for filepath in sorted(iter_vault_markdown_files(vault)):
        if note_count >= MAX_LISTED_NOTES:
            break
        if not is_regular_vault_file(vault, filepath):
            continue
        rel = filepath.relative_to(vault).as_posix()
        if should_skip(vault, rel) or is_secret_rel_path(rel):
            continue
        if not policy.is_rel_path_in_scope(rel):
            continue
        file_size = filepath.stat().st_size
        if file_size > MAX_RESOURCE_BYTES:
            continue
        descriptors.append(
            ResourceDescriptor(
                uri=f"power://notes/{rel}",
                name=filepath.name,
                description=f"Vault note {rel}",
                mime_type="text/markdown",
                size=file_size,
            )
        )
        note_count += 1

    return descriptors


def read_scoped_resource(policy: MCPFSPolicyContext, uri: str) -> ResourcePayload:
    """Read and integrity-check an authorized ``power://`` or ``skill://`` resource."""
    kind, target = policy.authorize_resource_uri(uri)
    vault = policy.vault_root

    if kind == "skill":
        skill_name, rel = target.split("/", 1)
        packages = load_skill_packages()
        pkg = packages.get(skill_name)
        if pkg is None or rel not in pkg.files:
            raise FileNotFoundError(f"Skill resource not found: {uri}")
        raw = pkg.files[rel]
        actual_digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        if actual_digest != pkg.hashes.get(rel):
            raise PolicyError(f"Skill integrity verification failed for {uri}")
        mime = "text/markdown" if rel.endswith(".md") else "text/plain"
        return ResourcePayload(
            uri=uri,
            content=raw.decode("utf-8"),
            mime_type=mime,
            sha256=actual_digest,
        )

    if kind == "system":
        doctor = sanitize_doctor_report_for_policy(
            json.loads(report_as_json(run_doctor(vault, probe_embedding=False))),
            project_scope=policy.project_scope,
        )
        payload = sanitize_mapping(
            {
                "schema_version": MCPFS_SCHEMA_VERSION,
                "power_version": __version__,
                "upstream_mcpfs_commit": UPSTREAM_MCPFS_COMMIT,
                "mcpfs_profile": policy.profile,
                "mcpfs_scope": policy.scope,
                "project_scope": policy.project_scope,
                "uid": os.geteuid(),
                "doctor": doctor,
            }
        )
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        return _text_payload(uri, text, "application/json")

    if kind == "control":
        text = redact_secrets(build_control_plane(vault))
        return _text_payload(uri, text, "text/markdown")

    if kind == "tasks":
        service = ApplicationService(vault)
        if target == "index.json":
            data = sanitize_mapping({"tasks": service.task(action="list").data})
            text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            return _text_payload(uri, text, "application/json")
        task_id = target[:-5]
        record = service.task(action="read", task_id=task_id).data
        safe_record = sanitize_mapping(record if isinstance(record, Mapping) else {"data": record})
        text = json.dumps(safe_record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        return _text_payload(uri, text, "application/json")

    if kind == "catalog":
        candidate = vault / target
        if not is_regular_vault_file(vault, candidate):
            raise FileNotFoundError(f"Catalog resource not found: {uri}")
        return _text_payload(uri, _bounded_read_text(vault, candidate), "text/markdown")

    if kind == "notes":
        candidate = policy.validate_vault_relative_target(target, require_file_inside_project=True)
        if should_skip(vault, target) or not is_regular_vault_file(vault, candidate):
            raise FileNotFoundError(f"Vault note not found: {uri}")
        return _text_payload(uri, _bounded_read_text(vault, candidate), "text/markdown")

    raise PolicyError(f"Unsupported resource category: {kind}")


def _text_payload(uri: str, text: str, mime_type: str) -> ResourcePayload:
    digest = f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"
    return ResourcePayload(uri=uri, content=text, mime_type=mime_type, sha256=digest)
