"""SurrealDB repository, SSRF URL guard, template catalog & state machine for R41-F19."""

from __future__ import annotations

import ipaddress
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from ux.onboarding.zero_friction_importer_interactive_templates_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

ONBOARDING_STAGES: tuple[str, ...] = (
    "welcome",
    "source_imported",
    "template_applied",
    "completed",
)
STAGE_ORDER: dict[str, int] = {
    stage: idx for idx, stage in enumerate(ONBOARDING_STAGES)
}

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "local",
        "internal",
        "metadata.google.internal",
    }
)
_BLOCKED_SUFFIXES: tuple[str, ...] = (".localhost", ".local", ".internal")

INTERACTIVE_TEMPLATE_CATALOG: dict[str, dict[str, Any]] = {
    "academic_lit_review": {
        "template_id": "academic_lit_review",
        "title": "Academic Literature Review",
        "description": "Structured synthesis matrix for peer-reviewed papers, citations, and research gaps.",
        "sections": [
            "Research Question",
            "Source Corpus",
            "Methodology Matrix",
            "Citation Graph",
            "Open Gaps",
        ],
        "recommended_source_types": ["zotero_bib", "pdf_bundle", "url_feed"],
        "estimated_setup_seconds": 45,
    },
    "legal_vdr_diligence": {
        "template_id": "legal_vdr_diligence",
        "title": "Legal VDR Due Diligence",
        "description": "Clause-level contract triage, risk register, and red-flag evidence tracker.",
        "sections": [
            "Deal Scope",
            "Document Index",
            "Clause & Obligation Matrix",
            "Risk Register",
            "Sign-Off Checklist",
        ],
        "recommended_source_types": ["pdf_bundle", "markdown"],
        "estimated_setup_seconds": 60,
    },
    "market_strategy_brief": {
        "template_id": "market_strategy_brief",
        "title": "Market Strategy Brief",
        "description": "Competitive intelligence, TAM/SAM sizing, and executive positioning canvas.",
        "sections": [
            "Executive Thesis",
            "Market Sizing",
            "Competitor Landscape",
            "Customer Signals",
            "Go-To-Market Bets",
        ],
        "recommended_source_types": ["notion_export", "url_feed", "pdf_bundle"],
        "estimated_setup_seconds": 40,
    },
    "technical_architecture_rfc": {
        "template_id": "technical_architecture_rfc",
        "title": "Technical Architecture RFC",
        "description": "System design proposal with constraints, trade-offs, and rollout milestones.",
        "sections": [
            "Context & Goals",
            "System Topology",
            "Data & Security Model",
            "Trade-Off Analysis",
            "Rollout Plan",
        ],
        "recommended_source_types": ["markdown", "notion_export"],
        "estimated_setup_seconds": 35,
    },
    "podcast_research_pack": {
        "template_id": "podcast_research_pack",
        "title": "Podcast Research Pack",
        "description": "Episode briefing kit with guest dossiers, story arcs, and fact-checked prompts.",
        "sections": [
            "Episode Angle",
            "Guest Dossier",
            "Key Source Clips",
            "Interview Questions",
            "Show Notes Outline",
        ],
        "recommended_source_types": ["url_feed", "markdown", "notion_export"],
        "estimated_setup_seconds": 30,
    },
}


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        mapped = ip.ipv4_mapped
        return (
            mapped.is_private
            or mapped.is_loopback
            or mapped.is_link_local
            or mapped.is_reserved
            or mapped.is_multicast
            or mapped.is_unspecified
        )
    return False


def validate_import_source_url(url: Optional[str]) -> Optional[str]:
    """Validate optional import_source_url against SSRF rules.

    Blocks non-http/https schemes, localhost, `.local`/`.internal` domains, and
    private/loopback/link-local/reserved/multicast/unspecified IP literals.
    """
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        raise InvalidInputError("import_source_url cannot be empty.")
    if len(cleaned) > 2048:
        raise InvalidInputError(
            "import_source_url exceeds maximum length of 2048 characters."
        )

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidInputError(
            f"Unsupported import URL scheme '{parsed.scheme}'; only http and https are allowed."
        )

    raw_host = parsed.hostname
    if not raw_host:
        raise InvalidInputError("import_source_url must include a valid hostname.")

    host = raw_host.lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise InvalidInputError(
            f"Import source host '{raw_host}' is blocked by SSRF policy."
        )

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None and _is_blocked_ip(ip_obj):
        raise InvalidInputError(f"Import source IP '{host}' is blocked by SSRF policy.")

    return cleaned


def validate_stage_transition(current_stage: str, target_stage: str) -> str:
    """Enforce monotonic progressive-disclosure onboarding transitions."""
    if current_stage not in STAGE_ORDER:
        raise InvalidInputError(f"Unknown current onboarding stage '{current_stage}'.")
    if target_stage not in STAGE_ORDER:
        raise InvalidInputError(f"Unknown target onboarding stage '{target_stage}'.")
    if STAGE_ORDER[target_stage] < STAGE_ORDER[current_stage]:
        raise InvalidInputError(
            f"Cannot regress onboarding stage from '{current_stage}' to '{target_stage}'."
        )
    return target_stage


def next_stage_for(stage: str) -> Optional[str]:
    """Return the next stage in the progressive-disclosure onboarding flow, if any."""
    idx = STAGE_ORDER.get(stage)
    if idx is None or idx + 1 >= len(ONBOARDING_STAGES):
        return None
    return ONBOARDING_STAGES[idx + 1]


def compute_progress_pct(stage: str) -> float:
    """Compute completion percentage for an onboarding stage."""
    idx = STAGE_ORDER.get(stage, 0)
    return round(((idx + 1) / float(len(ONBOARDING_STAGES))) * 100.0, 2)


def get_template_spec(template_id: str) -> dict[str, Any]:
    """Look up an interactive template definition from the catalog."""
    spec = INTERACTIVE_TEMPLATE_CATALOG.get(template_id)
    if spec is None:
        raise InvalidInputError(f"Unknown onboarding template_id '{template_id}'.")
    return {
        "template_id": str(spec["template_id"]),
        "title": str(spec["title"]),
        "description": str(spec["description"]),
        "sections": list(spec["sections"]),
        "recommended_source_types": list(spec["recommended_source_types"]),
        "estimated_setup_seconds": int(spec["estimated_setup_seconds"]),
    }


def list_template_catalog() -> list[dict[str, Any]]:
    """Return all interactive templates in deterministic order."""
    return [get_template_spec(tid) for tid in INTERACTIVE_TEMPLATE_CATALOG]


def normalize_completed_steps(steps: list[str]) -> list[str]:
    """Deduplicate and preserve order of non-empty onboarding steps."""
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in steps:
        cleaned = raw.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    if "welcome" not in seen:
        normalized.insert(0, "welcome")
    return normalized


def compute_import_manifest_checksum(
    *,
    workspace_name: str,
    template_id: str,
    import_source_type: str,
    import_source_url: Optional[str],
    item_count: int,
    completed_steps: list[str],
) -> str:
    """Compute deterministic SHA-256 import manifest checksum."""
    manifest = canonical_json(
        {
            "workspace_name": workspace_name,
            "template_id": template_id,
            "import_source_type": import_source_type,
            "import_source_url": import_source_url,
            "item_count": item_count,
            "completed_steps": completed_steps,
        }
    )
    return sha256_hex(manifest)


class OnboardingImporterRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_onboarding_progress_f19`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
