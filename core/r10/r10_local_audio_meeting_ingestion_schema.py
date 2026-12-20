"""Pydantic v2 schemas and constants for R41-F05: R10 Local Audio/Meeting Ingestion."""

from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

FEATURE_ID = "R41-F05"
ENTITY_TABLE = "adv_notebook_core_f05_state_f05"
EVENT_TYPE = "com.strataiq.r41.r10_local_audio_meeting_ingestion.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r10-local-audio-meeting-ingestion"

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class PolicyRuleNode(BaseModel):
    """Single node in an ingestion policy DAG."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(..., min_length=1, max_length=64)
    depends_on: list[str] = Field(default_factory=list)
    action: Literal["allow", "redact", "deny"]
    condition_expr: str = Field(..., min_length=1, max_length=256)


class AudioIngestionCreateRequest(BaseModel):
    """Request payload for creating a local audio/meeting ingestion run."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    meeting_title: str = Field(..., min_length=1, max_length=256)
    audio_codec: Literal["wav", "flac", "opus", "mp3", "m4a"] = "wav"
    duration_seconds: float = Field(..., gt=0.0, le=86400.0)
    audio_sha256: str = Field(..., min_length=64, max_length=64)
    ed25519_public_key_b64: Optional[str] = None
    ed25519_signature_b64: Optional[str] = None
    policy_dag: list[PolicyRuleNode] = Field(default_factory=list, max_length=64)
    fail_closed: bool = True

    @field_validator("audio_sha256")
    @classmethod
    def _validate_audio_sha256(cls, value: str) -> str:
        if not _SHA256_HEX_RE.match(value):
            raise ValueError(
                "audio_sha256 must be a valid 64-character hexadecimal SHA-256 digest."
            )
        return value.lower()


class AudioIngestionUpdateRequest(BaseModel):
    """Request payload for updating policy DAG with optimistic concurrency control."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    policy_dag: list[PolicyRuleNode] = Field(..., min_length=1, max_length=64)
    status_override: Optional[Literal["completed", "quarantined"]] = None


class AudioIngestionRunResponse(BaseModel):
    """Serialized response representing an audio/meeting ingestion run."""

    schema_version: str
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    meeting_title: str
    audio_codec: str
    duration_seconds: float
    audio_sha256: str
    signature_verified: bool
    policy_decision: str
    topological_rule_order: list[str]
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class AudioIngestionListResponse(BaseModel):
    """Paginated list of audio/meeting ingestion runs for a tenant."""

    schema_version: str
    tenant_id: str
    items: list[AudioIngestionRunResponse]
    total: int
