"""Markdown/OKF frontmatter auditor, healer (with `powerd` UDS event reporting), and ROT analysis."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import socket
import stat
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

REQUIRED_OKF_KEYS = ("type", "title", "description", "timestamp")
ALLOWED_OKF_TYPES = frozenset(
    {"Project", "Area", "Resource", "Daily Log", "Archive", "System Guide"}
)
READONLY_PROJECTION_BANNER = (
    "<!-- READ-ONLY PROJECTION FROM powerd LEDGER — DO NOT EDIT MANUALLY -->"
)
_SKIP_DIRS = {".git", ".power", ".venv", "venv", "target", "node_modules", "__pycache__"}
_PROJECTION_FILES = {"POWER_STATUS.md", "POWER Control.base"}
_HEADING_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_MAX_NOTE_BYTES = 1_048_576
_MAX_AUDIT_ISSUES = 5_000
_MAX_UDS_RESP_BYTES = 1_048_576
_MAX_UDS_BATCH_BYTES = 512 * 1024


@dataclass(slots=True)
class AuditIssue:
    """Single OKF or ROT validation finding inside a Markdown note."""

    rel_path: str
    kind: str
    message: str


def _iter_markdown_files(vault_root: Path) -> list[tuple[str, Path]]:
    root = vault_root.resolve()
    out: list[tuple[str, Path]] = []
    for cur_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        cur = Path(cur_dir)
        for name in sorted(filenames):
            if not name.endswith(".md") or name in _PROJECTION_FILES:
                continue
            cand = cur / name
            if cand.is_symlink():
                continue
            resolved = cand.resolve()
            if not resolved.is_relative_to(root):
                continue
            out.append((resolved.relative_to(root).as_posix(), resolved))
    return out


def _split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text
    lines = text.splitlines(keepends=True)
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text
    raw_yaml = "".join(lines[1:end_idx])
    body = "".join(lines[end_idx + 1 :])
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        return None, text
    return (parsed if isinstance(parsed, dict) else None), body


def _read_note_nofollow(path: Path) -> str | None:
    """Safely read up to 1 MiB from a non-symlink regular file using O_NOFOLLOW."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > _MAX_NOTE_BYTES:
            return None
        chunks: list[bytes] = []
        total = 0
        while True:
            piece = os.read(fd, 65536)
            if not piece:
                break
            total += len(piece)
            if total > _MAX_NOTE_BYTES:
                return None
            chunks.append(piece)
        return b"".join(chunks).decode("utf-8", errors="replace")
    finally:
        os.close(fd)


def _atomic_write_text(
    target: Path, content: str, *, mode: int | None = None, refuse_symlink: bool = True
) -> None:
    """Write atomically inside `target.parent` without symlink substitution."""
    if refuse_symlink:
        with contextlib.suppress(FileNotFoundError):
            st = os.lstat(target)
            if stat.S_ISLNK(st.st_mode):
                msg = f"Refusing to overwrite symlink at '{target}'"
                raise PermissionError(msg)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _parse_iso_date(raw: Any) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        candidate = raw.strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(candidate).date()
        except ValueError:
            return None
    return None


def _validate_okf_values(rel: str, fm: dict[str, Any], issues: list[AuditIssue]) -> None:
    missing = [k for k in REQUIRED_OKF_KEYS if k not in fm or fm[k] in (None, "")]
    if missing:
        issues.append(AuditIssue(rel, "okf_incomplete", f"Missing keys: {', '.join(missing)}"))
    desc = str(fm.get("description", ""))
    if len(desc) > 150:
        issues.append(AuditIssue(rel, "okf_desc_length", "description exceeds 150 chars"))
    note_type = fm.get("type")
    if note_type not in ALLOWED_OKF_TYPES:
        issues.append(AuditIssue(rel, "okf_invalid_type", f"Unsupported OKF type: {note_type!r}"))
    # `tags` is optional in OKF v0.1; an explicit value must be a list of strings.
    if "tags" in fm and (
        fm["tags"] is None
        or not isinstance(fm["tags"], list)
        or not all(isinstance(t, str) for t in fm["tags"])
    ):
        issues.append(AuditIssue(rel, "okf_invalid_tags", "tags must be a list of strings"))
    ts = fm.get("timestamp")
    if ts is not None and _parse_iso_date(ts) is None:
        issues.append(AuditIssue(rel, "okf_invalid_timestamp", "timestamp must be ISO-8601"))


