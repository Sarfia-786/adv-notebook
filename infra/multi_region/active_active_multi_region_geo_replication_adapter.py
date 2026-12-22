"""SurrealDB repository and Geo-DNS shard routing validation for R41-F36."""

from __future__ import annotations

from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from infra.multi_region.active_active_multi_region_geo_replication_schema import (
    FEATURE_ID,
    TABLE_NAME,
    RegionReplicaUpdate,
)
from open_notebook.exceptions import InvalidInputError

ALLOWED_REGIONS = frozenset(
    {
        "us-east-1",
        "us-west-2",
        "eu-central-1",
        "eu-west-1",
        "ap-south-1",
        "ap-northeast-1",
        "ap-southeast-1",
        "sa-east-1",
    }
)


def validate_geo_topology(
    home_region: str, replica_regions: list[str]
) -> tuple[str, list[str]]:
    home = home_region.strip().lower()
    if home not in ALLOWED_REGIONS:
        raise InvalidInputError(f"Unsupported home_region '{home_region}'.")
    replicas = sorted({r.strip().lower() for r in replica_regions if r.strip()})
    for r in replicas:
        if r not in ALLOWED_REGIONS:
            raise InvalidInputError(f"Unsupported replica_region '{r}'.")
    if home in replicas:
        raise InvalidInputError("replica_regions must not duplicate home_region.")
    if not replicas:
        raise InvalidInputError("At least one distinct replica_region is required.")
    return home, replicas


def compute_routing_table_digest(
    *,
    tenant_id: str,
    home_region: str,
    replica_regions: list[str],
    consistency_mode: str,
) -> str:
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "home_region": home_region,
                "replica_regions": replica_regions,
                "consistency_mode": consistency_mode,
            }
        )
    )


def _compare_vector_clocks(vc_a: dict[str, int], vc_b: dict[str, int]) -> str:
    """Compare two vector clocks for strict causality.

    Returns 'dominates', 'dominated', 'equal', or 'concurrent'.
    """
    keys = set(vc_a.keys()) | set(vc_b.keys())
    a_gt = False
    b_gt = False
    for k in keys:
        va = vc_a.get(k, 0)
        vb = vc_b.get(k, 0)
        if va > vb:
            a_gt = True
        elif vb > va:
            b_gt = True
    if a_gt and b_gt:
        return "concurrent"
    if a_gt:
        return "dominates"
    if b_gt:
        return "dominated"
    return "equal"


def reconcile_geo_quorum(
    *,
    run_id: str,
    tenant_id: str,
    replicas: list[RegionReplicaUpdate],
    quorum_size: int,
) -> dict[str, Any]:
    """Reconcile multi-region replicas using vector-clock causality and quorum rules."""
    healthy: list[RegionReplicaUpdate] = [r for r in replicas if r.healthy]
    healthy_regions: list[str] = [r.region for r in healthy]
    quorum_met: bool = len(healthy_regions) >= quorum_size

    all_nodes: set[str] = set()
    for replica in replicas:
        all_nodes.update(replica.vector_clock.keys())
    merged_vector_clock: dict[str, int] = {
        node: max((r.vector_clock.get(node, 0) for r in replicas), default=0)
        for node in sorted(all_nodes)
    }

    concurrent_conflict_detected = False
    for i in range(len(healthy)):
        for j in range(i + 1, len(healthy)):
            relation = _compare_vector_clocks(
                healthy[i].vector_clock, healthy[j].vector_clock
            )
            if (
                relation == "concurrent"
                and healthy[i].payload_sha256 != healthy[j].payload_sha256
            ):
                concurrent_conflict_detected = True
                break
        if concurrent_conflict_detected:
            break

    winning_region: Optional[str] = None
    if healthy:
        winner = min(
            healthy,
            key=lambda r: (-sum(r.vector_clock.values()), r.region),
        )
        winning_region = winner.region

    max_lag_ms: float = max((r.replication_lag_ms for r in replicas), default=0.0)
    replication_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "quorum_met": quorum_met,
                "healthy_regions": healthy_regions,
                "merged_vector_clock": merged_vector_clock,
                "concurrent_conflict_detected": concurrent_conflict_detected,
                "winning_region": winning_region,
                "max_lag_ms": max_lag_ms,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "quorum_met": quorum_met,
        "healthy_regions": healthy_regions,
        "merged_vector_clock": merged_vector_clock,
        "concurrent_conflict_detected": concurrent_conflict_detected,
        "winning_region": winning_region,
        "max_lag_ms": max_lag_ms,
        "replication_sha256": replication_sha256,
    }


class MultiRegionGeoRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F36 regional shard directories."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
