"""SurrealDB repository & deterministic SHA-256 sticky bucketer for R41-F25."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from core.prod_kernel import SurrealStateRepository
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


@dataclass(frozen=True)
class StickyBucketDecision:
    """Deterministic sticky bucketing evaluation result."""

    enabled: bool
    assigned_variant: str
    bucket_bps: int
    threshold_bps: int
    reason: str
    bucket_hash: str


def evaluate_sticky_bucket(
    *,
    tenant_id: str,
    flag_key: str,
    subject_key: str,
    rollout_pct: float,
    variants: list[str],
    kill_switch: bool,
) -> StickyBucketDecision:
    """Compute a deterministic SHA-256 sticky bucket assignment for a flag subject.

    Uses `hashlib.sha256` exclusively to map `(tenant_id, flag_key, subject_key)` into
    `[0, 9999]` basis points and compares against `int(round(rollout_pct * 100))`.
    Immediately disables the flag and assigns `"control"` when `kill_switch=True`.
    """
    digest = hashlib.sha256(
        f"{tenant_id}:{flag_key}:{subject_key}".encode("utf-8")
    ).digest()
    bucket_bps = int.from_bytes(digest[:8], "big") % 10000
    threshold_bps = int(round(rollout_pct * 100))
    bucket_hash = digest.hex()

    if kill_switch:
        return StickyBucketDecision(
            enabled=False,
            assigned_variant="control",
            bucket_bps=bucket_bps,
            threshold_bps=threshold_bps,
            reason="kill_switch",
            bucket_hash=bucket_hash,
        )

    if not variants:
        return StickyBucketDecision(
            enabled=False,
            assigned_variant="control",
            bucket_bps=bucket_bps,
            threshold_bps=threshold_bps,
            reason="no_variants",
            bucket_hash=bucket_hash,
        )

    enabled = bucket_bps < threshold_bps
    if not enabled:
        return StickyBucketDecision(
            enabled=False,
            assigned_variant="control",
            bucket_bps=bucket_bps,
            threshold_bps=threshold_bps,
            reason="outside_rollout",
            bucket_hash=bucket_hash,
        )

    assigned_variant = variants[bucket_bps % len(variants)]
    return StickyBucketDecision(
        enabled=True,
        assigned_variant=assigned_variant,
        bucket_bps=bucket_bps,
        threshold_bps=threshold_bps,
        reason="rolled_in",
        bucket_hash=bucket_hash,
    )


class FeatureFlagsRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_experiment_assignments_f25`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
