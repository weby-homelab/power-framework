"""Optional knowledge substrate sidecar (`power-knowledge`)."""

from __future__ import annotations

from .contracts import (
    BrokerAuditEvent,
    BrokerCapabilityProfile,
    BrokerExecRequest,
    BrokerExecResult,
    KnowledgeAuditParams,
    KnowledgeHealPlanParams,
    KnowledgeHealthParams,
    KnowledgeQueryParams,
    KnowledgeRpcError,
    KnowledgeRpcRequest,
    KnowledgeRpcResponse,
    KnowledgeSyncParams,
    LedgerEventContract,
)
from .indexer import KnowledgeIndexer, SyncReport, compute_content_hash, vault_cache_db_path
from .server import KnowledgeSidecarServer
from .spi import (
    DEFAULT_EMBED_MODEL,
    DEFAULT_RERANK_MODEL,
    ExternalSpiClient,
    SpiConfig,
    SpiSecurityError,
    validate_spi_url,
)
from .vault_ops import (
    READONLY_PROJECTION_BANNER,
    audit_vault,
    generate_readonly_projections,
    plan_or_apply_heal,
)

__all__ = [
    "DEFAULT_EMBED_MODEL",
    "DEFAULT_RERANK_MODEL",
    "READONLY_PROJECTION_BANNER",
    "BrokerAuditEvent",
    "BrokerCapabilityProfile",
    "BrokerExecRequest",
    "BrokerExecResult",
    "ExternalSpiClient",
    "KnowledgeAuditParams",
    "KnowledgeHealPlanParams",
    "KnowledgeHealthParams",
    "KnowledgeIndexer",
    "KnowledgeQueryParams",
    "KnowledgeRpcError",
    "KnowledgeRpcRequest",
    "KnowledgeRpcResponse",
    "KnowledgeSidecarServer",
    "KnowledgeSyncParams",
    "LedgerEventContract",
    "SpiConfig",
    "SpiSecurityError",
    "SyncReport",
    "audit_vault",
    "compute_content_hash",
    "generate_readonly_projections",
    "plan_or_apply_heal",
    "validate_spi_url",
    "vault_cache_db_path",
]
