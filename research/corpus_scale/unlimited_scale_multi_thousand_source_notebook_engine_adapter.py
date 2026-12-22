"""SurrealDB repository and shard planner for R41-F41."""

from __future__ import annotations

import math
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from research.corpus_scale.unlimited_scale_multi_thousand_source_notebook_engine_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CorpusDocumentItem,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def compute_shard_plan_digest(
    *,
    tenant_id: str,
    notebook_id: str,
    source_count: int,
    shard_count: int,
    routing_mode: str,
) -> tuple[int, str]:
    sources_per_shard = max(1, math.ceil(source_count / shard_count))
    digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "notebook_id": notebook_id,
                "source_count": source_count,
                "shard_count": shard_count,
                "sources_per_shard": sources_per_shard,
                "routing_mode": routing_mode,
            }
        )
    )
    return sources_per_shard, digest


def execute_hierarchical_rrf_query(
    *,
    run_id: str,
    tenant_id: str,
    query: str,
    documents: list[CorpusDocumentItem],
    shard_size: int,
    top_k: int,
    rrf_k: int,
) -> dict[str, Any]:
    """Partition documents into deterministic shards and fuse rankings via RRF."""
    shards: list[list[CorpusDocumentItem]] = [
        documents[i : i + shard_size] for i in range(0, len(documents), shard_size)
    ]
    query_tokens: set[str] = set(_tokenize(query))
    candidates: list[dict[str, Any]] = []

    k1 = 1.2
    b = 0.75

    for shard_index, shard_docs in enumerate(shards):
        doc_stats: list[tuple[CorpusDocumentItem, int, float]] = []
        tokenized_docs: list[list[str]] = [
            _tokenize(f"{doc.title} {doc.text}") for doc in shard_docs
        ]
        avg_dl = (
            sum(len(toks) for toks in tokenized_docs) / len(tokenized_docs)
            if tokenized_docs
            else 1.0
        ) or 1.0

        for doc, tokens in zip(shard_docs, tokenized_docs):
            dl = len(tokens)
            tf_total = 0
            bm25_score = 0.0
            for qtok in query_tokens:
                tf = tokens.count(qtok)
                if tf > 0:
                    tf_total += tf
                    denom = tf + k1 * (1.0 - b + b * (dl / avg_dl))
                    bm25_score += (tf * (k1 + 1.0)) / denom
            doc_stats.append((doc, tf_total, bm25_score))

        lexical_ordered = sorted(
            doc_stats,
            key=lambda item: (-item[2], -item[1], item[0].doc_id),
        )
        vector_ordered = sorted(
            doc_stats,
            key=lambda item: (-item[0].vector_score, item[0].doc_id),
        )
        lexical_rank_map: dict[str, int] = {
            item[0].doc_id: rank for rank, item in enumerate(lexical_ordered, start=1)
        }
        vector_rank_map: dict[str, int] = {
            item[0].doc_id: rank for rank, item in enumerate(vector_ordered, start=1)
        }

        for doc, lexical_hits, _bm25_score in doc_stats:
            lex_rank = lexical_rank_map[doc.doc_id]
            vec_rank = vector_rank_map[doc.doc_id]
            rrf_score = round(
                (1.0 / (rrf_k + lex_rank)) + (1.0 / (rrf_k + vec_rank)), 8
            )
            candidates.append(
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "rrf_score": rrf_score,
                    "lexical_hits": lexical_hits,
                    "vector_score": doc.vector_score,
                    "shard_index": shard_index,
                }
            )

    candidates.sort(
        key=lambda c: (
            -float(c["rrf_score"]),
            -int(c["lexical_hits"]),
            -float(c["vector_score"]),
            str(c["doc_id"]),
        )
    )
    ranked_results = candidates[:top_k]
    total_documents = len(documents)
    shard_count = len(shards)
    query_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "query": query,
                "shard_count": shard_count,
                "total_documents": total_documents,
                "ranked_results": ranked_results,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "shard_count": shard_count,
        "total_documents": total_documents,
        "ranked_results": ranked_results,
        "query_sha256": query_sha256,
    }


class UnlimitedCorpusRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F41 unlimited-scale corpus plans."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
