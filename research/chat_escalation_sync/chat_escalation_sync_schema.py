"""Pydantic v2 schemas for R41-F67: R08 Enterprise Chat Escalation & One-Click Sync."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F67"
TABLE_NAME = "adv_notebook_chat_escalation_sync_f67"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r08-enterprise-chat-escalation-one-click-sync"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f67"
SCHEMA_VERSION = "1.0.0"


class ChatAttachmentRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_id: str = Field(min_length=1, max_length=128)
    uri: str = Field(min_length=1, max_length=2048)
    size_bytes: int = Field(ge=0)


class ChatMessageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(min_length=1, max_length=128)
    sender_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=100000)
    attachments: list[ChatAttachmentRef] = Field(default_factory=list)


class ChatEscalationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_thread_id: str = Field(min_length=1, max_length=128)
    inherited_acl_roles: list[str] = Field(min_length=1)
    max_inline_bytes: int = Field(default=1048576, ge=1)
    messages: list[ChatMessageItem] = Field(default_factory=list)


class ChatEscalationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    inherited_acl_roles: Optional[list[str]] = Field(default=None, min_length=1)


class ChatEscalationIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_thread_id: str = Field(min_length=1, max_length=128)
    inherited_acl_roles: list[str] = Field(min_length=1)
    max_inline_bytes: int = Field(default=1048576, ge=1)
    messages: list[ChatMessageItem] = Field(min_length=1)


class ChatEscalationIngestResponse(BaseModel):
    run_id: str
    tenant_id: str
    chat_thread_id: str
    inherited_acl_roles: list[str]
    message_count: int
    unique_senders: list[str]
    inline_attachment_ids: list[str]
    uri_ref_attachments: list[dict[str, Any]]
    bundle_sha256: str


class ChatEscalationRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    chat_thread_id: str
    inherited_acl_roles: list[str]
    max_inline_bytes: int
    message_count: int
    unique_senders: list[str]
    inline_attachment_ids: list[str]
    uri_ref_attachments: list[dict[str, Any]]
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class ChatEscalationListResponse(BaseModel):
    items: list[ChatEscalationRunResponse]
    total: int
    limit: int
    offset: int
