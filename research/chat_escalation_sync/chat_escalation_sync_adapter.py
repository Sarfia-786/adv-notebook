"""SurrealDB repository and R08 chat bundle ingest adapter for R41-F67."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.chat_escalation_sync.chat_escalation_sync_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ChatMessageItem,
)


def ingest_r08_chat_bundle(
    *,
    run_id: str,
    tenant_id: str,
    chat_thread_id: str,
    inherited_acl_roles: list[str],
    max_inline_bytes: int,
    messages: list[ChatMessageItem],
) -> dict[str, Any]:
    """Ingest an R08 chat bundle with R22 ACL preservation and attachment URI offloading."""
    acl_roles = list(dict.fromkeys(r.strip() for r in inherited_acl_roles if r.strip()))

    seen_message_ids: set[str] = set()
    dedup_messages: list[ChatMessageItem] = []
    for msg in messages:
        if msg.message_id in seen_message_ids:
            continue
        seen_message_ids.add(msg.message_id)
        dedup_messages.append(msg)

    seen_attachment_ids: set[str] = set()
    inline_attachment_ids: list[str] = []
    uri_ref_attachments: list[dict[str, Any]] = []

    for msg in dedup_messages:
        for att in msg.attachments:
            if att.attachment_id in seen_attachment_ids:
                continue
            seen_attachment_ids.add(att.attachment_id)
            if att.size_bytes <= max_inline_bytes:
                inline_attachment_ids.append(att.attachment_id)
            else:
                uri_ref_attachments.append(
                    {
                        "attachment_id": att.attachment_id,
                        "uri": att.uri,
                        "size_bytes": att.size_bytes,
                    }
                )

    unique_senders = sorted({msg.sender_id for msg in dedup_messages})
    canonical_payload = {
        "chat_thread_id": chat_thread_id,
        "inherited_acl_roles": acl_roles,
        "max_inline_bytes": max_inline_bytes,
        "messages": [
            {
                "message_id": msg.message_id,
                "sender_id": msg.sender_id,
                "text": msg.text,
                "attachments": [
                    {
                        "attachment_id": att.attachment_id,
                        "uri": att.uri,
                        "size_bytes": att.size_bytes,
                    }
                    for att in msg.attachments
                ],
            }
            for msg in dedup_messages
        ],
        "inline_attachment_ids": inline_attachment_ids,
        "uri_ref_attachments": uri_ref_attachments,
    }
    bundle_sha256 = sha256_hex(json.dumps(canonical_payload, sort_keys=True))

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "chat_thread_id": chat_thread_id,
        "inherited_acl_roles": acl_roles,
        "message_count": len(dedup_messages),
        "unique_senders": unique_senders,
        "inline_attachment_ids": inline_attachment_ids,
        "uri_ref_attachments": uri_ref_attachments,
        "bundle_sha256": bundle_sha256,
    }


class ChatEscalationSyncRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F67."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
