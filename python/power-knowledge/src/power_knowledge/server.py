"""Asyncio Unix Domain Socket JSON-RPC 2.0 server speaking `contracts/knowledge_rpc.schema.json`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from .contracts import (
    KnowledgeAuditParams,
    KnowledgeHealPlanParams,
    KnowledgeQueryParams,
    KnowledgeRpcError,
    KnowledgeRpcRequest,
    KnowledgeRpcResponse,
    KnowledgeSyncParams,
)
from .indexer import KnowledgeIndexer
from .spi import ExternalSpiClient, SpiConfig
from .vault_ops import audit_vault, plan_or_apply_heal

MAX_RPC_LINE_BYTES = 1_048_576
MAX_RPC_RESPONSE_BYTES = 4 * 1024 * 1024
_TRACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class KnowledgeSidecarServer:
    """Async UDS server executing `knowledge.*` RPC calls for `powerd`."""

    def __init__(
        self,
        *,
        socket_path: Path,
        allowed_root: Path | None = None,
        powerd_socket: Path | None = None,
        spi: ExternalSpiClient | None = None,
        cache_root: Path | None = None,
    ) -> None:
        self.socket_path = socket_path
        self.allowed_root = allowed_root.resolve() if allowed_root is not None else None
        self.powerd_socket = powerd_socket
        self.spi = spi or ExternalSpiClient(SpiConfig.from_env())
        self.cache_root = cache_root
        self._server: asyncio.AbstractServer | None = None
        self._socket_inode: tuple[int, int] | None = None

    def _validate_vault_root(self, raw_vault: str) -> Path:
        resolved = Path(raw_vault).resolve()
        if not resolved.exists() or not resolved.is_dir():
            msg = f"vault_root does not exist or is not a directory: '{raw_vault}'"
            raise ValueError(msg)
        if self.allowed_root is not None and not resolved.is_relative_to(self.allowed_root):
            msg = f"vault_root '{resolved}' escapes allowed_root '{self.allowed_root}'"
            raise PermissionError(msg)
        return resolved

    async def handle_request(self, raw_line: str) -> KnowledgeRpcResponse:
        """Validate JSON-RPC request against Pydantic contract and execute handler."""
        req_id: str | int = "unknown"
        trace_id = "0" * 32
        try:
            raw_obj = json.loads(raw_line)
            if isinstance(raw_obj, dict):
                raw_id = raw_obj.get("id")
                if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool):
                    req_id = raw_id
                raw_tid = raw_obj.get("trace_id")
                if isinstance(raw_tid, str) and _TRACE_ID_RE.fullmatch(raw_tid):
                    trace_id = raw_tid
            req = KnowledgeRpcRequest.model_validate(raw_obj)
        except Exception as exc:
            return KnowledgeRpcResponse(
                id=req_id,
                trace_id=trace_id,
                result=None,
                error=KnowledgeRpcError(code=-32600, message=f"Invalid request: {exc}", data=None),
            )

        try:
            result = await self._dispatch(req)
        except PermissionError as exc:
            return KnowledgeRpcResponse(
                id=req.id,
                trace_id=req.trace_id,
                result=None,
                error=KnowledgeRpcError(code=-32003, message=str(exc), data=None),
            )
        except Exception as exc:
            return KnowledgeRpcResponse(
                id=req.id,
                trace_id=req.trace_id,
                result=None,
                error=KnowledgeRpcError(code=-32000, message=str(exc), data=None),
            )

        return KnowledgeRpcResponse(id=req.id, trace_id=req.trace_id, result=result, error=None)

    async def _dispatch(self, req: KnowledgeRpcRequest) -> dict[str, Any]:
        params = req.params
        method = req.method
        if method == "knowledge.health":
            return {
                "status": "ok",
                "sidecar": "power-knowledge",
                "embeddings_enabled": self.spi.embeddings_enabled,
                "rerank_enabled": self.spi.rerank_enabled,
                "trace_id": req.trace_id,
            }

        if isinstance(params, KnowledgeSyncParams):
            vault_root = self._validate_vault_root(params.vault_root)
            indexer = KnowledgeIndexer(vault_root, spi=self.spi, cache_root=self.cache_root)
            rep = await indexer.sync(
                full_rebuild=params.full_rebuild,
                with_embeddings=params.with_embeddings,
                trace_id=req.trace_id,
            )
            return {
                "index_db_path": rep.index_db_path,
                "files_indexed": rep.files_indexed,
                "files_skipped": rep.files_skipped,
                "files_deleted": rep.files_deleted,
                "chunks_written": rep.chunks_written,
                "embeddings_written": rep.embeddings_written,
                "sqlite_vec_available": rep.sqlite_vec_available,
            }
        if isinstance(params, KnowledgeQueryParams):
            vault_root = self._validate_vault_root(params.vault_root)
            indexer = KnowledgeIndexer(vault_root, spi=self.spi, cache_root=self.cache_root)
            return await indexer.query(
                params.query,
                mode=params.mode,
                limit=params.limit,
                rerank=params.rerank,
                trace_id=req.trace_id,
            )
        if isinstance(params, KnowledgeAuditParams):
            vault_root = self._validate_vault_root(params.vault_root)
            return audit_vault(vault_root, include_rot=params.include_rot)
        if isinstance(params, KnowledgeHealPlanParams):
            vault_root = self._validate_vault_root(params.vault_root)
            return plan_or_apply_heal(
                vault_root,
                apply=params.apply,
                powerd_socket=self.powerd_socket,
                trace_id=req.trace_id,
            )
        msg = f"Unsupported method '{method}'"
        raise ValueError(msg)

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            while True:
                try:
                    chunk = await reader.readline()
                except asyncio.LimitOverrunError:
                    err_resp = KnowledgeRpcResponse(
                        id="unknown",
                        trace_id="0" * 32,
                        result=None,
                        error=KnowledgeRpcError(
                            code=-32600, message="Line exceeds 1 MiB limit", data=None
                        ),
                    )
                    writer.write((err_resp.model_dump_json() + "\n").encode("utf-8"))
                    await writer.drain()
                    break
                if not chunk:
                    break
                if len(chunk) > MAX_RPC_LINE_BYTES:
                    err_resp = KnowledgeRpcResponse(
                        id="unknown",
                        trace_id="0" * 32,
                        result=None,
                        error=KnowledgeRpcError(
                            code=-32600, message="Line exceeds 1 MiB limit", data=None
                        ),
                    )
                    writer.write((err_resp.model_dump_json() + "\n").encode("utf-8"))
                    await writer.drain()
                    break
                raw = chunk.decode("utf-8", errors="replace").strip()
                if not raw:
                    continue
                resp = await self.handle_request(raw)
                serialized = (resp.model_dump_json() + "\n").encode("utf-8")
                if len(serialized) > MAX_RPC_RESPONSE_BYTES:
                    err_resp = KnowledgeRpcResponse(
                        id=resp.id,
                        trace_id=resp.trace_id,
                        result=None,
                        error=KnowledgeRpcError(
                            code=-32000,
                            message="Sidecar response exceeded 4 MiB framing limit",
                            data=None,
                        ),
                    )
                    serialized = (err_resp.model_dump_json() + "\n").encode("utf-8")
                writer.write(serialized)
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def start(self) -> None:
        """Bind Unix socket (`0700` parent if created, `0600` socket, symlink/non-socket refusal)."""
        parent = self.socket_path.parent
        existed_before = parent.exists()
        parent.mkdir(parents=True, exist_ok=True)
        if not existed_before:
            os.chmod(parent, 0o700)
        with contextlib.suppress(FileNotFoundError):
            st = os.lstat(self.socket_path)
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISSOCK(st.st_mode):
                msg = f"Refusing symlink or non-socket file at sidecar socket path: {self.socket_path}"
                raise PermissionError(msg)
            self.socket_path.unlink()
        self._server = await asyncio.start_unix_server(
            self._handle_client, path=str(self.socket_path), limit=MAX_RPC_LINE_BYTES
        )
        os.chmod(self.socket_path, 0o600)
        bound_st = os.lstat(self.socket_path)
        self._socket_inode = (bound_st.st_dev, bound_st.st_ino)

    async def serve_forever(self) -> None:
        """Run UDS accept loop until stopped."""
        if self._server is None:
            await self.start()
        assert self._server is not None
        async with self._server:
            await self._server.serve_forever()

    async def close(self) -> None:
        """Stop listening and unlink socket only if inode matches this server instance."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        if self._socket_inode is not None:
            try:
                with contextlib.suppress(FileNotFoundError):
                    st = os.lstat(self.socket_path)
                    if (
                        not stat.S_ISLNK(st.st_mode)
                        and (st.st_dev, st.st_ino) == self._socket_inode
                    ):
                        self.socket_path.unlink(missing_ok=True)
            finally:
                self._socket_inode = None


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint running `power-knowledge` UDS server."""
    parser = argparse.ArgumentParser(prog="power-knowledge")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--allowed-root", type=Path, default=None)
    parser.add_argument(
        "--allow-any-root",
        action="store_true",
        help="Disable default CWD allowed_root containment check",
    )
    parser.add_argument("--powerd-socket", type=Path, default=None)
    ns = parser.parse_args(argv)
    effective_root = None if ns.allow_any_root else (ns.allowed_root or Path.cwd())
    srv = KnowledgeSidecarServer(
        socket_path=ns.socket,
        allowed_root=effective_root,
        powerd_socket=ns.powerd_socket,
    )
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(srv.serve_forever())
    return 0
