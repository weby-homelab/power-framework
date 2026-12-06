"""Isolated POWER MCPFS Bridge package (FUSE3 / stdio transport adapter).

Provides an opt-in, fail-closed policy boundary, scoped resource/skill
providers, and unprivileged Linux FUSE3 lifecycle management over pinned
upstream ``openai/mcpfs``.
"""

from __future__ import annotations

MCPFS_SCHEMA_VERSION = "power.mcpfs.v1"
UPSTREAM_MCPFS_REPO = "https://github.com/openai/mcpfs"
UPSTREAM_MCPFS_COMMIT = "48b359f59fb58b7d679594d42dadaa205fd2e62c"
UPSTREAM_MCPFS_LICENSE = "Apache-2.0"
UPSTREAM_CARGO_LOCK_SHA256 = "0c2dbc886cbee31281b3c0535ab842989078244d95a57df720873c5409936741"
UPSTREAM_LICENSE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
UPSTREAM_NOTICE_SHA256 = "b731793585df52868aaa6689156b5830f87ae4b2914cf7b8bc142eea39a8114e"

__all__ = [
    "MCPFS_SCHEMA_VERSION",
    "UPSTREAM_CARGO_LOCK_SHA256",
    "UPSTREAM_LICENSE_SHA256",
    "UPSTREAM_MCPFS_COMMIT",
    "UPSTREAM_MCPFS_LICENSE",
    "UPSTREAM_MCPFS_REPO",
    "UPSTREAM_NOTICE_SHA256",
]
