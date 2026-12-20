"""Meilisearch and hybrid lexical-vector search adapters for Adv Notebook (R41-F14)."""

from __future__ import annotations

from search.meili.r24_hybrid_lexical_vector_search_adapter_adapter import (
    HybridSearchRepository,
    fuse_bm25_and_vector_rrf,
)
from search.meili.r24_hybrid_lexical_vector_search_adapter_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    HybridCandidateDoc,
    HybridSearchCreateRequest,
    HybridSearchListResponse,
    HybridSearchRunResponse,
    HybridSearchUpdateRequest,
)
from search.meili.r24_hybrid_lexical_vector_search_adapter_service import (
    HybridSearchService,
    get_hybrid_search_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "HybridCandidateDoc",
    "HybridSearchCreateRequest",
    "HybridSearchListResponse",
    "HybridSearchRepository",
    "HybridSearchRunResponse",
    "HybridSearchService",
    "HybridSearchUpdateRequest",
    "fuse_bm25_and_vector_rrf",
    "get_hybrid_search_service",
]