def audit_vault(vault_root: Path, *, include_rot: bool = False) -> dict[str, Any]:
    """Audit OKF frontmatter across Markdown notes and optionally detect ROT notes."""
    issues: list[AuditIssue] = []
    seen_hashes: dict[str, str] = {}
    notes = _iter_markdown_files(vault_root)
    today_utc = datetime.now(UTC).date()
    truncated = False

    def _add(issue: AuditIssue) -> None:
        nonlocal truncated
        if len(issues) < _MAX_AUDIT_ISSUES:
            issues.append(issue)
        else:
            truncated = True

    for rel, path in notes:
        content = _read_note_nofollow(path)
        if content is None:
            _add(
                AuditIssue(
                    rel, "note_unreadable_or_oversized", "Note skipped (>1 MiB or unsafe link)"
                )
            )
            continue
        fm, body = _split_frontmatter(content)
        if fm is None:
            _add(AuditIssue(rel, "okf_missing", "Missing or invalid YAML frontmatter"))
        else:
            temp_issues: list[AuditIssue] = []
            _validate_okf_values(rel, fm, temp_issues)
            for iss in temp_issues:
                _add(iss)

        if include_rot:
            stripped_body = body.strip()
            if len(stripped_body) < 20:
                _add(AuditIssue(rel, "rot_trivial", "Body under 20 characters"))
            bhash = hashlib.sha256(stripped_body.encode("utf-8")).hexdigest()
            if stripped_body and bhash in seen_hashes:
                _add(
                    AuditIssue(rel, "rot_redundant", f"Duplicate content of '{seen_hashes[bhash]}'")
                )
            elif stripped_body:
                seen_hashes[bhash] = rel
            if fm is not None:
                if str(fm.get("status", "")).lower() in {"deprecated", "obsolete"}:
                    _add(AuditIssue(rel, "rot_outdated", "Note status marked deprecated"))
                if "expiry" in fm:
                    exp_date = _parse_iso_date(fm.get("expiry"))
                    if exp_date is not None and exp_date < today_utc:
                        _add(AuditIssue(rel, "rot_outdated", f"Expired on {exp_date.isoformat()}"))

    return {
        "notes_scanned": len(notes),
        "issue_count": len(issues),
        "truncated": truncated,
        "issues": [{"rel_path": i.rel_path, "kind": i.kind, "message": i.message} for i in issues],
    }


