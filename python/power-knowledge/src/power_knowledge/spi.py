"""External OpenAI-compatible HTTP SPI client (`/v1/embeddings` and `/v1/rerank`).

Zero hardcoded ONNX/ML model weights or `models.lock.json` coupling inside control plane.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

DEFAULT_EMBED_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_RERANK_MODEL = "Qwen/Qwen3-Reranker-0.6B"
_MAX_URL_LEN = 4096
_MAX_SPI_RESPONSE_BYTES = 16 * 1024 * 1024


class SpiSecurityError(ValueError):
    """Raised when an external SPI endpoint violates SSRF or transport security policy."""


def is_unsafe_ip(
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_loopback: bool
) -> bool:
    """Return True if IP is private/link-local/metadata/multicast/CGNAT/loopback (unless opted in)."""
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return is_unsafe_ip(addr.ipv4_mapped, allow_loopback=allow_loopback)
    if addr.is_loopback:
        return not allow_loopback
    if (
        addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_unspecified
        or addr.is_reserved
    ):
        return True
    if isinstance(addr, ipaddress.IPv4Address):
        octets = addr.packed
        if octets[0] == 100 and (octets[1] & 0b1100_0000) == 64:
            return True
    return False


def validate_spi_url(raw_url: str, *, allow_loopback: bool = False) -> str:
    """Validate an external OpenAI-compatible HTTP endpoint fail-closed against SSRF."""
    normalized, _ = _resolve_spi_target(raw_url, allow_loopback=allow_loopback)
    return normalized


def _resolve_spi_target(raw_url: str, *, allow_loopback: bool = False) -> tuple[str, list[str]]:
    """Validate URL scheme/host and resolve concrete allowed IP targets."""
    url = raw_url.strip()
    if not url or len(url) > _MAX_URL_LEN:
        msg = "SPI URL missing or exceeds 4096 bytes"
        raise SpiSecurityError(msg)
    if any(ord(c) < 32 or ord(c) == 127 for c in url):
        msg = "SPI URL contains control characters"
        raise SpiSecurityError(msg)
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        msg = f"Unsupported SPI URL scheme '{parsed.scheme}'"
        raise SpiSecurityError(msg)
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        msg = "SPI URL must not contain userinfo credentials or fragments"
        raise SpiSecurityError(msg)
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        msg = "SPI URL hostname missing"
        raise SpiSecurityError(msg)
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    if (
        host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost")
    ) and not allow_loopback:
        msg = f"Localhost SPI endpoint rejected without loopback opt-in: '{host}'"
        raise SpiSecurityError(msg)

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if is_unsafe_ip(ip_literal, allow_loopback=allow_loopback):
            msg = f"Non-public SPI IP address rejected: {ip_literal}"
            raise SpiSecurityError(msg)
        return url.rstrip("/"), [str(ip_literal)]

    try:
        records = socket.getaddrinfo(host, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
    except OSError as exc:
        msg = f"SPI DNS resolution failed for '{host}': {exc}"
        raise SpiSecurityError(msg) from exc
    if not records:
        msg = f"SPI DNS returned no addresses for '{host}'"
        raise SpiSecurityError(msg)
    resolved_ips: list[str] = []
    for rec in records:
        sockaddr = rec[4]
        if not sockaddr:
            continue
        addr = ipaddress.ip_address(sockaddr[0])
        if is_unsafe_ip(addr, allow_loopback=allow_loopback):
            msg = f"SPI DNS returned forbidden IP '{addr}' for '{host}'"
            raise SpiSecurityError(msg)
        ip_text = str(addr)
        if ip_text not in resolved_ips:
            resolved_ips.append(ip_text)
    if not resolved_ips:
        msg = f"SPI DNS returned no valid addresses for '{host}'"
        raise SpiSecurityError(msg)
    return url.rstrip("/"), resolved_ips


def _build_spi_endpoint(base: str, resource: str) -> str:
    """Append `embeddings` or `rerank` without doubling `/v1`."""
    suffix_full = f"/v1/{resource}"
    if base.endswith(suffix_full):
        return base
    if base.endswith("/v1"):
        return f"{base}/{resource}"
    return f"{base}{suffix_full}"


@dataclass(slots=True)
class SpiConfig:
    """Configuration for optional OpenAI-compatible external embeddings and reranker endpoints."""

    embed_base_url: str | None = None
    rerank_base_url: str | None = None
    embed_model: str = DEFAULT_EMBED_MODEL
    rerank_model: str = DEFAULT_RERANK_MODEL
    embed_api_key: str | None = None
    rerank_api_key: str | None = None
    allow_loopback: bool = False
    timeout_secs: float = 10.0

    @classmethod
    def from_env(cls) -> SpiConfig:
        """Build configuration from standard environment variables."""
        allow_loop = os.getenv("POWER_KNOWLEDGE_ALLOW_LOOPBACK_SPI", "").lower() in {
            "1",
            "true",
            "yes",
        }
        return cls(
            embed_base_url=os.getenv("POWER_EMBED_BASE_URL") or None,
            rerank_base_url=os.getenv("POWER_RERANK_BASE_URL") or None,
            embed_model=os.getenv("POWER_EMBED_MODEL", DEFAULT_EMBED_MODEL),
            rerank_model=os.getenv("POWER_RERANK_MODEL", DEFAULT_RERANK_MODEL),
            embed_api_key=os.getenv("POWER_EMBED_API_KEY") or None,
            rerank_api_key=os.getenv("POWER_RERANK_API_KEY") or None,
            allow_loopback=allow_loop,
        )


class ExternalSpiClient:
    """Async client calling `/v1/embeddings` and `/v1/rerank` over validated HTTP(S)."""

    def __init__(self, config: SpiConfig | None = None) -> None:
        self.config = config or SpiConfig.from_env()

    def _headers(self, api_key: str | None, trace_id: str) -> dict[str, str]:
        hdrs = {"Content-Type": "application/json", "X-Trace-Id": trace_id}
        if api_key:
            hdrs["Authorization"] = f"Bearer {api_key}"
        return hdrs

    @property
    def embeddings_enabled(self) -> bool:
        return bool(self.config.embed_base_url)

    @property
    def rerank_enabled(self) -> bool:
        return bool(self.config.rerank_base_url)

    async def _post_json_bounded(
        self,
        raw_base_url: str,
        resource: str,
        payload: dict[str, Any],
        *,
        api_key: str | None,
        trace_id: str,
    ) -> dict[str, Any]:
        """POST JSON over validated pinned HTTP(S) without env proxy and with streaming 16 MiB cap."""
        base, resolved_ips = _resolve_spi_target(
            raw_base_url, allow_loopback=self.config.allow_loopback
        )
        endpoint = _build_spi_endpoint(base, resource)
        headers = self._headers(api_key, trace_id)
        parsed = urlsplit(endpoint)
        target_url = endpoint
        if parsed.scheme.lower() == "http" and resolved_ips:
            pinned_ip = resolved_ips[0]
            ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
            netloc_pin = f"{ip_host}:{parsed.port}" if parsed.port else ip_host
            headers["Host"] = parsed.netloc
            target_url = parsed._replace(netloc=netloc_pin).geturl()

        async with (
            httpx.AsyncClient(
                trust_env=False,
                timeout=self.config.timeout_secs,
                follow_redirects=False,
            ) as client,
            client.stream("POST", target_url, json=payload, headers=headers) as resp,
        ):
            resp.raise_for_status()
            content_len = resp.headers.get("content-length")
            if (
                content_len is not None
                and content_len.isdigit()
                and int(content_len) > _MAX_SPI_RESPONSE_BYTES
            ):
                msg = f"{resource} response Content-Length exceeded 16 MiB bound"
                raise ValueError(msg)
            buf = bytearray()
            async for chunk in resp.aiter_bytes():
                buf.extend(chunk)
                if len(buf) > _MAX_SPI_RESPONSE_BYTES:
                    msg = f"{resource} response exceeded 16 MiB bound"
                    raise ValueError(msg)
            import json as _json

            parsed_json: dict[str, Any] = _json.loads(bytes(buf).decode("utf-8"))
            return parsed_json

    async def embed_texts(self, texts: list[str], *, trace_id: str) -> list[list[float]]:
        """Compute dense embeddings via external OpenAI-compatible `POST /v1/embeddings`."""
        if not texts or not self.config.embed_base_url:
            return []
        data = await self._post_json_bounded(
            self.config.embed_base_url,
            "embeddings",
            {"model": self.config.embed_model, "input": texts},
            api_key=self.config.embed_api_key,
            trace_id=trace_id,
        )
        items = sorted(data.get("data", []), key=lambda item: int(item.get("index", 0)))
        vectors: list[list[float]] = []
        for item in items:
            raw_vec = item.get("embedding", [])
            vectors.append([float(x) for x in raw_vec])
        return vectors

    async def rerank_documents(
        self, query: str, documents: list[str], *, top_n: int, trace_id: str
    ) -> list[tuple[int, float]]:
        """Rerank candidate snippets via external `POST /v1/rerank`."""
        if not documents or not self.config.rerank_base_url:
            return []
        data = await self._post_json_bounded(
            self.config.rerank_base_url,
            "rerank",
            {
                "model": self.config.rerank_model,
                "query": query,
                "documents": documents,
                "top_n": top_n,
            },
            api_key=self.config.rerank_api_key,
            trace_id=trace_id,
        )
        results = data.get("results", [])
        return [
            (int(item["index"]), float(item["relevance_score"]))
            for item in results
            if "index" in item and "relevance_score" in item
        ]
