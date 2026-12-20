"""Pydantic v2 contract schemas for R41-F26 (R25 Branded Email Edge & Inbound Reply Pipe)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F26"
CONTRACT_VERSION = "contracts.download.rpc.v1"
TABLE_NAME = "adv_notebook_comms_delivery_log_f26"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r25-branded-email-edge-inbound-reply-pipe"
ALIAS_ROUTE = "/api/v2/adv_notebook/email-edge"
EVENT_TYPE = "com.strataiq.r41.r25_branded_email_edge_inbound_reply_pipe.v1"

MtaStsMode = Literal["enforce", "testing"]
EmailDeliveryStatus = Literal["enqueued", "delivered", "bounced", "suppressed"]


class EmailEdgeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender_domain: str = Field(min_length=3, max_length=120)
    recipient_email: str = Field(min_length=5, max_length=254)
    subject: str = Field(min_length=1, max_length=240)
    body_text: str = Field(min_length=1, max_length=32000)
    dkim_selector: str = Field(default="s2026", min_length=1, max_length=64)
    mta_sts_mode: MtaStsMode = "enforce"
    reply_webhook_url: Optional[str] = Field(default=None, max_length=512)


class EmailEdgeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    mta_sts_mode: Optional[MtaStsMode] = None
    status_override: Optional[EmailDeliveryStatus] = None


class EmailEdgeInboundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inbound_reply_token: str = Field(min_length=4, max_length=128)
    sender_email: Optional[str] = Field(default=None, max_length=254)
    body_text: str = Field(default="", max_length=32000)


class EmailEdgeInboundResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    matched_dispatch_id: str
    tenant_id: str
    inbound_reply_token: str
    status: str
    verified: bool = True


class EmailEdgeRunResponse(BaseModel):
    schema_version: str = "contracts.download.rpc.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    sender_domain: str
    recipient_email: str
    subject: str
    dkim_selector: str
    mta_sts_mode: str
    dkim_signature_sha256: str
    body_sha256: str
    inbound_reply_token: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class EmailEdgeListResponse(BaseModel):
    schema_version: str = "contracts.download.rpc.v1"
    items: list[EmailEdgeRunResponse]
    total: int
    degraded: bool = False