def _build_default_frontmatter(
    rel_path: str, existing: dict[str, Any] | None, body: str
) -> dict[str, Any]:
    fm = dict(existing) if existing else {}
    m = _HEADING_RE.search(body)
    inferred_title = m.group(1).strip() if m else Path(rel_path).stem.replace("_", " ").title()
    snippet = " ".join(body.strip().split())[:140] or f"Note {inferred_title}"
    fm.setdefault("type", "Resource")
    fm.setdefault("title", inferred_title)
    if not fm.get("description"):
        fm["description"] = snippet
    elif len(str(fm["description"])) > 150:
        fm["description"] = str(fm["description"])[:150]
    # Missing tags are valid; only repair a present-but-invalid tag value here.
    if "tags" in fm and (
        fm["tags"] is None
        or not isinstance(fm["tags"], list)
        or not all(isinstance(t, str) for t in fm["tags"])
    ):
        fm["tags"] = ["power"]
    if not fm.get("timestamp"):
        fm["timestamp"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return fm


def _validate_powerd_socket(powerd_socket: Path) -> None:
    st = os.lstat(powerd_socket)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.getuid():
        msg = f"Invalid or untrusted powerd socket: '{powerd_socket}'"
        raise PermissionError(msg)


def _uds_call_one(
    powerd_socket: Path, envelope: dict[str, Any], *, expected_trace_id: str
) -> dict[str, Any]:
    raw_req = (json.dumps(envelope, separators=(",", ":")) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(5.0)
        conn.connect(str(powerd_socket))
        conn.sendall(raw_req)
        chunks: list[bytes] = []
        total = 0
        while True:
            buf = conn.recv(65536)
            if not buf:
                break
            total += len(buf)
            if total > _MAX_UDS_RESP_BYTES:
                msg = "powerd UDS response exceeded 1 MiB limit"
                raise ValueError(msg)
            chunks.append(buf)
            if b"\n" in buf:
                break
    raw_line = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
    if not raw_line:
        msg = "powerd closed UDS stream without response"
        raise RuntimeError(msg)
    resp = json.loads(raw_line)
    if (
        not isinstance(resp, dict)
        or not resp.get("ok")
        or resp.get("id") != envelope["id"]
        or resp.get("trace_id") != expected_trace_id
    ):
        msg = f"powerd audit rejected or mismatched response: {resp!r}"
        raise RuntimeError(msg)
    return resp


def _report_heal_to_powerd(
    powerd_socket: Path,
    *,
    vault_root: Path,
    healed_files: list[str],
    project_id: str,
    trace_id: str,
) -> bool:
    _validate_powerd_socket(powerd_socket)
    batches: list[list[str]] = []
    current: list[str] = []
    cur_bytes = 256
    for rel in healed_files:
        item_cost = len(rel.encode("utf-8")) + 8
        if current and (cur_bytes + item_cost) > _MAX_UDS_BATCH_BYTES:
            batches.append(current)
            current = [rel]
            cur_bytes = 256 + item_cost
        else:
            current.append(rel)
            cur_bytes += item_cost
    if current:
        batches.append(current)

    for idx, batch in enumerate(batches, start=1):
        envelope = {
            "id": idx,
            "method": "ledger.append",
            "trace_id": trace_id,
            "params": {
                "project_id": project_id,
                "event_type": "observation.recorded",
                "actor": "power_knowledge:healer",
                "source": "power_knowledge",
                "payload": {
                    "action": "okf_frontmatter_healed",
                    "vault_root": str(vault_root),
                    "batch_index": idx,
                    "batch_total": len(batches),
                    "healed_files": batch,
                },
            },
        }
        _uds_call_one(powerd_socket, envelope, expected_trace_id=trace_id)
    return True


def plan_or_apply_heal(
    vault_root: Path,
    *,
    apply: bool = False,
    powerd_socket: Path | None = None,
    project_id: str = "prj_control_plane",
    trace_id: str = "0" * 32,
) -> dict[str, Any]:
    """Generate deterministic OKF healing plan and optionally apply + log to ``powerd``."""
    if apply and powerd_socket is not None:
        _validate_powerd_socket(powerd_socket)
        # Verify powerd is reachable before mutating vault files so failures never orphan writes.
        _uds_call_one(
            powerd_socket,
            {"id": 0, "method": "status", "trace_id": trace_id, "params": {}},
            expected_trace_id=trace_id,
        )

    planned: list[dict[str, Any]] = []
    healed_files: list[str] = []
    for rel, abs_path in _iter_markdown_files(vault_root):
        raw = _read_note_nofollow(abs_path)
        if raw is None:
            continue
        fm, body = _split_frontmatter(raw)
        missing = (
            list(REQUIRED_OKF_KEYS)
            if fm is None
            else [k for k in REQUIRED_OKF_KEYS if k not in fm or fm[k] in (None, "")]
        )
        desc_too_long = fm is not None and len(str(fm.get("description", ""))) > 150
        if not missing and not desc_too_long:
            continue

        updated_fm = _build_default_frontmatter(rel, fm, body)
        planned.append({"rel_path": rel, "missing_keys": missing, "applied": apply})
        if apply and not abs_path.is_symlink():
            dumped = yaml.safe_dump(updated_fm, sort_keys=False, allow_unicode=True).strip()
            clean_body = body.lstrip("\r\n")
            new_text = f"---\n{dumped}\n---\n\n{clean_body}"
            if not new_text.endswith("\n"):
                new_text += "\n"
            _atomic_write_text(abs_path, new_text, mode=None, refuse_symlink=True)
            healed_files.append(rel)

    powerd_audited = False
    if apply and healed_files and powerd_socket is not None:
        powerd_audited = _report_heal_to_powerd(
            powerd_socket,
            vault_root=vault_root,
            healed_files=healed_files,
            project_id=project_id,
            trace_id=trace_id,
        )

    return {
        "apply": apply,
        "planned_count": len(planned),
        "healed_count": len(healed_files),
        "powerd_audited": powerd_audited,
        "plans": planned,
    }


def generate_readonly_projections(
    vault_root: Path,
    project_state: dict[str, Any],
) -> dict[str, str]:
    """Write read-only ``POWER_STATUS.md`` and ``POWER Control.base`` derived from ``powerd``."""
    root = vault_root.resolve()
    pid = str(project_state.get("project_id", "unknown"))
    phase = str(project_state.get("current_phase", "DISCOVERY"))
    rev = str(project_state.get("state_revision", "0" * 64))
    seq = int(project_state.get("last_event_sequence", 0))
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    status_md = "\n".join(
        [
            "---",
            "type: Area",
            f'title: "POWER Status Projection ({pid})"',
            'description: "Read-only state projection generated from powerd canonical ledger."',
            "tags: [power, projection, readonly]",
            f"timestamp: {now_iso}",
            "read_only: true",
            "---",
            "",
            READONLY_PROJECTION_BANNER,
            "",
            f"# Project Status: `{pid}`",
            "",
            f"- **Authoritative Phase:** `{phase}`",
            f"- **Last Event Sequence:** `{seq}`",
            f"- **State Revision:** `{rev}`",
            f"- **Generated At:** `{now_iso}`",
            "",
        ]
    )
    status_path = root / "POWER_STATUS.md"
    _atomic_write_text(status_path, status_md, mode=0o400, refuse_symlink=True)

    control_base = yaml.safe_dump(
        {
            "read_only": True,
            "source_authority": "powerd_ledger",
            "warning": READONLY_PROJECTION_BANNER,
            "filters": {"and": ['file.ext == "md"', 'type != ""']},
            "views": [
                {
                    "type": "table",
                    "name": f"POWER ({pid})",
                    "order": ["file.name", "type", "tags", "timestamp"],
                }
            ],
        },
        sort_keys=False,
        allow_unicode=True,
    )
    base_path = root / "POWER Control.base"
    _atomic_write_text(base_path, control_base, mode=0o400, refuse_symlink=True)

    return {
        "power_status_path": str(status_path),
        "power_control_base_path": str(base_path),
    }
