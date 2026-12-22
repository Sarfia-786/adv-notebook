"""Versioned Pydantic v2 schemas for R41-F06 (R11 CRDT Multiplayer Research Notes)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F06"
ENTITY_TABLE = "adv_notebook_core_f06_state_f06"
EVENT_TYPE = "com.strataiq.r41.r11_crdt_multiplayer_research_notes.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r11-crdt-multiplayer-research-notes"
ALIAS_ROUTE = "/api/v2/adv_notebook/crdt-notes"


class NoteBlockOp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(..., min_length=1, max_length=64)
    actor_id: str = Field(..., min_length=1, max_length=64)
    lamport_ts: int = Field(..., ge=0)
    content: str = Field(..., min_length=1, max_length=8000)
    lexical_rank: int = Field(default=1, ge=1, le=10000)
    vector_rank: int = Field(default=1, ge=1, le=10000)
    acl_bitmap_id: str = Field(default="default", min_length=1, max_length=64)


class CrdtNotesCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = SCHEMA_VERSION  # type: ignore[assignment]
    notebook_id: str = Field(..., min_length=1, max_length=128)
    query: str = Field(..., min_length=1, max_length=2000)
    allowed_acl_bitmaps: list[str] = Field(
        default_factory=lambda: ["default"], min_length=1, max_length=64
    )
    operations: list[NoteBlockOp] = Field(..., min_length=1, max_length=128)
    rrf_k: int = Field(default=60, ge=1, le=200)
    memory_ceiling_mb: int = Field(default=512, ge=32, le=512)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CrdtNotesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    operations: list[NoteBlockOp] = Field(..., min_length=1, max_length=128)
    status_override: Optional[Literal["completed", "archived"]] = None


class CrdtNotesRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    notebook_id: str
    query: str
    lamport_clock: int
    merged_block_count: int
    filtered_out_acl_count: int
    ranked_blocks: list[dict[str, Any]]
    crdt_state_digest: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class CrdtNotesListResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[CrdtNotesRunResponse]
    total: int
