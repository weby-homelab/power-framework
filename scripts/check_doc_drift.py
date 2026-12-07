#!/usr/bin/env python3
"""POWER 3.0 — Doc-Drift CI Gate (R1, fixes DOC-DRIFT / B9).

Every prior release shipped a README that disagreed with the code: README said
Qwen3 while the code defaulted to Granite; cache/model names drifted; the
"5 modes" claim outlived the code. This gate makes that class of bug fail CI.

It compares the canonical stack, executable CLI/MCP interfaces, release version,
local links, and safe onboarding patterns against the current public documentation.

Usage:
    python scripts/check_doc_drift.py                 # check all
    python scripts/check_doc_drift.py --check interfaces,onboarding,links

Checks:
    embedder  — README must name the canonical dense backend (EMBED_PROVIDER)
    reranker  — README must name the canonical reranker model
    mode      — README must name the canonical search mode
    version   — README must not reference a stale default provider
    retrieval — Architecture/API tables must match the code retrieval registry
    interfaces — CLI/MCP references and counts must match executable source;
      agent skills are validated progressively: the concise SKILL.md body must
      carry the workflow markers and relative links, while the referenced
      files (references/agent-workflow.md, references/runtime-contract.md) carry
      the versioned facts checked against the Rust control-plane sources. Every
      existing global agent skill copy under ~/.agents, ~/.opencode and
      ~/.config/opencode is audited unless POWER_GLOBAL_SKILL_PATH is set.
    skills     — every shipped skill file must agree with the Rust `v3.8.x`
      control plane: no Python-only `power <sub>` invocation without disclosing
      the `power` name collision, no repeated transition interface counts, and
      no reference to a transition Python MCP tool. The Rust catalog and the
      subcommand list are read from crates/power-mcp and crates/power-cli, so a
      crate change without a skill update fails CI.
    onboarding — install/migration guides must use the current safe contract
    clients    — all documented MCP client shapes must use the same stdio/vault contract
    links      — local Markdown targets in canonical docs must exist

Exit code 0 = in sync, 1 = drift detected.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"
README_UA = REPO_ROOT / "README.ua.md"
ARCHITECTURE = REPO_ROOT / "docs" / "architecture.md"
SEARCHER_API = REPO_ROOT / "docs" / "api" / "searcher.md"
RERANKER_API = REPO_ROOT / "docs" / "api" / "reranker.md"
CLI_DOC = REPO_ROOT / "docs" / "cli.md"
MCP_DOC = REPO_ROOT / "docs" / "mcp-server.md"
DOC_INDEX = REPO_ROOT / "docs" / "index.md"
GETTING_STARTED = REPO_ROOT / "docs" / "getting-started.md"
GETTING_STARTED_UA = REPO_ROOT / "docs" / "getting-started.ua.md"
WINDOWS = REPO_ROOT / "docs" / "windows-11-installation.md"
WINDOWS_UA = REPO_ROOT / "docs" / "windows-11-installation.ua.md"
MIGRATION = REPO_ROOT / "docs" / "migration-guide.md"
MIGRATION_UA = REPO_ROOT / "docs" / "migration-guide.ua.md"
HIERARCHICAL = REPO_ROOT / "docs" / "hierarchical-index-migration.md"
HIERARCHICAL_UA = REPO_ROOT / "docs" / "hierarchical-index-migration.ua.md"
INVENTORY_UA = REPO_ROOT / "docs" / "documentation-inventory.ua.md"
SUPPORT_MATRIX = REPO_ROOT / "docs" / "support-matrix.md"
SUPPORT_MATRIX_UA = REPO_ROOT / "docs" / "support-matrix.ua.md"
MCP_CLIENT_ONBOARDING = REPO_ROOT / "docs" / "mcp-client-onboarding.md"
MCP_CLIENT_ONBOARDING_UA = REPO_ROOT / "docs" / "mcp-client-onboarding.ua.md"
AGENT_INSTRUCTIONS = REPO_ROOT / ".agents" / "AGENTS.md"
AGENT_SKILL = REPO_ROOT / "skills" / "power" / "SKILL.md"
WORKSPACE_AGENT_SKILL = REPO_ROOT / ".agents" / "skills" / "power" / "SKILL.md"
HOLISTIC_SKILL = REPO_ROOT / ".agents" / "skills" / "holistic-analysis" / "SKILL.md"
AGENT_SKILL_WORKFLOW = REPO_ROOT / "skills" / "power" / "references" / "agent-workflow.md"
AGENT_SKILL_RUNTIME = REPO_ROOT / "skills" / "power" / "references" / "runtime-contract.md"
CURRENT_DOCUMENTS = {
    "README": README,
    "README.ua": README_UA,
    "Architecture": ARCHITECTURE,
    "Searcher API": SEARCHER_API,
    "Reranker API": RERANKER_API,
    "CLI": CLI_DOC,
    "MCP": MCP_DOC,
    "Docs index": DOC_INDEX,
    "Linux quick start": REPO_ROOT / "docs" / "quick-start-linux.md",
    "Getting Started": GETTING_STARTED,
    "Getting Started UA": GETTING_STARTED_UA,
    "Windows": WINDOWS,
    "Windows UA": WINDOWS_UA,
    "Migration": MIGRATION,
    "Migration UA": MIGRATION_UA,
    "Hierarchical report": HIERARCHICAL,
    "Hierarchical report UA": HIERARCHICAL_UA,
    "Documentation inventory UA": INVENTORY_UA,
    "Support matrix": SUPPORT_MATRIX,
    "Support matrix UA": SUPPORT_MATRIX_UA,
    "Client onboarding": MCP_CLIENT_ONBOARDING,
    "Client onboarding UA": MCP_CLIENT_ONBOARDING_UA,
    "Agent instructions": AGENT_INSTRUCTIONS,
    "Agent skill": AGENT_SKILL,
    "Workspace agent skill": WORKSPACE_AGENT_SKILL,
    "Holistic skill": HOLISTIC_SKILL,
    "Agent skill workflow reference": AGENT_SKILL_WORKFLOW,
    "Agent skill runtime reference": AGENT_SKILL_RUNTIME,
}

# ---------------------------------------------------------------------------
# Rust control-plane contract (`v3.8.x` canonical agent surface)
# ---------------------------------------------------------------------------
# Agent skills describe the Rust `powerd` control plane, not the transition
# Python runtime. The inventory is read from the crate sources so that a crate
# change without a matching skill update fails the gate instead of shipping a
# wrong contract to every agent host.
RUST_MCP_TOOLS_SOURCE = REPO_ROOT / "crates" / "power-mcp" / "src" / "tools.rs"
RUST_CLI_SOURCE = REPO_ROOT / "crates" / "power-cli" / "src" / "main.rs"
SKILL_SCAN_ROOTS = (REPO_ROOT / "skills", REPO_ROOT / ".agents" / "skills")
POWER_SKILL_DIRNAME = "power"

# A skill must explain the binary-name collision without advertising legacy commands.
_COLLISION_MARKERS = ("wheel `power-framework`",)

# Legacy interface counts belong to the Python manifest and the public docs. A
# skill that repeats them re-creates exactly the drift this gate exists to stop.
_FORBIDDEN_SKILL_COUNTS = (
    r"\b(?:19|20|21)\s+(?:Async\s+)?MCP[- ]?tools?\b",
    r"\b(?:19|20|21)\s+MCP[- ]?інструмент",
    r"\ball\s+(?:19|20|21)\s+tools\b",
)

# Canonical provider -> the human-readable token(s) the README MUST contain to
# be considered "in sync". Whichever provider the code declares as default, the
# README must advertise it (and must NOT still advertise a superseded default).
_PROVIDER_ALIASES: dict[str, list[str]] = {
    "bge-m3": ["bge-m3", "BGE-M3"],
    "qwen3": ["Qwen3-Embedding", "Qwen3-0.6B"],
    "fastembed": ["MiniLM", "Granite", "granite"],
    "ollama": ["ollama"],
}

# Superseded defaults that must NOT be described as "default" once we moved on.
_STALE_DEFAULT_MARKERS = {
    "bge-m3": [
        r"[Dd]efault backend .{0,40}Qwen3-Embedding",
        r"[Dd]efault .{0,40}Granite",
        r"default provider is now ``qwen3``",
    ],
}


def _source_without_tests(path: Path) -> str:
    """Return Rust source with inline test modules removed."""
    return path.read_text(encoding="utf-8").split("#[cfg(test)]", 1)[0]


def _pascal_to_delimited(name: str, delimiter: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", delimiter, name).lower()


def _rust_mcp_tools() -> list[str]:
    """Read the canonical MCP tool names from `intent_tool_catalog`."""
    source = _source_without_tests(RUST_MCP_TOOLS_SOURCE)
    variants = re.findall(r"name:\s*McpToolName::([A-Za-z0-9_]+)", source)
    return [_pascal_to_delimited(variant, "_") for variant in variants]


def _rust_cli_commands() -> list[str]:
    """Read the canonical `power` subcommands from the clap `Commands` enum."""
    source = _source_without_tests(RUST_CLI_SOURCE)
    body = re.search(r"enum Commands \{(.*?)^\}", source, re.DOTALL | re.MULTILINE)
    if body is None:
        return []
    variants = re.findall(r"^\s{4}([A-Z][A-Za-z0-9]*)\s*[,{]", body.group(1), re.MULTILINE)
    return [_pascal_to_delimited(variant, "-") for variant in variants]


def _load_rust_contract() -> dict[str, Any]:
    """Load the executable Rust control-plane contract, failing closed."""
    tools = _rust_mcp_tools()
    commands = _rust_cli_commands()
    if not tools or not commands:
        raise SystemExit(
            "cannot read the Rust control-plane contract from "
            f"{RUST_MCP_TOOLS_SOURCE} and {RUST_CLI_SOURCE}"
        )
    if len(tools) != len(set(tools)):
        raise SystemExit("Rust MCP catalog declares duplicate tool names")
    if len(commands) != len(set(commands)):
        raise SystemExit("Rust CLI declares duplicate subcommands")
    expected_tools = {
        "system_health",
        "knowledge_query",
        "ledger_append",
        "ledger_verify",
        "task_transition",
        "broker_exec",
        "vault_audit",
    }
    expected_commands = {"status", "ledger", "exec", "search", "mcp-proxy"}
    if set(tools) != expected_tools or set(commands) != expected_commands:
        raise SystemExit("Rust control-plane inventory differs from the v3.8.x contract")
    return {"mcp_tools": tools, "cli_commands": commands}


def _load_code_facts() -> dict[str, Any]:
    """Load the canonical runtime manifest; this gate only consumes facts."""
    sys.path.insert(0, str(REPO_ROOT / "src"))
    from power_framework.core.capabilities import manifest

    facts = manifest()
    facts["rust_contract"] = _load_rust_contract()
    return facts


def _read_current_documents() -> dict[str, str]:
    """Read the documentation that describes the current executable contract."""
    documents: dict[str, str] = {}
    for label, path in CURRENT_DOCUMENTS.items():
        if not path.exists():
            print(f"::error:: {label} not found at {path}", file=sys.stderr)
            sys.exit(2)
        documents[label] = path.read_text(encoding="utf-8")
    return documents


def check_embedder(readme: str, provider: str) -> list[str]:
    errors: list[str] = []
    aliases = _PROVIDER_ALIASES.get(provider, [provider])
    if not any(a in readme for a in aliases):
        errors.append(
            f"README does not advertise the canonical embedder "
            f"'{provider}' (expected one of {aliases}). "
            f"Update README's search/embedding sections."
        )
    errors.extend(
        f"README still describes a SUPERSEDED default embedder "
        f"(matched /{pat}/) while code default is '{provider}'."
        for pat in _STALE_DEFAULT_MARKERS.get(provider, [])
        if re.search(pat, readme)
    )
    return errors


def check_reranker(readme: str, model: str) -> list[str]:
    # Match on the model's short name (last path segment) to survive org renames.
    short = model.rsplit("/", 1)[-1]
    if short not in readme and model not in readme:
        return [
            f"README does not name the canonical reranker '{model}' "
            f"(short name '{short}'). Update the Cross-Encoder Reranker row."
        ]
    return []


def check_version(readme: str, provider: str) -> list[str]:
    # Guard against the classic "default provider is now qwen3" line lingering
    # after a provider swap.
    errors: list[str] = []
    if provider != "qwen3" and "default provider is now ``qwen3``" in readme:
        errors.append(
            "README/CHANGELOG claims qwen3 is the default provider, but the "
            f"code default is '{provider}'."
        )
    return errors


def check_mode(readme: str, mode: str) -> list[str]:
    # The canonical search mode declared in code (search_vault default) must be
    # advertised in the README, and a stale "5 modes" / old default must not
    # linger. Prevents the classic "mode claim outlived the code" doc-drift.
    if mode not in readme and f"`{mode}`" not in readme:
        return [
            f"README does not name the canonical search mode '{mode}' "
            f"(the code default for search_vault). Update the search section."
        ]
    return []


def check_retrieval_registry(documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Require the generated architecture table to equal the code registry."""
    errors: list[str] = []
    search = facts["search"]
    models = facts["models"]
    architecture = documents["Architecture"]
    expected_header = "| Mode | Candidate sources | Fusion | Reranker | Requires dense index |"
    if expected_header not in architecture:
        errors.append("Architecture is missing the canonical retrieval-registry table header.")
    for spec in search["registry"]:
        mode = spec["mode"]
        sources = " + ".join(spec["candidate_sources"])
        fusion = spec["fusion"] or "—"
        reranker = "yes" if spec["reranker"] else "no"
        dense = "yes" if spec["requires_dense_index"] else "no"
        fusion_cell = f"`{fusion}`" if fusion != "—" else fusion
        expected_row = f"| `{mode}` | `{sources}` | {fusion_cell} | {reranker} | {dense} |"
        if expected_row not in architecture:
            errors.append(
                f"Architecture retrieval row does not match code registry: {expected_row}"
            )
    expected_default = f"The current default is `{search['default_mode']}`"
    if expected_default not in architecture:
        errors.append(f"Architecture does not declare the code default `{search['default_mode']}`.")
    for key, label in (
        ("embedding_model", "embedding"),
        ("reranker_model", "reranker"),
    ):
        if models[key] not in architecture:
            errors.append(
                f"Architecture does not name the pinned canonical {label} model `{models[key]}`."
            )

    searcher_api = documents["Searcher API"]
    if f"The current default is `{search['default_mode']}`, not `reranked`." not in searcher_api:
        errors.append(
            "Searcher API does not declare the current semantic default and reranked opt-in."
        )

    stale_claims = {
        "README": (
            "canonical Jina v2 reranker remains the fallback",
            "**`jina-reranker-v2-base-multilingual`** (default)",
            "scopes candidates to the domain path",
        ),
        "README.ua": (
            "канонічний Jina v2 реранкер залишається fallback",
            "**`jina-reranker-v2-base-multilingual`** (за замовчуванням)",
            "обмежує кандидатів його шляхом",
        ),
        "Architecture": ("Jina v2 multilingual default",),
        "Searcher API": (
            "`reranked` (canonical, default",
            "Jina v2 cross-encoder rerank",
            "`semantic` (alias of `vector`)",
        ),
    }
    for label, claims in stale_claims.items():
        errors.extend(
            f"{label} contains a superseded retrieval/model claim: {claim!r}."
            for claim in claims
            if claim in documents[label]
        )

    historical_token_claims = {
        "README": ("~75% token savings", "75% to 94%"),
        "README.ua": ("~75% економії токенів", "на 75-94%"),
    }
    for label, claims in historical_token_claims.items():
        errors.extend(
            f"{label} contains an unscoped historical token-saving claim: {claim!r}."
            for claim in claims
            if claim in documents[label]
        )
    return errors


