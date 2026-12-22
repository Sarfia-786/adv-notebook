"""SurrealDB repository and BM25 + vector Reciprocal Rank Fusion engine for R41-F14."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from search.meili.r24_hybrid_lexical_vector_search_adapter_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    HybridCandidateDoc,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def compute_bm25_and_tfidf_cosine(
    query_text: str,
    candidates: list[HybridCandidateDoc],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[float, float]]:
    """Compute server-side BM25 lexical score and normalized TF-IDF cosine similarity."""
    query_tokens = _tokenize(query_text)
    if not query_tokens or not candidates:
        return [(0.0, 0.0) for _ in candidates]

    doc_tokens_list: list[list[str]] = [
        _tokenize(f"{doc.title} {doc.document_text or ''}") for doc in candidates
    ]
    num_docs = len(candidates)
    avgdl = (sum(len(dt) for dt in doc_tokens_list) / float(num_docs)) or 1.0

    doc_freq: Counter[str] = Counter()
    doc_tfs: list[Counter[str]] = []
    for tokens in doc_tokens_list:
        tf = Counter(tokens)
        doc_tfs.append(tf)
        for term in tf:
            doc_freq[term] += 1

    def _idf_tfidf(term: str) -> float:
        df = doc_freq.get(term, 0)
        return math.log((num_docs + 1.0) / (df + 1.0)) + 1.0

    def _idf_bm25(term: str) -> float:
        df = doc_freq.get(term, 0)
        return math.log(((num_docs - df + 0.5) / (df + 0.5)) + 1.0)

    q_tf = Counter(query_tokens)
    q_vec = {
        term: (1.0 + math.log(count)) * _idf_tfidf(term) for term, count in q_tf.items()
    }
    q_norm = math.sqrt(sum(v * v for v in q_vec.values()))

    scores: list[tuple[float, float]] = []
    for idx, tf in enumerate(doc_tfs):
        dl = len(doc_tokens_list[idx])
        bm25 = 0.0
        for term in q_tf:
            freq = tf.get(term, 0)
            if freq > 0:
                idf = _idf_bm25(term)
                denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
                bm25 += idf * ((freq * (k1 + 1.0)) / denom)

        if q_norm > 0.0 and tf:
            d_vec = {
                term: (1.0 + math.log(count)) * _idf_tfidf(term)
                for term, count in tf.items()
            }
            d_norm = math.sqrt(sum(v * v for v in d_vec.values()))
            dot = sum(q_vec[term] * d_vec.get(term, 0.0) for term in q_vec)
            cosine = (dot / (q_norm * d_norm)) if d_norm > 0.0 else 0.0
        else:
            cosine = 0.0

        scores.append((round(max(0.0, bm25), 6), round(max(-1.0, min(1.0, cosine)), 6)))
    return scores


def fuse_bm25_and_vector_rrf(
    candidates: list[HybridCandidateDoc],
    rrf_k: int = 60,
    top_k: int = 10,
    query_text: Optional[str] = None,
) -> tuple[list[dict[str, Any]], str]:
    """Rank candidates separately by BM25 and vector cosine, then fuse with exact RRF.

    When ``query_text`` is provided and a candidate includes ``document_text``,
    computes real BM25 lexical and normalized TF-IDF cosine scores server-side
    instead of trusting client-supplied zero scores.
    """
    use_server_scores = bool(
        query_text
        and query_text.strip()
        and any(doc.document_text for doc in candidates)
    )
    server_scores: list[tuple[float, float]] = (
        compute_bm25_and_tfidf_cosine(query_text or "", candidates)
        if use_server_scores
        else [(doc.bm25_score, doc.vector_cosine) for doc in candidates]
    )

    resolved: list[tuple[int, HybridCandidateDoc, float, float, str]] = []
    for idx, doc in enumerate(candidates):
        if query_text and query_text.strip() and doc.document_text:
            bm25_score, vec_cosine = server_scores[idx]
            scoring_source = "server_bm25_tfidf"
        else:
            bm25_score, vec_cosine = doc.bm25_score, doc.vector_cosine
            scoring_source = "client_supplied"
        resolved.append((idx, doc, bm25_score, vec_cosine, scoring_source))

    lexical_order = sorted(
        resolved,
        key=lambda item: (-item[2], item[1].doc_id, item[0]),
    )
    vector_order = sorted(
        resolved,
        key=lambda item: (-item[3], item[1].doc_id, item[0]),
    )

    lex_ranks: dict[int, int] = {
        item[0]: rank for rank, item in enumerate(lexical_order, start=1)
    }
    vec_ranks: dict[int, int] = {
        item[0]: rank for rank, item in enumerate(vector_order, start=1)
    }

    fused: list[dict[str, Any]] = []
    for idx, doc, bm25_score, vec_cosine, scoring_source in resolved:
        lex_rank = lex_ranks[idx]
        vec_rank = vec_ranks[idx]
        rrf_score = round(
            (1.0 / (rrf_k + lex_rank)) + (1.0 / (rrf_k + vec_rank)),
            6,
        )
        fused.append(
            {
                "doc_id": doc.doc_id,
                "title": doc.title,
                "bm25_score": bm25_score,
                "vector_cosine": vec_cosine,
                "lexical_rank": lex_rank,
                "vector_rank": vec_rank,
                "rrf_score": rrf_score,
                "scoring_source": scoring_source,
            }
        )

    fused.sort(
        key=lambda row: (
            -float(row["rrf_score"]),
            int(row["lexical_rank"]),
            int(row["vector_rank"]),
            str(row["doc_id"]),
        )
    )
    ranked_results = fused[:top_k]
    checkpoint_digest = sha256_hex(
        canonical_json({"rrf_k": rrf_k, "top_k": top_k, "results": ranked_results})
    )
    checkpoint_cursor = f"chk_{checkpoint_digest[:16]}"
    return ranked_results, checkpoint_cursor


class HybridSearchRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_search_sync_checkpoints_f14`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
