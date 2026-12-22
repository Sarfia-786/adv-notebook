"""SurrealDB repository and graph traversal helpers for R41-F28."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence

from ai.graph_rag.r42_lightrag_multi_hop_context_enrichment_schema import (
    FEATURE_ID,
    TABLE_NAME,
    GraphEdgeInput,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

HOP_DECAY_FACTOR: float = 0.7


def deduplicate_edges(edges: Sequence[GraphEdgeInput]) -> list[GraphEdgeInput]:
    """Deduplicate edges by (source_entity, target_entity, relation), keeping latest."""
    deduped: dict[tuple[str, str, str], GraphEdgeInput] = {}
    for edge in edges:
        key = (edge.source_entity, edge.target_entity, edge.relation)
        deduped[key] = edge
    return list(deduped.values())


def validate_dag_acyclic(edges: Sequence[GraphEdgeInput]) -> list[str]:
    """Validate that the directed edge set is acyclic using Kahn's topological sort.

    Returns the deterministic topological ordering of nodes.
    Raises InvalidInputError if any cycle (including self-loops) is detected.
    """
    adj: dict[str, list[str]] = {}
    in_degree: dict[str, int] = {}

    for edge in edges:
        src = edge.source_entity
        dst = edge.target_entity
        if src not in in_degree:
            in_degree[src] = 0
            adj[src] = []
        if dst not in in_degree:
            in_degree[dst] = 0
            adj[dst] = []
        adj[src].append(dst)
        in_degree[dst] += 1

    queue: deque[str] = deque(
        sorted(node for node, deg in in_degree.items() if deg == 0)
    )
    topo_order: list[str] = []

    while queue:
        node = queue.popleft()
        topo_order.append(node)
        for neighbor in sorted(adj[node]):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(topo_order) != len(in_degree):
        raise InvalidInputError("Graph contains a cycle and violates DAG constraint.")

    return topo_order


def query_multihop_graph(
    seed_entity: str,
    edges: Sequence[GraphEdgeInput],
    max_hops: int,
) -> tuple[list[str], dict[str, int], dict[str, float], dict[str, list[str]]]:
    """Run deterministic BFS with weighted hop-decay relevance scoring.

    Scoring formula: ``score = weight * (0.7 ** hop)`` (seed entity = 1.0).
    Returns ``(sorted_entities, hop_distances, hop_scores, shortest_paths)``.
    """
    adj: dict[str, list[tuple[str, float]]] = {}
    for edge in edges:
        adj.setdefault(edge.source_entity, []).append(
            (edge.target_entity, float(edge.weight))
        )
    for neighbors in adj.values():
        neighbors.sort(key=lambda item: (item[0], -item[1]))

    distances: dict[str, int] = {seed_entity: 0}
    scores: dict[str, float] = {seed_entity: 1.0}
    paths: dict[str, list[str]] = {seed_entity: [seed_entity]}
    queue: deque[tuple[str, int]] = deque([(seed_entity, 0)])

    while queue:
        current, dist = queue.popleft()
        if dist >= max_hops:
            continue
        next_hop = dist + 1
        for neighbor, weight in adj.get(current, []):
            candidate_score = round(weight * (HOP_DECAY_FACTOR**next_hop), 6)
            if neighbor not in distances:
                distances[neighbor] = next_hop
                scores[neighbor] = candidate_score
                paths[neighbor] = [*paths[current], neighbor]
                queue.append((neighbor, next_hop))
            elif candidate_score > scores[neighbor]:
                scores[neighbor] = candidate_score

    sorted_entities = sorted(distances.keys())
    sorted_distances = {entity: distances[entity] for entity in sorted_entities}
    sorted_scores = {entity: scores[entity] for entity in sorted_entities}
    sorted_paths = {entity: paths[entity] for entity in sorted_entities}
    return sorted_entities, sorted_distances, sorted_scores, sorted_paths


def compute_multihop_context(
    seed_entity: str,
    edges: Sequence[GraphEdgeInput],
    max_hops: int,
) -> tuple[list[str], dict[str, int]]:
    """Run deterministic BFS from seed_entity up to max_hops.

    Returns (sorted_reachable_entities, sorted_hop_distances).
    """
    entities, distances, _scores, _paths = query_multihop_graph(
        seed_entity, edges, max_hops
    )
    return entities, distances


def compute_graph_digest(
    *,
    tenant_id: str,
    graph_name: str,
    seed_entity: str,
    max_hops: int,
    edges: Sequence[GraphEdgeInput],
) -> str:
    """Compute a deterministic SHA-256 digest for the enrichment graph state."""
    normalized_edges = sorted(
        (edge.model_dump() for edge in edges),
        key=lambda e: (
            str(e["source_entity"]),
            str(e["target_entity"]),
            str(e["relation"]),
            float(e["weight"]),
        ),
    )
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "graph_name": graph_name,
                "seed_entity": seed_entity,
                "max_hops": max_hops,
                "edges": normalized_edges,
            }
        )
    )


class LightRagMultiHopRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F28 LightRAG multi-hop context enrichments."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