def check_interfaces(documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Require public interface inventories to match executable source exactly."""
    errors: list[str] = []
    interfaces = facts["interfaces"]
    cli_commands = interfaces["cli_commands"]
    mcp_tools = interfaces["mcp_tools"]
    mcp_contracts = interfaces["mcp_tool_contracts"]
    if len(cli_commands) != len(set(cli_commands)):
        errors.append("CLI source contains duplicate top-level command declarations.")
    if len(mcp_tools) != len(set(mcp_tools)):
        errors.append("MCP source contains duplicate tool declarations.")
    contract_names = [contract.get("name") for contract in mcp_contracts]
    if contract_names != mcp_tools:
        errors.append("MCP capability contracts do not match the executable tool inventory.")
    for contract in mcp_contracts:
        name = contract.get("name", "<unknown>")
        annotations = contract.get("annotations", {})
        risk = contract.get("risk", {})
        errors.extend(
            f"MCP tool `{name}` is missing boolean annotation `{field}`."
            for field in (
                "readOnlyHint",
                "destructiveHint",
                "idempotentHint",
                "openWorldHint",
            )
            if not isinstance(annotations.get(field), bool)
        )
        errors.extend(
            f"MCP tool `{name}` is missing risk field `{field}`."
            for field in ("local_only", "egress", "approval")
            if field not in risk
        )

    errors.extend(
        f"CLI reference is missing executable command `power {command}`."
        for command in cli_commands
        if f"### `{command}`" not in documents["CLI"]
    )
    errors.extend(
        f"MCP reference is missing executable tool `{tool}`."
        for tool in mcp_tools
        if f"`{tool}`" not in documents["MCP"]
    )

    for label in ("README", "README.ua", "Docs index", "Architecture"):
        cli_count = re.search(rf"(?:all )?{len(cli_commands)} .*commands", documents[label], re.I)
        cli_count = cli_count or f"{len(cli_commands)} команд" in documents[label]
        if not cli_count:
            errors.append(f"{label} does not declare all {len(cli_commands)} CLI commands.")
        mcp_count = re.search(rf"{len(mcp_tools)}(?:[- ]+)?(?:MCP )?tools?", documents[label], re.I)
        mcp_count = mcp_count or f"{len(mcp_tools)} інструмент" in documents[label]
        if not mcp_count:
            errors.append(f"{label} does not declare all {len(mcp_tools)} MCP tools.")
        numeric_mcp_claims = re.findall(
            r"\b(\d+)(?:[- ]+)?(?:Async )?MCP tools?\b", documents[label], re.I
        )
        numeric_mcp_claims.extend(
            re.findall(r"\b(\d+)\s+MCP[- ]?інструмент(?:ів)?", documents[label], re.I)
        )
        numeric_mcp_claims.extend(
            re.findall(r"\b(\d+)\s+інструмент(?:ів)?", documents[label], re.I)
        )
        errors.extend(
            f"{label} contains stale MCP tools count `{claim}`; expected `{len(mcp_tools)}`."
            for claim in numeric_mcp_claims
            if int(claim) != len(mcp_tools)
        )
    for label in ("Getting Started", "Getting Started UA"):
        mcp_count = re.search(rf"{len(mcp_tools)}(?:[- ]+)?(?:MCP )?tools?", documents[label], re.I)
        mcp_count = mcp_count or f"{len(mcp_tools)} інструмент" in documents[label]
        if not mcp_count:
            errors.append(f"{label} does not declare all {len(mcp_tools)} MCP tools.")
    mcp_count = re.search(rf"{len(mcp_tools)} .*tools", documents["MCP"], re.I)
    if not mcp_count:
        errors.append(f"MCP does not declare all {len(mcp_tools)} MCP tools.")
    inventory = documents["Documentation inventory UA"]
    if not re.search(rf"\| `docs/cli\.md` \|.*\| {len(cli_commands)} команд \|", inventory):
        errors.append("Documentation inventory UA does not declare the current CLI count.")
    if not re.search(
        rf"\| `docs/mcp-server\.md` \|.*\| {len(mcp_tools)} інструментів \|",
        inventory,
    ):
        errors.append("Documentation inventory UA does not declare the current MCP count.")
    expected_inventory_history = (
        f"- Старий MCP-інвентар замінено на фактичні `{len(mcp_tools)}` інструментів; "
        f"CLI\n  задокументовано як `{len(cli_commands)}` top-level команд."
    )
    if expected_inventory_history not in inventory:
        errors.append("Documentation inventory UA contains a stale historical interface count.")
    holistic = documents["Holistic skill"]
    rust_mcp_tools = facts["rust_contract"]["mcp_tools"]
    if f"exactly the {len(rust_mcp_tools)} canonical tools" not in holistic:
        errors.append(
            f"Holistic skill does not declare all {len(rust_mcp_tools)} canonical Rust MCP tools."
        )
    errors.extend(
        f"Holistic skill contains a stale MCP tools count `{claim}`; expected "
        f"`{len(rust_mcp_tools)}`."
        for claim in re.findall(
            r"(?:all|exactly the) (\d+) (?:canonical )?(?:MCP )?tools", holistic
        )
        if int(claim) != len(rust_mcp_tools)
    )
    if f"{len(mcp_tools)} tools" not in documents["Agent instructions"]:
        errors.append(f"Agent instructions do not declare `{len(mcp_tools)} tools`.")

    # Progressive agent skills: the concise body plus referenced files are
    # validated against the manifest for every repository copy.
    for label, skill_path in (
        ("Agent skill", AGENT_SKILL),
        ("Workspace agent skill", WORKSPACE_AGENT_SKILL),
    ):
        errors.extend(_check_skill_copy(label, skill_path, facts))
    if documents["Agent skill"] != documents["Workspace agent skill"]:
        errors.append("Workspace agent skill is not byte-identical to the repository Agent skill.")

    # Every existing global OpenCode skill copy is audited; a single explicit
    # POWER_GLOBAL_SKILL_PATH overrides the ~/.opencode / ~/.config discovery.
    canonical_root = AGENT_SKILL.parent
    for root in _discover_global_skill_roots():
        errors.extend(
            _check_skill_copy(f"Global OpenCode skill ({root})", root / "SKILL.md", facts)
        )
        for relative in (
            "SKILL.md",
            "references/agent-workflow.md",
            "references/runtime-contract.md",
        ):
            global_file = root / relative
            if not global_file.is_file():
                errors.append(
                    f"Global OpenCode skill is missing `{relative}` relative to the repository skill."
                )
            elif global_file.read_text(encoding="utf-8") != (canonical_root / relative).read_text(
                encoding="utf-8"
            ):
                errors.append(
                    f"Global OpenCode skill is not byte-identical to the repository `{relative}`."
                )
    return errors


# Workflow markers the concise progressive skill body and its referenced
# workflow file must carry. These are the Rust `v3.8.x` control-plane markers;
# the transition Python CLI is deliberately not part of the canonical contract.
_WORKFLOW_MARKERS: tuple[tuple[str, str, str], ...] = (
    (
        r"discover\s*→\s*inspect\s*→\s*retrieve\s*→\s*propose\s*→\s*apply\s*→\s*verify\s*→\s*handoff",
        "complete agent workflow",
        "discover → inspect → retrieve → propose → apply → verify → handoff",
    ),
    (r"power status\b", "status discovery", "power status"),
    (r"power\b[^\n]*\bmcp-proxy\b", "stdio MCP proxy transport", "power mcp-proxy"),
    (r"`system_health`", "system_health tool", "system_health"),
    (r"`knowledge_query`", "knowledge_query tool", "knowledge_query"),
    (r"`vault_audit`", "vault_audit tool", "vault_audit"),
    (r"`ledger_verify`", "ledger_verify tool", "ledger_verify"),
    (r"untrusted\s+content", "untrusted-content warning", "untrusted content"),
)

# Progressive-disclosure references a skill body must link to (relative links).
_SKILL_REFERENCE_LINKS = (
    "references/agent-workflow.md",
    "references/runtime-contract.md",
)

# Referenced fact files that carry the executable contract, validated against
# the Rust control-plane sources instead of being repeated inline.
_RUNTIME_CONTRACT_MARKERS = (
    "power mcp-proxy",
    "power ledger",
    "power exec",
    "power search",
    "--socket",
    "POWERD_SOCKET",
    "XDG_RUNTIME_DIR",
)

# Forbidden patterns that would leak a foreign environment into a portable skill.
_FORBIDDEN_SKILL_PATTERNS: dict[str, str] = {
    r"/root/": "absolute path from a foreign machine",
    r"POWER_VAULT_PATH": "legacy MCP vault variable",
    r"(?<![\w-])power-mcp(?![\w-])": "legacy MCP executable",
}


def _discover_global_skill_roots() -> list[Path]:
    """Locate global agent skill copies to audit.

    When `POWER_GLOBAL_SKILL_PATH` is explicitly set it is the only audited
    location. Otherwise every existing global skills directory is checked:
    `~/.agents/skills/power`, `~/.opencode/skills/power` and
    `~/.config/opencode/skills/power`.
    """
    explicit = os.getenv("POWER_GLOBAL_SKILL_PATH")
    if explicit:
        configured = Path(explicit).expanduser()
        root = (
            configured.parent
            if configured.is_file() or configured.name == "SKILL.md"
            else configured
        )
        return [root] if root.is_dir() else []
    home = Path.home()
    return [
        root
        for root in (
            home / ".agents" / "skills" / "power",
            home / ".opencode" / "skills" / "power",
            home / ".config" / "opencode" / "skills" / "power",
        )
        if root.is_dir()
    ]


def _iter_skill_files() -> list[Path]:
    """Every Markdown skill file shipped in this repository."""
    files: list[Path] = []
    for root in SKILL_SCAN_ROOTS:
        if root.is_dir():
            files.extend(sorted(root.rglob("*.md")))
    return files


def _legacy_subcommand_pattern(facts: dict[str, Any]) -> re.Pattern[str]:
    """Match `power <sub>` for Python-only subcommands shadowed by the Rust binary."""
    rust = set(facts["rust_contract"]["cli_commands"])
    legacy = sorted(
        command for command in facts["interfaces"]["cli_commands"] if command not in rust
    )
    if not legacy:
        return re.compile(r"(?!x)x")
    alternatives = "|".join(re.escape(command) for command in legacy)
    return re.compile(rf"(?<![\w/.-])power\s+(?:{alternatives})\b")


def _split_shell_tokens_linear(tail: str) -> list[str]:
    """Split a command tail on spaces/tabs while respecting single/double quotes linearly."""
    tokens: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for ch in tail:
        if quote is not None:
            if ch == quote:
                quote = None
            else:
                current.append(ch)
            continue
        if ch in {"'", '"'}:
            quote = ch
        elif ch in {" ", "\t"}:
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


def _extract_rust_cli_subcommands(text: str) -> list[str]:
    """Extract candidate `power` subcommands in linear time without nested regex quantifiers."""
    subcommands: list[str] = []
    for match in re.finditer(
        r"(?:`|(?i:\brun[ \t]+)|^[ \t]*)power[ \t]+([^\n`]+)", text, re.MULTILINE
    ):
        tokens = _split_shell_tokens_linear(match.group(1))
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "--json":
                idx += 1
                continue
            if tok in {"--socket", "--trace-id"}:
                idx += 2
                continue
            if tok.startswith(("--socket=", "--trace-id=")):
                idx += 1
                continue
            cmd_match = re.match(r"^([a-z][a-z0-9-]*)(?:[.,;:!?)]*)$", tok)
            if cmd_match:
                subcommands.append(cmd_match.group(1))
            break
    return subcommands


def check_skill_drift(_documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Fail closed when any shipped skill disagrees with the Rust control plane.

    This is the gate that was missing in `v3.8.0`: the skills still described the
    transition Python runtime, so agents issued `power doctor` against a Rust
    binary that shadows the name and got `unrecognized subcommand`.
    """
    errors: list[str] = []
    if not SKILL_SCAN_ROOTS:
        errors.append("No skill scan roots are configured.")
    errors.extend(
        f"Skill scan root is missing or not a directory: {root}"
        for root in SKILL_SCAN_ROOTS
        if not root.is_dir()
    )
    rust = facts["rust_contract"]
    legacy_pattern = _legacy_subcommand_pattern(facts)
    rust_tools = set(rust["mcp_tools"])
    legacy_tools = [tool for tool in facts["interfaces"]["mcp_tools"] if tool not in rust_tools]
    for path in _iter_skill_files():
        label = path.relative_to(REPO_ROOT, walk_up=True).as_posix()
        text = path.read_text(encoding="utf-8")
        errors.extend(
            f"{label} contains a forbidden {description}."
            for pattern, description in _FORBIDDEN_SKILL_PATTERNS.items()
            if re.search(pattern, text)
        )
        errors.extend(
            f"{label} repeats the transition Python interface count `{match.group(0)}`; "
            f"the canonical Rust contract declares {len(rust['mcp_tools'])} MCP tools."
            for pattern in _FORBIDDEN_SKILL_COUNTS
            for match in [re.search(pattern, text, re.IGNORECASE)]
            if match is not None
        )
        if legacy_pattern.search(text):
            errors.append(
                f"{label} invokes a Python-only `power` subcommand; "
                "skills must describe only the Rust control-plane CLI."
            )
        errors.extend(
            f"{label} invokes unknown Rust CLI subcommand `{command}`."
            for command in _extract_rust_cli_subcommands(text)
            if command not in rust["cli_commands"]
        )
        errors.extend(
            f"{label} references unknown MCP tool `{tool}`."
            for tool in re.findall(r"\bMCP\s+tool\s+`([a-z][a-z0-9_]*)`", text, re.I)
            if tool not in rust_tools
        )
        errors.extend(
            f"{label} references the transition Python MCP tool `{tool}`; the canonical "
            "surface is the Rust catalog."
            for tool in legacy_tools
            if re.search(rf"`{re.escape(tool)}`", text)
        )
    for root in SKILL_SCAN_ROOTS:
        candidate = root / POWER_SKILL_DIRNAME
        if not candidate.is_dir():
            continue
        runtime = candidate / "references" / "runtime-contract.md"
        if not runtime.is_file():
            errors.append(f"{candidate} is missing `references/runtime-contract.md`.")
            continue
        text = runtime.read_text(encoding="utf-8")
        label = runtime.relative_to(REPO_ROOT, walk_up=True).as_posix()
        errors.extend(
            f"{label} is missing canonical Rust MCP tool `{tool}`."
            for tool in rust["mcp_tools"]
            if f"`{tool}`" not in text
        )
        errors.extend(
            f"{label} is missing canonical Rust subcommand `power {command}`."
            for command in rust["cli_commands"]
            if f"`power {command}" not in text
        )
    return errors


def _check_skill_body(label: str, body: str, facts: dict[str, Any]) -> list[str]:
    """Check the concise progressive skill body against the manifest."""
    errors: list[str] = []
    prefix = f"{label}"
    if not re.search(rf"^version:\s*{re.escape(facts['version'])}\s*$", body, re.M):
        errors.append(f"{prefix} frontmatter does not declare version {facts['version']}.")
    for pattern, description, marker in _WORKFLOW_MARKERS:
        if not re.search(pattern, body, re.DOTALL):
            errors.append(f"{prefix} is missing the current {description} marker `{marker}`.")
    errors.extend(
        f"{prefix} does not link to the progressive-disclosure reference `{reference}`."
        for reference in _SKILL_REFERENCE_LINKS
        if f"]({reference})" not in body
    )
    for pattern, description in _FORBIDDEN_SKILL_PATTERNS.items():
        if re.search(pattern, body):
            errors.append(f"{prefix} contains a forbidden {description}.")
    required_fields = ("type", "title", "description", "timestamp")
    if not all(f"`{field}`" in body for field in required_fields):
        errors.append(
            f"{prefix} does not declare the executable OKF required fields: "
            + ", ".join(required_fields)
            + "."
        )
    return errors


def _check_reference_file(label: str, reference: Path, facts: dict[str, Any]) -> list[str]:
    """Validate a referenced fact file against the executable capability manifest."""
    errors: list[str] = []
    prefix = f"{label} references/{reference.name}"
    text = reference.read_text(encoding="utf-8")
    for pattern, description in _FORBIDDEN_SKILL_PATTERNS.items():
        if re.search(pattern, text):
            errors.append(f"{prefix} contains a forbidden {description}.")
    if reference.name == "runtime-contract.md":
        version = facts["version"]
        rust = facts["rust_contract"]
        cli_commands = rust["cli_commands"]
        mcp_tools = rust["mcp_tools"]
        if version not in text:
            errors.append(f"{prefix} does not declare runtime version {version}.")
        errors.extend(
            f"{prefix} is missing executable CLI command `power {command}`."
            for command in cli_commands
            if f"`power {command}" not in text
        )
        errors.extend(
            f"{prefix} is missing executable MCP tool `{tool}`."
            for tool in mcp_tools
            if f"`{tool}`" not in text
        )
        if not re.search(rf"(?:all )?{len(cli_commands)} .*commands", text, re.I):
            errors.append(f"{prefix} does not declare all {len(cli_commands)} CLI commands.")
        if not re.search(rf"{len(mcp_tools)}(?:[- ]+)?(?:MCP )?tools?", text, re.I):
            errors.append(f"{prefix} does not declare all {len(mcp_tools)} MCP tools.")
        errors.extend(
            f"{prefix} is missing the executable control-plane contract marker `{marker}`."
            for marker in _RUNTIME_CONTRACT_MARKERS
            if marker not in text
        )
        if not any(marker in text for marker in _COLLISION_MARKERS):
            errors.append(
                f"{prefix} does not disclose the `power` name collision between the "
                f"Rust archive and the wheel (expected one of {list(_COLLISION_MARKERS)})."
            )
    elif reference.name == "agent-workflow.md":
        for pattern, description, marker in _WORKFLOW_MARKERS:
            if not re.search(pattern, text, re.DOTALL):
                errors.append(f"{prefix} is missing the {description} marker `{marker}`.")
        errors.extend(
            f"{prefix} is missing the workflow marker `{marker}`."
            for marker in ("OKF", "index.md", "log.md", "GPG")
            if marker not in text
        )
        required_fields = ("type", "title", "description", "timestamp")
        errors.extend(
            f"{prefix} does not declare the executable OKF required fields: "
            + ", ".join(required_fields)
            + "."
            for field in required_fields
            if f"`{field}`" not in text
        )
        if re.search(r"`type`\s*[—-]\s*[^\n]*єдине обов'язкове поле", text):
            errors.append(f"{prefix} contains the stale type-only OKF requirement claim.")
    return errors


def _check_skill_copy(label: str, skill_path: Path, facts: dict[str, Any]) -> list[str]:
    """Validate one self-contained skill copy: progressive SKILL.md + references/.

    The skill body is concise and progressive: it links to `references/` files
    instead of enumerating the full runtime inventory inline. Those referenced
    files are validated against the executable capability manifest.
    """
    errors: list[str] = []
    if not skill_path.is_file():
        errors.append(f"{label} is missing SKILL.md at {skill_path}.")
        return errors
    body = skill_path.read_text(encoding="utf-8")
    errors.extend(_check_skill_body(label, body, facts))
    root = skill_path.parent
    for name in _SKILL_REFERENCE_LINKS:
        reference = root / "references" / Path(name).name
        if not reference.is_file():
            errors.append(f"{label} is missing referenced file `{name}`.")
            continue
        errors.extend(_check_reference_file(label, reference, facts))
    return errors


def check_onboarding(documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Reject stale, moving, or unsafe setup and migration recipes."""
    errors: list[str] = []
    onboarding_labels = (
        "README",
        "README.ua",
        "Linux quick start",
        "Getting Started",
        "Getting Started UA",
        "Windows",
        "Windows UA",
        "Migration",
        "Migration UA",
    )
    combined = "\n".join(documents[label] for label in onboarding_labels)
    version = facts["version"]
    if f"power_framework-{version}-py3-none-any.whl" not in combined:
        errors.append(f"Onboarding docs do not pin the release wheel for version {version}.")

    forbidden = {
        r"git reset --hard": "destructive reset recipe",
        r"pip[^\n]*--break-system-packages": "system-package bypass",
        r"%USERPROFILE%": "cmd.exe variable used in PowerShell",
        r'"command"\s*:\s*"py"': "unscoped MCP Python launcher",
        r"POWER_VAULT_PATH": "legacy MCP vault variable",
        r"git\+https://github\.com/[^\s'\"]+\.git(?:@main)?(?=[\s'\"]|$)": (
            "moving Git installation target"
        ),
    }
    for label in onboarding_labels:
        for pattern, description in forbidden.items():
            if re.search(pattern, documents[label], flags=re.IGNORECASE):
                errors.append(f"{label} contains a forbidden {description}.")

    if "(docs/quick-start-linux.md)" not in documents["README"]:
        errors.append("README is missing the link to the Linux quick start.")
    for label in ("Linux quick start", "README.ua", "Getting Started", "Getting Started UA"):
        document = documents[label]
        errors.extend(
            f"{label} is missing the release installation marker `{marker}`."
            for marker in ("power-native-requirements.txt", "--require-hashes", "--no-deps")
            if marker not in document
        )

    for label in ("Windows", "Windows UA"):
        windows_doc = documents[label]
        errors.extend(
            f"{label} is missing required acceptance marker `{marker}`."
            for marker in ("Windows 11 25H2", "26200", "POWER_VAULT_DIR", "--fts-only")
            if marker not in windows_doc
        )
    for label in ("Migration", "Migration UA"):
        migration_doc = documents[label]
        errors.extend(
            f"{label} is missing migration gate `{marker}`."
            for marker in ("SHA-256", "--strict", "rollback")
            if marker.lower() not in migration_doc.lower()
        )
    errors.extend(check_migration_guide(documents, facts))
    return errors


def check_client_onboarding(documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Keep every client example on the same direct stdio/vault contract."""
    errors: list[str] = []
    labels = ("Client onboarding", "Client onboarding UA")
    required_markers = (
        "power-client-config:claude-desktop",
        "power-client-config:gemini-cli",
        "power-client-config:codex",
        "power-client-config:opencode",
        "POWER_VAULT_DIR",
        "power_framework.mcp",
        "get_memory_context",
        "propose_memory_change",
        "apply_memory_change",
        "approved=true",
    )
    forbidden = {
        r"POWER_VAULT_PATH": "legacy vault variable",
        r"\.agents/mcp_servers/power_server\.py": "repository-specific MCP wrapper",
        r"/root/geminicli": "foreign absolute workspace path",
    }
    for label in labels:
        text = documents[label]
        errors.extend(
            f"{label} is missing client onboarding marker `{marker}`."
            for marker in required_markers
            if marker not in text
        )
        if f"{len(facts['interfaces']['mcp_tools'])} tools" not in text:
            errors.append(
                f"{label} does not declare the current MCP tool count "
                f"({len(facts['interfaces']['mcp_tools'])})."
            )
        for pattern, description in forbidden.items():
            if re.search(pattern, text, flags=re.IGNORECASE):
                errors.append(f"{label} contains a forbidden {description}.")
    return errors


def check_migration_guide(documents: dict[str, str], facts: dict[str, Any]) -> list[str]:
    """Keep the migration guide's versioned safety claims executable and current."""
    errors: list[str] = []
    version = facts["version"]
    mcp_count = len(facts["interfaces"]["mcp_tools"])
    default_mode = facts["search"]["default_mode"]
    required_markers = {
        "Migration": (
            f"v{version}",
            f"{mcp_count} MCP tools",
            f"default search mode is `{default_mode}`",
            "power doctor DESTINATION",
            "--json",
            "--policy quarantine",
            "x-status",
            "x-related",
            "does not promise a complete rewrite",
            "not wikilinks",
        ),
        "Migration UA": (
            f"v{version}",
            f"{mcp_count} MCP tools",
            f"режим пошуку за замовчуванням — `{default_mode}`",
            "power doctor DESTINATION",
            "--json",
            "--policy quarantine",
            "x-status",
            "x-related",
            "не гарантує повний rewrite",
            "але не ремонтує wikilinks",
        ),
    }
    for label, markers in required_markers.items():
        document = documents[label]
        errors.extend(
            f"{label} is missing versioned executable migration fact `{marker}`."
            for marker in markers
            if marker not in document
        )

    stale_claims = {
        r"\b(?:12|17) MCP tools?\b": "stale MCP tool count",
        r"\b(?:12|17) MCP[- ]інструмент": "stale MCP tool count",
        r"reranked.{0,40}(?:canonical|default|канонічн|за замовчуванням)": (
            "reranked presented as the default"
        ),
        r"\.power_search\.db": "hard-coded legacy database path",
        r"HF_HUB_DISABLE_SYMLINKS": "obsolete manual symlink workaround",
        r"(?:3-6|3\u20136)\s*KB": "unbounded catalog-size promise",
        r"(?:2-3|2\u20133)\s*GB": "unverified VRAM promise",
    }
    for label in ("Migration", "Migration UA"):
        document = documents[label]
        errors.extend(
            f"{label} contains {description} (matched /{pattern}/)."
            for pattern, description in stale_claims.items()
            if re.search(pattern, document, flags=re.IGNORECASE)
        )
    return errors


def _markdown_targets(text: str) -> list[str]:
    """Extract link/image destinations after removing fenced examples."""
    without_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    without_code = re.sub(r"`[^`\n]+`", "", without_fences)
    return re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", without_code)


def check_links(documents: dict[str, str], _facts: dict[str, Any]) -> list[str]:
    """Require every repository-local Markdown destination to resolve."""
    errors: list[str] = []
    for label, text in documents.items():
        source = CURRENT_DOCUMENTS[label]
        for raw_target in _markdown_targets(text):
            target = raw_target.strip().strip("<>").split(maxsplit=1)[0]
            if not target or target.startswith(("#", "http://", "https://", "mailto:")):
                continue
            path_part = unquote(target.split("#", 1)[0].split("?", 1)[0])
            resolved = (source.parent / path_part).resolve()
            if not resolved.exists():
                errors.append(f"{label} has a missing local link `{target}`.")
    return errors


CHECKS = {
    "embedder": lambda r, f: check_embedder(r, f["models"]["embedder"]),
    "reranker": lambda r, f: check_reranker(r, f["models"]["reranker"]),
    "mode": lambda r, f: check_mode(r, f["search"]["default_mode"]),
    "version": lambda r, f: check_version(r, f["models"]["embedder"]),
    "retrieval": check_retrieval_registry,
    "interfaces": check_interfaces,
    "skills": check_skill_drift,
    "onboarding": check_onboarding,
    "clients": check_client_onboarding,
    "links": check_links,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="POWER doc-drift gate")
    parser.add_argument(
        "--check",
        default=(
            "embedder,reranker,mode,version,retrieval,interfaces,skills,onboarding,clients,links"
        ),
        help="comma-separated checks to run (default: all)",
    )
    args = parser.parse_args()
    requested = [c.strip() for c in args.check.split(",") if c.strip()]
    invalid = sorted(set(requested) - CHECKS.keys())
    if not requested:
        parser.error("at least one check must be selected")
    if invalid:
        parser.error(f"unknown checks: {', '.join(invalid)}")

    facts = _load_code_facts()
    documents = _read_current_documents()
    readme = documents["README"]

    all_errors: list[str] = []
    for name in requested:
        fn = CHECKS[name]
        if name in {"retrieval", "interfaces", "skills", "onboarding", "clients", "links"}:
            all_errors.extend(fn(documents, facts))
        else:
            all_errors.extend(fn(readme, facts))

    if all_errors:
        print("Doc-drift detected:\n", file=sys.stderr)
        for e in all_errors:
            print(f"  - {e}", file=sys.stderr)
        print(
            f"\nCode facts: embedder={facts['models']['embedder']!r} "
            f"reranker={facts['models']['reranker']!r} "
            f"mode={facts['search']['default_mode']!r}",
            file=sys.stderr,
        )
        return 1

    print(
        f"Doc-drift check passed: current public docs match code "
        f"(embedder={facts['models']['embedder']}, "
        f"reranker={facts['models']['reranker'].rsplit('/', 1)[-1]}, "
        f"mode={facts['search']['default_mode']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
