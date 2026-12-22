"""Pydantic v2 contract schemas for R41-F22 (R11 CRDT Multiplayer Co-Editing & Presence)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F22"
CONTRACT_VERSION = "contracts.collab.yjs.ws.v1"
TABLE_NAME = "adv_notebook_collab_crdt_snapshots_f22"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r11-crdt-multiplayer-co-editing-presence"
ALIAS_ROUTE = "/api/v2/adv_notebook/collab-crdt"
EVENT_TYPE = "com.strataiq.r41.r11_crdt_multiplayer_co_editing_presence.v1"

CrdtRoomStatus = Literal["synced", "compacted", "closed"]


class CrdtDeltaOpInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op_id: str = Field(min_length=1, max_length=64)
    peer_id: str = Field(min_length=1, max_length=64)
    clock: int = Field(ge=0, le=10000000)
    payload: str = Field(min_length=1, max_length=4096)


class CollabCrdtCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: str = Field(min_length=1, max_length=120)
    document_id: str = Field(min_length=1, max_length=120)
    state_vector: dict[str, int] = Field(default_factory=dict)
    delta_ops: list[CrdtDeltaOpInput] = Field(default_factory=list, max_length=256)
    active_peers: list[str] = Field(default_factory=list, max_length=64)


class CollabCrdtUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    incoming_state_vector: dict[str, int] = Field(default_factory=dict)
    additional_ops: list[CrdtDeltaOpInput] = Field(default_factory=list, max_length=256)
    add_peers: list[str] = Field(default_factory=list)
    remove_peers: list[str] = Field(default_factory=list)
    status_override: Optional[CrdtRoomStatus] = None


class CollabCrdtRunResponse(BaseModel):
    schema_version: str = "contracts.collab.yjs.ws.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    room_id: str
    document_id: str
    merged_state_vector: dict[str, int]
    op_count: int
    active_peers: list[str]
    snapshot_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class CollabCrdtListResponse(BaseModel):
    schema_version: str = "contracts.collab.yjs.ws.v1"
    items: list[CollabCrdtRunResponse]
    total: int
    degraded: bool = False


class CrdtOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=256)
    value: Any
    actor_id: str = Field(min_length=1, max_length=128)
    lamport_ts: int = Field(ge=0)


class CrdtMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_state: dict[str, dict[str, Any]] = Field(default_factory=dict)
    remote_ops: list[CrdtOperation] = Field(default_factory=list)
    local_vector_clock: dict[str, int] = Field(default_factory=dict)
    remote_vector_clock: dict[str, int] = Field(default_factory=dict)


class CrdtMergeResponse(BaseModel):
    run_id: str
    tenant_id: str
    merged_state: dict[str, Any]
    merged_vector_clock: dict[str, int]
    applied_ops: int
    conflicts_resolved: int
    state_vector_sha256: str
