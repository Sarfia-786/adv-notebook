"""SurrealDB repository and federation synthesis helpers for R41-F44."""

from __future__ import annotations

import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_schema import (
    FEATURE_ID,
    TABLE_NAME,
    NotebookShardSnippet,
)

LATENCY_SLA_THRESHOLD_MS = 2000.0
_ROLE_RANK: dict[str, int] = {"viewer": 1, "editor": 2, "owner": 3}
_RRF_K = 60


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def deduplicate_notebook_ids(notebook_ids: list[str]) -> list[str]:
    """Strip, deduplicate, and enforce at least 2 unique notebook IDs."""
    seen: set[str] = set()
    unique: list[str] = []
    for raw_id in notebook_ids:
        cleaned = raw_id.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique.append(cleaned)
    if len(unique) < 2:
        raise InvalidInputError(
            "Cross-notebook synthesis requires at least 2 unique notebook IDs."
        )
    return unique


def resolve_effective_acl_scopes(
    *, actor_acl_scopes: list[str], required_acl_scopes: list[str]
) -> list[str]:
    """Enforce R22 ACL intersection guard for cross-notebook synthesis."""
    actor_set = {s.strip() for s in actor_acl_scopes if s.strip()}
    required_set = {s.strip() for s in required_acl_scopes if s.strip()}
    effective_scopes = sorted(actor_set & required_set)
    if not effective_scopes:
        raise InvalidInputError(
            "R22 ACL intersection is empty; cross-notebook synthesis denied."
        )
    return effective_scopes


def compute_federation_graph_digest(
    *,
    tenant_id: str,
    workspace_name: str,
    notebook_ids: list[str],
    effective_acl_scopes: list[str],
    synthesis_query: str,
) -> str:
    """Compute deterministic SHA-256 digest of the federation synthesis graph."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "workspace_name": workspace_name,
                "notebook_ids": sorted(notebook_ids),
                "effective_acl_scopes": sorted(effective_acl_scopes),
                "synthesis_query": synthesis_query,
            }
        )
    )


def execute_acl_federated_synthesis(
    *,
    run_id: str,
    tenant_id: str,
    query: str,
    caller_notebook_roles: dict[str, str],
    snippets: list[NotebookShardSnippet],
    top_k: int = 5,
) -> dict[str, Any]:
    """Enforce strict role-hierarchy ACL intersection and rank authorized snippets via RRF."""
    normalized_roles = {
        nb_id.strip(): role.strip().lower()
        for nb_id, role in caller_notebook_roles.items()
        if nb_id.strip()
    }
    authorized_notebooks: set[str] = set()
    denied_notebooks: set[str] = set()
    authorized_items: list[tuple[NotebookShardSnippet, float]] = []
    query_tokens = _tokenize(query)

    for snippet in snippets:
        nb_id = snippet.notebook_id.strip()
        caller_role = normalized_roles.get(nb_id, "")
        required_role = snippet.required_role.strip().lower()
        caller_rank = _ROLE_RANK.get(caller_role, 0)
        required_rank = _ROLE_RANK.get(required_role, 99)

        if caller_rank > 0 and caller_rank >= required_rank:
            authorized_notebooks.add(nb_id)
            snippet_tokens = _tokenize(snippet.text)
            overlap = (
                len(query_tokens & snippet_tokens) / len(query_tokens)
                if query_tokens
                else 0.0
            )
            authorized_items.append((snippet, overlap))
        else:
            denied_notebooks.add(nb_id)

    score_order = sorted(
        authorized_items,
        key=lambda item: (-item[0].score, item[0].notebook_id, item[0].snippet_id),
    )
    overlap_order = sorted(
        authorized_items,
        key=lambda item: (
            -item[1],
            -item[0].score,
            item[0].notebook_id,
            item[0].snippet_id,
        ),
    )
    score_ranks: dict[tuple[str, str], int] = {
        (item[0].notebook_id, item[0].snippet_id): idx + 1
        for idx, item in enumerate(score_order)
    }
    overlap_ranks: dict[tuple[str, str], int] = {
        (item[0].notebook_id, item[0].snippet_id): idx + 1
        for idx, item in enumerate(overlap_order)
    }

    fused: list[tuple[float, float, NotebookShardSnippet]] = []
    for snippet, overlap in authorized_items:
        key = (snippet.notebook_id, snippet.snippet_id)
        rrf_score = (1.0 / (_RRF_K + score_ranks[key])) + (
            1.0 / (_RRF_K + overlap_ranks[key])
        )
        fused.append((rrf_score, overlap, snippet))

    fused.sort(
        key=lambda item: (
            -item[0],
            -item[2].score,
            -item[1],
            item[2].notebook_id,
            item[2].snippet_id,
        )
    )

    synthesized_citations: list[dict[str, Any]] = [
        {
            "rank": idx + 1,
            "notebook_id": snippet.notebook_id,
            "snippet_id": snippet.snippet_id,
            "text": snippet.text,
            "score": round(snippet.score, 6),
            "token_overlap": round(overlap, 6),
            "rrf_score": round(rrf_score, 8),
        }
        for idx, (rrf_score, overlap, snippet) in enumerate(fused[:top_k])
    ]

    authorized_list = sorted(authorized_notebooks)
    denied_list = sorted(denied_notebooks)
    synthesis_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "query": query,
                "authorized_notebook_ids": authorized_list,
                "denied_notebook_ids": denied_list,
                "synthesized_citations": synthesized_citations,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "authorized_notebook_ids": authorized_list,
        "denied_notebook_ids": denied_list,
        "synthesized_citations": synthesized_citations,
        "synthesis_sha256": synthesis_sha256,
    }


class MetaWorkspaceRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F44 cross-notebook meta-workspaces."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
