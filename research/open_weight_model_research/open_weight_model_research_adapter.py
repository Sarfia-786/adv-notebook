"""SurrealDB repository and commercial-safe open-weight model selector for R41-F79."""

from __future__ import annotations

from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.open_weight_model_research.open_weight_model_research_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

_APPROVED_CATALOG: dict[str, tuple[str, int]] = {
    "qwen3-30b-a3b": ("Apache-2.0", 24),
    "qwen3-8b": ("Apache-2.0", 10),
    "granite-docling-v2-500m": ("Apache-2.0", 2),
    "granite-docling-v2-2b": ("Apache-2.0", 6),
    "lettucedetect": ("MIT", 2),
    "qwen3-embedding-0.6b": ("Apache-2.0", 2),
    "qwen3-embedding-4b": ("Apache-2.0", 8),
    "dia-1.6b": ("Apache-2.0", 8),
    "qwen3-tts-1.7b": ("Apache-2.0", 8),
    "glm-4.7-flash": ("MIT", 16),
}

_QUARANTINED_TRAPS: set[str] = {
    "jina-reranker-v3.5",
    "xtts-v2",
    "fish-s2-pro",
    "chandra-ocr",
}

_TIER_HOURLY_USD: dict[str, float] = {
    "budget": 0.59,
    "balanced": 1.09,
    "enterprise": 2.89,
}


def select_commercial_safe_model_combo(
    *,
    run_id: str,
    tenant_id: str,
    deployment_tier: str,
    gpu_vram_gb: int,
    candidate_models: list[str],
) -> dict[str, Any]:
    """Filter candidate models against commercial-safe Apache-2.0/MIT catalog and VRAM budget."""
    approved: list[str] = []
    quarantined: list[str] = []
    total_vram = 0

    for raw_name in candidate_models:
        key = raw_name.strip().lower()
        if key in _QUARANTINED_TRAPS or key not in _APPROVED_CATALOG:
            quarantined.append(raw_name)
        else:
            approved.append(raw_name)
            total_vram += _APPROVED_CATALOG[key][1]

    vram_fits = total_vram <= gpu_vram_gb
    hourly = _TIER_HOURLY_USD.get(deployment_tier, 1.09)
    matrix_sha256 = sha256_hex(
        f"{run_id}:{tenant_id}:{deployment_tier}:{approved}:{quarantined}:{total_vram}"
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "deployment_tier": deployment_tier,
        "approved_models": approved,
        "quarantined_models": quarantined,
        "estimated_vram_gb": total_vram,
        "vram_fits": vram_fits,
        "estimated_hourly_usd": hourly,
        "matrix_sha256": matrix_sha256,
    }


class OpenWeightModelResearchRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F79."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
