"""Incremental SQLite FTS5 + dense vector indexer in `$XDG_CACHE_HOME/power/<hash>/index.db`."""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from .spi import ExternalSpiClient, SpiSecurityError

_INDEX_EXTENSIONS = {".md", ".py", ".rs", ".ts", ".js", ".toml", ".yaml", ".yml"}
_SKIP_DIRS = {".git", ".power", ".venv", "venv", "target", "node_modules", "__pycache__"}
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_MAX_FILE_BYTES = 1_048_576


def compute_content_hash(data: bytes) -> str:
    """Compute a deterministic fast digest using `blake3` when installed, else `blake2b`."""
    try:
        mod = importlib.import_module("blake3")
        return f"b3:{mod.blake3(data).hexdigest()}"
    except ImportError:
        return f"b2b:{hashlib.blake2b(data, digest_size=32).hexdigest()}"


def vault_cache_db_path(vault_root: Path, *, cache_root: Path | None = None) -> Path:
    """Return `$XDG_CACHE_HOME/power/<vault-sha256-16>/index.db` outside the vault tree."""
    resolved_vault = vault_root.resolve()
    base = cache_root
    if base is None:
        xdg = os.getenv("XDG_CACHE_HOME")
        base = Path(xdg) if xdg else (Path.home() / ".cache")
    resolved_base = base.resolve()
    if resolved_base.is_relative_to(resolved_vault):
        msg = f"cache_root '{resolved_base}' must reside outside vault_root '{resolved_vault}'"
        raise ValueError(msg)
    digest = hashlib.sha256(str(resolved_vault).encode("utf-8")).hexdigest()[:16]
    db_dir = resolved_base / "power" / digest
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "index.db"


@dataclass(slots=True)
class SyncReport:
    """Summary of an incremental vault indexing run."""

    index_db_path: str
    files_indexed: int
    files_skipped: int
    files_deleted: int
    chunks_written: int
    embeddings_written: int
    sqlite_vec_available: bool


@dataclass(slots=True)
class SearchHit:
    """Structured search hit returned to `powerd`."""

    rel_path: str
    heading: str
    snippet: str
    score: float
    chunk_hash: str


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _split_long_section(heading: str, body: str) -> list[tuple[str, str]]:
    if len(body) <= 2000:
        return [(heading, body)]
    parts: list[tuple[str, str]] = []
    step = 1800
    for idx in range(0, len(body), step):
        part = body[idx : idx + 2000].strip()
        if part:
            part_label = heading if idx == 0 else f"{heading}#part{idx // step + 1}"
            parts.append((part_label, part))
    return parts


def _split_into_chunks(rel_path: str, text: str) -> list[tuple[str, str]]:
    """Split Markdown by headings or source files into bounded paragraph/block chunks."""
    if rel_path.endswith(".md"):
        chunks: list[tuple[str, str]] = []
        heading = Path(rel_path).stem
        buf: list[str] = []
        for line in text.splitlines():
            m = _HEADING_RE.match(line)
            if m:
                body = "\n".join(buf).strip()
                if body:
                    chunks.extend(_split_long_section(heading, body))
                heading = m.group(2)
                buf = [line]
            else:
                buf.append(line)
        tail = "\n".join(buf).strip()
        if tail:
            chunks.extend(_split_long_section(heading, tail))
        return chunks or _split_long_section(Path(rel_path).stem, text.strip())

    stripped = text.strip()
    if not stripped:
        return []
    blocks: list[tuple[str, str]] = []
    step = 1500
    for idx in range(0, len(stripped), step):
        part = stripped[idx : idx + step]
        blocks.append((f"{Path(rel_path).name}#part{idx // step + 1}", part))
    return blocks


def _read_regular_file_bytes(path: Path, max_bytes: int = _MAX_FILE_BYTES) -> bytes | None:
    """Safely read up to `max_bytes` from a non-symlink regular file using O_NOFOLLOW."""
    import stat

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            return None
        chunks: list[bytes] = []
        total = 0
        while True:
            piece = os.read(fd, 65536)
            if not piece:
                break
            total += len(piece)
            if total > max_bytes:
                return None
            chunks.append(piece)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _iter_vault_files(vault_root: Path) -> list[tuple[str, Path]]:
    root = vault_root.resolve()
    items: list[tuple[str, Path]] = []
    for cur_dir, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        cur_path = Path(cur_dir)
        for name in sorted(filenames):
            candidate = cur_path / name
            if candidate.is_symlink() or candidate.suffix.lower() not in _INDEX_EXTENSIONS:
                continue
            resolved = candidate.resolve()
            if not resolved.is_relative_to(root):
                continue
            try:
                if resolved.stat().st_size > _MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            items.append((resolved.relative_to(root).as_posix(), resolved))
    return items


def _probe_sqlite_vec(conn: sqlite3.Connection) -> bool:
    try:
        mod = importlib.import_module("sqlite_vec")
        conn.enable_load_extension(True)
        mod.load(conn)
        conn.enable_load_extension(False)
    except Exception:
        return False
    return True


