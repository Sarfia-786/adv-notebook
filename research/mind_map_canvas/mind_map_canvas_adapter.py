"""SurrealDB repository, ACL filter, Kahn DAG validator, and cluster layout engine for R41-F58."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from research.mind_map_canvas.mind_map_canvas_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CausalEdge,
    ConceptNode,
    PositionedConceptNode,
)

# Strict monotonic role hierarchy: owner > admin > editor > viewer.
ROLE_HIERARCHY: dict[str, int] = {
    "viewer": 1,
    "editor": 2,
    "admin": 3,
    "owner": 4,
}

_CLUSTER_SPACING_X = 320.0
_NODE_SPACING_Y = 120.0
_CLUSTER_HEADER_OFFSET_Y = 80.0


def _caller_rank(role: str) -> int:
    """Resolve caller privilege rank; unknown roles fail closed to rank 0."""
    return ROLE_HIERARCHY.get(role.strip().lower(), 0)


def _required_rank(role: str) -> int:
    """Resolve node required privilege rank; unknown roles fail closed to owner rank."""
    return ROLE_HIERARCHY.get(role.strip().lower(), ROLE_HIERARCHY["owner"] + 1)


def kahn_topological_validate(
    node_ids: Sequence[str],
    edges: Sequence[CausalEdge],
) -> tuple[bool, list[str], list[str]]:
    """Validate causal DAG acyclicity via Kahn's topological sort algorithm.

    Returns ``(is_acyclic, cycle_nodes, topological_order)`` deterministically.
    """
    unique_ids = sorted(set(node_ids))
    id_set = set(unique_ids)
    in_degree: dict[str, int] = {nid: 0 for nid in unique_ids}
    adjacency: dict[str, list[str]] = {nid: [] for nid in unique_ids}

    for edge in edges:
        if edge.source_id not in id_set or edge.target_id not in id_set:
            continue
        adjacency[edge.source_id].append(edge.target_id)
        in_degree[edge.target_id] += 1

    for nid in unique_ids:
        adjacency[nid].sort()

    queue: deque[str] = deque(nid for nid in unique_ids if in_degree[nid] == 0)
    topo_order: list[str] = []

    while queue:
        current = queue.popleft()
        topo_order.append(current)
        newly_ready: list[str] = []
        for neighbor in adjacency[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                newly_ready.append(neighbor)
        for neighbor in sorted(newly_ready):
            queue.append(neighbor)

    if len(topo_order) == len(unique_ids):
        return True, [], topo_order

    visited = set(topo_order)
    cycle_nodes = sorted(nid for nid in unique_ids if nid not in visited)
    return False, cycle_nodes, topo_order


def build_acl_causal_mind_map(
    *,
    run_id: str,
    tenant_id: str,
    caller_role: str,
    zoom_level: int,
    nodes: list[ConceptNode],
    edges: list[CausalEdge],
) -> dict[str, Any]:
    """Build an ACL-filtered, cycle-checked, hierarchically clustered mind-map canvas.

    - Strictly enforces ``owner > admin > editor > viewer`` and drops unauthorized
      nodes plus any edge touching a denied node so zero unauthorized labels leak.
    - Runs Kahn's topological cycle validation across the authorized subgraph.
    - Computes deterministic ``(x, y)`` coordinates grouped by ``cluster`` and scaled
      by ``zoom_level``, along with a per-cluster summary map and ``canvas_sha256``.
    """
    normalized_caller_role = caller_role.strip().lower()
    caller_level = _caller_rank(normalized_caller_role)
    scale = float(max(1, min(zoom_level, 5)))

    allowed_nodes: list[ConceptNode] = []
    denied_node_ids: list[str] = []
    allowed_node_ids: set[str] = set()

    for node in nodes:
        if caller_level >= _required_rank(node.required_role):
            allowed_nodes.append(node)
            allowed_node_ids.add(node.node_id)
        else:
            denied_node_ids.append(node.node_id)

    denied_id_set = set(denied_node_ids)
    allowed_edges: list[CausalEdge] = []
    denied_edge_count = 0

    for edge in edges:
        if edge.source_id in denied_id_set or edge.target_id in denied_id_set:
            denied_edge_count += 1
            continue
        if (
            edge.source_id not in allowed_node_ids
            or edge.target_id not in allowed_node_ids
        ):
            denied_edge_count += 1
            continue
        allowed_edges.append(edge)

    is_acyclic, cycle_nodes, topological_order = kahn_topological_validate(
        [n.node_id for n in allowed_nodes],
        allowed_edges,
    )

    cluster_buckets: dict[str, list[ConceptNode]] = defaultdict(list)
    for node in sorted(
        allowed_nodes, key=lambda n: (n.cluster.strip().lower(), n.node_id)
    ):
        cluster_key = node.cluster.strip().lower() or "general"
        cluster_buckets[cluster_key].append(node)

    positioned_nodes: list[PositionedConceptNode] = []
    clusters_summary: dict[str, dict[str, Any]] = {}

    for cluster_idx, cluster_name in enumerate(sorted(cluster_buckets.keys())):
        members = cluster_buckets[cluster_name]
        base_x = round(cluster_idx * _CLUSTER_SPACING_X * scale, 2)
        member_ys: list[float] = []
        member_ids: list[str] = []
        for node_idx, node in enumerate(members):
            y = round(
                (_CLUSTER_HEADER_OFFSET_Y + node_idx * _NODE_SPACING_Y) * scale, 2
            )
            member_ys.append(y)
            member_ids.append(node.node_id)
            positioned_nodes.append(
                PositionedConceptNode(
                    node_id=node.node_id,
                    label=node.label,
                    cluster=cluster_name,
                    required_role=node.required_role.strip().lower(),
                    source_ids=list(node.source_ids),
                    x=base_x,
                    y=y,
                )
            )
        center_y = round(sum(member_ys) / len(member_ys), 2) if member_ys else 0.0
        clusters_summary[cluster_name] = {
            "node_ids": member_ids,
            "node_count": len(member_ids),
            "center_x": base_x,
            "center_y": center_y,
        }

    denied_node_ids.sort()
    hash_material = canonical_json(
        {
            "run_id": run_id,
            "tenant_id": tenant_id,
            "caller_role": normalized_caller_role,
            "zoom_level": int(scale),
            "nodes": [n.model_dump() for n in positioned_nodes],
            "edges": [e.model_dump() for e in allowed_edges],
            "denied_node_ids": denied_node_ids,
            "denied_edge_count": denied_edge_count,
            "is_acyclic": is_acyclic,
            "cycle_nodes": cycle_nodes,
            "topological_order": topological_order,
        }
    )
    canvas_sha256 = sha256_hex(hash_material)

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "caller_role": normalized_caller_role,
        "zoom_level": int(scale),
        "positioned_nodes": positioned_nodes,
        "edges": allowed_edges,
        "denied_node_ids": denied_node_ids,
        "denied_edge_count": denied_edge_count,
        "clusters": clusters_summary,
        "is_acyclic": is_acyclic,
        "cycle_nodes": cycle_nodes,
        "topological_order": topological_order,
        "canvas_sha256": canvas_sha256,
    }


class MindMapCanvasRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F58 interactive mind-map & causal canvas."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
