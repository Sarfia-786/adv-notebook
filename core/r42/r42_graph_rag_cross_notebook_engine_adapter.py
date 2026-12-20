"""SurrealDB repository, Kahn's DAG compiler, and SSRF guard for R41-F01."""

from __future__ import annotations

import heapq
import ipaddress
import re
import time
from collections import Counter
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from core.r42.r42_graph_rag_cross_notebook_engine_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    MAX_DAG_DEPTH,
    MAX_DAG_NODES,
    GraphDagNode,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal"}
)


def validate_optional_callback_url(url: Optional[str]) -> Optional[str]:
    """Validate optional webhook/callback URL against SSRF targets."""
    if url is None or not url.strip():
        return None
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidInputError(
            "Callback URL must use http or https with a valid hostname."
        )
    host = parsed.hostname.lower().strip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise InvalidInputError(
            f"Callback URL host '{host}' is blocked by SSRF policy."
        )
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            raise InvalidInputError(
                f"Callback URL IP '{host}' is blocked by SSRF policy."
            )
    except ValueError:
        pass
    return cleaned


def compile_deterministic_dag(
    nodes: list[GraphDagNode],
    notebook_ids: list[str],
) -> tuple[list[str], int, str]:
    """Compile and validate a bounded AST/DAG via deterministic Kahn's algorithm.

    Returns `(topological_order, dag_depth, graph_digest)`.
    Raises `InvalidInputError` on duplicate node IDs, unknown dependencies,
    cycles, or depth/node-count overflow.
    """
    effective_nodes = nodes
    if not effective_nodes:
        effective_nodes = [
            GraphDagNode(
                node_id="retrieve_cross_notebook",
                operation="retrieve",
                depends_on=[],
                notebook_ids=notebook_ids,
            ),
            GraphDagNode(
                node_id="rank_graph_entities",
                operation="rank",
                depends_on=["retrieve_cross_notebook"],
                notebook_ids=notebook_ids,
            ),
            GraphDagNode(
                node_id="synthesize_grounded_answer",
                operation="synthesize",
                depends_on=["rank_graph_entities"],
                notebook_ids=notebook_ids,
            ),
        ]

    if len(effective_nodes) > MAX_DAG_NODES:
        raise InvalidInputError(
            f"DAG exceeds max node bound ({len(effective_nodes)} > {MAX_DAG_NODES})."
        )

    node_map: dict[str, GraphDagNode] = {}
    for node in effective_nodes:
        if node.node_id in node_map:
            raise InvalidInputError(f"Duplicate DAG node_id: '{node.node_id}'.")
        node_map[node.node_id] = node

    in_degree: dict[str, int] = {nid: 0 for nid in node_map}
    dependents: dict[str, list[str]] = {nid: [] for nid in node_map}
    for nid, node in node_map.items():
        for dep in node.depends_on:
            if dep not in node_map:
                raise InvalidInputError(
                    f"DAG node '{nid}' references unknown dependency '{dep}'."
                )
            in_degree[nid] += 1
            dependents[dep].append(nid)

    heap: list[str] = [nid for nid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    depth: dict[str, int] = {nid: 1 for nid in heap}

    while heap:
        current = heapq.heappop(heap)
        order.append(current)
        for nxt in sorted(dependents[current]):
            depth[nxt] = max(depth.get(nxt, 1), depth[current] + 1)
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(heap, nxt)

    if len(order) != len(node_map):
        raise InvalidInputError("Cycle detected in Graph RAG execution DAG.")

    max_depth = max(depth.values()) if depth else 0
    if max_depth > MAX_DAG_DEPTH:
        raise InvalidInputError(
            f"DAG exceeds max depth bound ({max_depth} > {MAX_DAG_DEPTH})."
        )

    digest = sha256_hex(
        canonical_json(
            {
                "notebooks": sorted(set(notebook_ids)),
                "order": order,
                "depth": max_depth,
            }
        )
    )
    return order, max_depth, digest


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize_text(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _token_overlap_score(query_tokens: Counter[str], doc_text: str) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = Counter(_tokenize_text(doc_text))
    if not doc_tokens:
        return 0.0
    overlap = sum(min(count, doc_tokens[tok]) for tok, count in query_tokens.items())
    return round(overlap / float(sum(query_tokens.values())), 6)


def execute_dag_pipeline(
    execution_order: list[str],
    nodes: list[GraphDagNode],
    query_text: str,
    source_snippets: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], str]:
    """Execute compiled DAG stages in topological order with TF/token overlap scoring.

    Measures per-step execution latency via ``time.perf_counter()`` and returns
    ``(executed_steps, synthesized_answer)``.
    """
    default_ops = {
        "retrieve_cross_notebook": "retrieve",
        "rank_graph_entities": "rank",
        "synthesize_grounded_answer": "synthesize",
    }
    node_map: dict[str, GraphDagNode] = {n.node_id: n for n in nodes}
    query_tokens = Counter(_tokenize_text(query_text))

    working_snippets: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    executed_steps: list[dict[str, Any]] = []
    synthesized_answer = ""

    for node_id in execution_order:
        step_t0 = time.perf_counter()
        node = node_map.get(node_id)
        operation = (
            node.operation if node is not None else default_ops.get(node_id, "custom")
        )

        if operation == "retrieve":
            working_snippets = []
            for idx, snippet in enumerate(source_snippets):
                text = str(snippet.get("text") or snippet.get("content") or "").strip()
                source_id = str(
                    snippet.get("source_id") or snippet.get("id") or f"src-{idx + 1}"
                )
                title = str(snippet.get("title") or source_id)
                score = _token_overlap_score(query_tokens, f"{title} {text}")
                working_snippets.append(
                    {
                        "source_id": source_id,
                        "title": title,
                        "text": text,
                        "relevance_score": score,
                    }
                )
            step_output: dict[str, Any] = {
                "retrieved_count": len(working_snippets),
                "query_token_count": sum(query_tokens.values()),
            }
        elif operation == "merge":
            deduped: dict[str, dict[str, Any]] = {}
            for item in working_snippets:
                sid = str(item["source_id"])
                prev = deduped.get(sid)
                if prev is None or float(item["relevance_score"]) > float(
                    prev["relevance_score"]
                ):
                    deduped[sid] = item
            working_snippets = list(deduped.values())
            step_output = {"merged_count": len(working_snippets)}
        elif operation == "rank":
            if not working_snippets and source_snippets:
                for idx, snippet in enumerate(source_snippets):
                    text = str(
                        snippet.get("text") or snippet.get("content") or ""
                    ).strip()
                    source_id = str(
                        snippet.get("source_id")
                        or snippet.get("id")
                        or f"src-{idx + 1}"
                    )
                    title = str(snippet.get("title") or source_id)
                    score = _token_overlap_score(query_tokens, f"{title} {text}")
                    working_snippets.append(
                        {
                            "source_id": source_id,
                            "title": title,
                            "text": text,
                            "relevance_score": score,
                        }
                    )
            working_snippets.sort(
                key=lambda item: (
                    -float(item["relevance_score"]),
                    str(item["source_id"]),
                )
            )
            citations = [
                {
                    "source_id": str(item["source_id"]),
                    "title": str(item["title"]),
                    "relevance_score": float(item["relevance_score"]),
                }
                for item in working_snippets[:5]
                if float(item["relevance_score"]) > 0.0
            ]
            step_output = {
                "ranked_count": len(working_snippets),
                "top_score": float(working_snippets[0]["relevance_score"])
                if working_snippets
                else 0.0,
                "citations": citations,
            }
        elif operation == "synthesize":
            grounded = [
                item
                for item in working_snippets
                if float(item["relevance_score"]) > 0.0
            ]
            if not grounded and source_snippets:
                for idx, snippet in enumerate(source_snippets):
                    text = str(
                        snippet.get("text") or snippet.get("content") or ""
                    ).strip()
                    source_id = str(
                        snippet.get("source_id")
                        or snippet.get("id")
                        or f"src-{idx + 1}"
                    )
                    title = str(snippet.get("title") or source_id)
                    score = _token_overlap_score(query_tokens, f"{title} {text}")
                    if score > 0.0:
                        grounded.append(
                            {
                                "source_id": source_id,
                                "title": title,
                                "text": text,
                                "relevance_score": score,
                            }
                        )
                grounded.sort(
                    key=lambda item: (
                        -float(item["relevance_score"]),
                        str(item["source_id"]),
                    )
                )
            if grounded:
                top_items = grounded[:3]
                cite_labels = ", ".join(f"[{it['source_id']}]" for it in top_items)
                excerpts = " ".join(
                    str(it["text"])[:180] for it in top_items if it["text"]
                )
                synthesized_answer = f"Grounded synthesis for '{query_text}' {cite_labels}: {excerpts}".strip()
                citations = [
                    {
                        "source_id": str(it["source_id"]),
                        "title": str(it["title"]),
                        "relevance_score": float(it["relevance_score"]),
                    }
                    for it in top_items
                ]
            else:
                synthesized_answer = f"Executed Graph RAG query '{query_text}' with no matching source snippets."
            step_output = {
                "answer_length": len(synthesized_answer),
                "citation_count": len(citations),
                "citations": citations,
            }
        elif operation == "verify":
            grounded_count = len(citations)
            verified = grounded_count > 0 or not source_snippets
            step_output = {
                "verified": verified,
                "citation_count": grounded_count,
            }
        else:
            step_output = {
                "status": "executed",
                "snippet_count": len(working_snippets),
            }

        step_latency_ms = round((time.perf_counter() - step_t0) * 1000.0, 4)
        executed_steps.append(
            {
                "node_id": node_id,
                "operation": operation,
                "status": "completed",
                "latency_ms": step_latency_ms,
                "output": step_output,
            }
        )

    return executed_steps, synthesized_answer


class GraphRagRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_core_f01_state_f01`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)

    async def count_accessible_sources(
        self, tenant_id: str, notebook_ids: list[str]
    ) -> int:
        """Query SurrealDB R41-E001 `reference` edges scoped by tenant_id."""
        if not notebook_ids or not tenant_id:
            return 0
        try:
            rows = await self._execute_query(
                tenant_id,
                "SELECT count() AS total FROM reference WHERE tenant_id = $tenant_id AND out IN $notebook_ids GROUP ALL",
                {"tenant_id": tenant_id, "notebook_ids": notebook_ids},
            )
            if rows and isinstance(rows[0].get("total"), int):
                return int(rows[0]["total"])
            return len(rows)
        except Exception:
            return 0