class KnowledgeIndexer:
    """SQLite FTS5 (`lexical`) and FTS5+Vector/Rerank (`hybrid`) vault indexer."""

    def __init__(
        self,
        vault_root: Path,
        *,
        spi: ExternalSpiClient | None = None,
        cache_root: Path | None = None,
    ) -> None:
        self.vault_root = vault_root.resolve()
        self.db_path = vault_cache_db_path(self.vault_root, cache_root=cache_root)
        self.spi = spi or ExternalSpiClient()
        self.sqlite_vec_available = False
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
        except BaseException:
            conn.close()
            raise
        return conn

    def _init_schema(self) -> None:
        with contextlib.closing(self._connect()) as conn, conn:
            self.sqlite_vec_available = _probe_sqlite_vec(conn)
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS indexed_files (
                    rel_path TEXT PRIMARY KEY,
                    file_hash TEXT NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rel_path TEXT NOT NULL,
                    heading TEXT NOT NULL,
                    chunk_hash TEXT NOT NULL,
                    text TEXT NOT NULL,
                    embedding_json TEXT
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    rel_path,
                    heading,
                    text
                );
                """
            )

    async def sync(
        self,
        *,
        full_rebuild: bool = False,
        with_embeddings: bool = True,
        trace_id: str = "0" * 32,
    ) -> SyncReport:
        """Incrementally index changed files (skipping unchanged hashes in O(1))."""
        files = _iter_vault_files(self.vault_root)
        live_paths = {rel for rel, _ in files}
        files_indexed = 0
        files_skipped = 0
        chunks_written = 0
        embeddings_written = 0

        with contextlib.closing(self._connect()) as conn, conn:
            if full_rebuild:
                conn.execute("DELETE FROM chunks_fts")
                conn.execute("DELETE FROM chunks")
                conn.execute("DELETE FROM indexed_files")

            existing_hashes: dict[str, str] = {
                row["rel_path"]: row["file_hash"]
                for row in conn.execute("SELECT rel_path, file_hash FROM indexed_files").fetchall()
            }
            deleted = sorted(set(existing_hashes) - live_paths)
            for rel in deleted:
                conn.execute("DELETE FROM chunks_fts WHERE rel_path = ?", (rel,))
                conn.execute("DELETE FROM chunks WHERE rel_path = ?", (rel,))
                conn.execute("DELETE FROM indexed_files WHERE rel_path = ?", (rel,))
            files_deleted = len(deleted)

            pending_embed_chunks: list[tuple[int, str]] = []
            now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            for rel, abs_path in files:
                raw = _read_regular_file_bytes(abs_path)
                if raw is None:
                    continue
                fhash = compute_content_hash(raw)
                if existing_hashes.get(rel) == fhash:
                    files_skipped += 1
                    continue
                files_indexed += 1
                conn.execute("DELETE FROM chunks_fts WHERE rel_path = ?", (rel,))
                conn.execute("DELETE FROM chunks WHERE rel_path = ?", (rel,))
                text = raw.decode("utf-8", errors="replace")
                for heading, body in _split_into_chunks(rel, text):
                    chash = compute_content_hash(f"{heading}\n{body}".encode())
                    cur = conn.execute(
                        "INSERT INTO chunks (rel_path, heading, chunk_hash, text) VALUES (?, ?, ?, ?)",
                        (rel, heading, chash, body),
                    )
                    cid = int(cur.lastrowid or 0)
                    conn.execute(
                        "INSERT INTO chunks_fts (chunk_id, rel_path, heading, text) VALUES (?, ?, ?, ?)",
                        (cid, rel, heading, body),
                    )
                    chunks_written += 1
                    pending_embed_chunks.append((cid, body))

                stat_res = abs_path.stat()
                conn.execute(
                    """
                    INSERT INTO indexed_files (rel_path, file_hash, mtime_ns, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(rel_path) DO UPDATE SET
                        file_hash = excluded.file_hash,
                        mtime_ns = excluded.mtime_ns,
                        updated_at = excluded.updated_at
                    """,
                    (rel, fhash, stat_res.st_mtime_ns, now_iso),
                )

        if with_embeddings and self.spi.embeddings_enabled:
            with contextlib.closing(self._connect()) as conn:
                missing_rows = conn.execute(
                    "SELECT chunk_id, text FROM chunks WHERE embedding_json IS NULL"
                ).fetchall()
            embed_map: dict[int, str] = {int(r["chunk_id"]): str(r["text"]) for r in missing_rows}
            for cid, txt in pending_embed_chunks:
                embed_map.setdefault(cid, txt)
            to_embed = sorted(embed_map.items(), key=lambda pair: pair[0])
            if to_embed:
                vectors = await self.spi.embed_texts(
                    [txt for _, txt in to_embed], trace_id=trace_id
                )
                if len(vectors) == len(to_embed):
                    with contextlib.closing(self._connect()) as conn, conn:
                        for (cid, _), vec in zip(to_embed, vectors, strict=True):
                            conn.execute(
                                "UPDATE chunks SET embedding_json = ? WHERE chunk_id = ?",
                                (json.dumps(vec), cid),
                            )
                            embeddings_written += 1

        return SyncReport(
            index_db_path=str(self.db_path),
            files_indexed=files_indexed,
            files_skipped=files_skipped,
            files_deleted=files_deleted,
            chunks_written=chunks_written,
            embeddings_written=embeddings_written,
            sqlite_vec_available=self.sqlite_vec_available,
        )

    def _lexical_search(self, query_text: str, limit: int) -> list[dict[str, Any]]:
        tokens = [t for t in re.findall(r"\w+", query_text, flags=re.UNICODE) if t]
        if not tokens:
            return []
        fts_expr = " OR ".join(f'"{t}"' for t in tokens[:16])
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.chunk_id, c.rel_path, c.heading, c.text, c.chunk_hash,
                       bm25(chunks_fts) AS rank_score
                FROM chunks_fts
                JOIN chunks c ON c.chunk_id = chunks_fts.chunk_id
                WHERE chunks_fts MATCH ?
                ORDER BY rank_score ASC
                LIMIT ?
                """,
                (fts_expr, limit),
            ).fetchall()
        return [
            {
                "chunk_id": int(r["chunk_id"]),
                "rel_path": str(r["rel_path"]),
                "heading": str(r["heading"]),
                "text": str(r["text"]),
                "chunk_hash": str(r["chunk_hash"]),
                "score": max(0.0, -float(r["rank_score"]) + 1.0),
            }
            for r in rows
        ]

    async def query(
        self,
        query_text: str,
        *,
        mode: str = "lexical",
        limit: int = 10,
        rerank: bool = False,
        trace_id: str = "0" * 32,
    ) -> dict[str, Any]:
        """Run `lexical` (FTS5 BM25) or `hybrid` (FTS5 + Vector + optional `/v1/rerank`)."""
        if mode not in {"lexical", "hybrid"}:
            msg = f"Unsupported search mode '{mode}', expected 'lexical' or 'hybrid'"
            raise ValueError(msg)

        lex_rows = self._lexical_search(query_text, max(limit * 3, 15))
        candidates: dict[int, dict[str, Any]] = {}
        for rank, row in enumerate(lex_rows, start=1):
            row["rrf"] = 1.0 / (60.0 + rank)
            candidates[row["chunk_id"]] = row

        degraded_vector = False
        if mode == "hybrid" and self.spi.embeddings_enabled:
            try:
                q_vecs = await self.spi.embed_texts([query_text], trace_id=trace_id)
                if q_vecs:
                    q_vec = q_vecs[0]
                    with contextlib.closing(self._connect()) as conn:
                        total_chunks = int(
                            conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
                        )
                        vec_rows = conn.execute(
                            "SELECT chunk_id, rel_path, heading, text, chunk_hash, embedding_json "
                            "FROM chunks WHERE embedding_json IS NOT NULL"
                        ).fetchall()
                    if total_chunks > 0 and not vec_rows:
                        degraded_vector = True
                    scored: list[tuple[float, dict[str, Any]]] = []
                    for r in vec_rows:
                        vec = json.loads(r["embedding_json"])
                        sim = _cosine(q_vec, vec)
                        scored.append(
                            (
                                sim,
                                {
                                    "chunk_id": int(r["chunk_id"]),
                                    "rel_path": str(r["rel_path"]),
                                    "heading": str(r["heading"]),
                                    "text": str(r["text"]),
                                    "chunk_hash": str(r["chunk_hash"]),
                                },
                            )
                        )
                    scored.sort(key=lambda pair: pair[0], reverse=True)
                    for rank, (sim, item) in enumerate(scored[: max(limit * 3, 15)], start=1):
                        cid = int(item["chunk_id"])
                        entry = candidates.setdefault(cid, {**item, "rrf": 0.0})
                        entry["rrf"] += (1.0 / (60.0 + rank)) + max(0.0, sim) * 0.05
            except (httpx.HTTPError, SpiSecurityError, ValueError):
                degraded_vector = True
        elif mode == "hybrid":
            degraded_vector = True

        ordered = sorted(candidates.values(), key=lambda c: c["rrf"], reverse=True)[
            : max(limit * 2, limit)
        ]
        if rerank and ordered and self.spi.rerank_enabled:
            try:
                rr = await self.spi.rerank_documents(
                    query_text,
                    [c["text"] for c in ordered],
                    top_n=limit,
                    trace_id=trace_id,
                )
                if rr:
                    reranked = []
                    for idx, rel_score in rr:
                        if 0 <= idx < len(ordered):
                            item = dict(ordered[idx])
                            item["rrf"] = rel_score
                            reranked.append(item)
                    if reranked:
                        ordered = reranked
            except (httpx.HTTPError, SpiSecurityError, ValueError):
                degraded_vector = True

        hits = [
            {
                "rel_path": c["rel_path"],
                "heading": c["heading"],
                "snippet": c["text"][:320],
                "score": round(float(c["rrf"]), 6),
                "chunk_hash": c["chunk_hash"],
            }
            for c in ordered[:limit]
        ]
        return {
            "mode": mode,
            "index_db_path": str(self.db_path),
            "degraded_vector": degraded_vector,
            "hits": hits,
            "trace_id": trace_id,
        }
