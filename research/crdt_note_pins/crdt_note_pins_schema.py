"""Pydantic v2 schemas for R41-F63: R11 Multiplayer CRDT Research Notebook & Note Pins."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F63"
TABLE_NAME = "adv_notebook_crdt_note_pins_f63"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/r11-multiplayer-crdt-research-notebook-note-pins"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f63"
SCHEMA_VERSION = "1.0.0"


class CrdtNoteOp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_id: str = Field(min_length=1, max_length=128)
    content: str = Field(max_length=100000)
    actor_id: str = Field(min_length=1, max_length=128)
    lamport_ts: int = Field(ge=0)
    pinned: bool = False


class CrdtNoteCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notebook_id: str = Field(default="nb-default", min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    initial_ops: list[CrdtNoteOp] = Field(default_factory=list)


class CrdtNoteUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class CrdtNoteSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_ops: list[CrdtNoteOp] = Field(default_factory=list)
    remote_ops: list[CrdtNoteOp] = Field(default_factory=list)


class CrdtNoteSyncResponse(BaseModel):
    run_id: str
    tenant_id: str
    merged_notes: dict[str, dict[str, Any]]
    pinned_note_ids: list[str]
    actor_attributions: list[str]
    vector_clock: dict[str, int]
    snapshot_sha256: str


class CrdtNoteRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    notebook_id: str
    title: str
    merged_notes: dict[str, dict[str, Any]]
    pinned_note_ids: list[str]
    actor_attributions: list[str]
    vector_clock: dict[str, int]
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class CrdtNoteListResponse(BaseModel):
    items: list[CrdtNoteRunResponse]
    total: int
    limit: int
    offset: int
