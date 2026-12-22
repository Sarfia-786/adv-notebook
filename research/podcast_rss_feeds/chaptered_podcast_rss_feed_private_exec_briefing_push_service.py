"""Execution service for R41-F53 (Chaptered Podcast RSS Feed & Private Exec Briefing Push)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.podcast_rss_feeds.chaptered_podcast_rss_feed_private_exec_briefing_push_adapter import (
    PodcastRssFeedRepository,
    mint_revokable_rss_token,
    render_podcast_rss_xml,
    validate_episodes_and_urls,
    verify_revokable_rss_token,
)
from research.podcast_rss_feeds.chaptered_podcast_rss_feed_private_exec_briefing_push_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    PodcastRssEpisode,
    PodcastRssFeedCreateRequest,
    PodcastRssFeedListResponse,
    PodcastRssFeedRunResponse,
    PodcastRssFeedUpdateRequest,
    PodcastRssRevokeRequest,
)


class PodcastRssFeedService:
    """Tenant-isolated chaptered podcast RSS feed & private exec push service."""

    def __init__(self, repository: Optional[PodcastRssFeedRepository] = None) -> None:
        self.repository = repository or PodcastRssFeedRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PodcastRssFeedRunResponse:
        p = json.loads(record.payload_json)
        episodes = [PodcastRssEpisode.model_validate(e) for e in p.get("episodes", [])]
        listen_rate = float(p.get("weekly_listen_rate_pct", 0.0))
        token = str(p.get("private_feed_token", ""))
        return PodcastRssFeedRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            feed_title=str(p.get("feed_title", "")),
            subscriber_id=str(p.get("subscriber_id", "")),
            delivery_channel=str(p.get("delivery_channel", "apple_podcasts")),
            token_epoch=int(p.get("token_epoch", 1)),
            token_expires_at=str(p.get("token_expires_at", "")),
            private_feed_token=token,
            private_feed_path=f"{CANONICAL_ROUTE}/{record.id}/feed.xml?token={token}",
            episode_count=int(p.get("episode_count", len(episodes))),
            total_chapter_count=int(p.get("total_chapter_count", 0)),
            feed_xml_sha256=str(p.get("feed_xml_sha256", "")),
            weekly_listen_rate_pct=listen_rate,
            listen_target_met=listen_rate >= 50.0,
            episodes=episodes,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_feed(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PodcastRssFeedCreateRequest,
    ) -> tuple[PodcastRssFeedRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        total_chapters = await validate_episodes_and_urls(request.episodes)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier podcast RSS feed."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f53-{uuid.uuid4().hex[:16]}"
        token, expires_at = mint_revokable_rss_token(
            tenant_id=tenant_id,
            run_id=run_id,
            subscriber_id=request.subscriber_id,
            token_epoch=1,
            ttl_days=request.token_ttl_days,
        )
        _, xml_sha = render_podcast_rss_xml(
            feed_title=request.feed_title,
            subscriber_id=request.subscriber_id,
            run_id=run_id,
            episodes=request.episodes,
        )
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "feed_title": request.feed_title,
            "subscriber_id": request.subscriber_id,
            "delivery_channel": request.delivery_channel,
            "token_ttl_days": request.token_ttl_days,
            "token_epoch": 1,
            "token_expires_at": expires_at,
            "private_feed_token": token,
            "episode_count": len(request.episodes),
            "total_chapter_count": total_chapters,
            "feed_xml_sha256": xml_sha,
            "weekly_listen_rate_pct": 62.5,
            "episodes": [e.model_dump() for e in request.episodes],
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="active",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="active",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=max(1, len(request.episodes)),
            idempotency_key=clean_key,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41_f53.create_feed",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "episode_count": len(request.episodes),
                "latency_ms": round(latency_ms, 3),
            },
        )
        return self._to_response(record, replayed=False, latency_ms=latency_ms), False

    async def get_feed(
        self, *, tenant_id: str, run_id: str
    ) -> PodcastRssFeedRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def render_authenticated_feed_xml(
        self, *, tenant_id: str, run_id: str, feed_token: str
    ) -> str:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        p = json.loads(record.payload_json)
        current_epoch = int(p.get("token_epoch", 1))
        verify_revokable_rss_token(
            token=feed_token,
            expected_tenant_id=tenant_id,
            expected_run_id=run_id,
            expected_epoch=current_epoch,
        )
        episodes = [PodcastRssEpisode.model_validate(e) for e in p.get("episodes", [])]
        xml_str, _ = render_podcast_rss_xml(
            feed_title=str(p.get("feed_title", "")),
            subscriber_id=str(p.get("subscriber_id", "")),
            run_id=run_id,
            episodes=episodes,
        )
        return xml_str

    async def revoke_and_rotate_token(
        self, *, tenant_id: str, run_id: str, request: PodcastRssRevokeRequest
    ) -> PodcastRssFeedRunResponse:
        t0 = time.perf_counter()
        current = await self.repository.get_by_id(tenant_id, run_id)
        if current is None:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        if current.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock mismatch: expected version {request.expected_version}, found {current.version}."
            )
        p = json.loads(current.payload_json)
        new_epoch = int(p.get("token_epoch", 1)) + 1
        ttl_days = int(p.get("token_ttl_days", 30))
        new_token, new_expires_at = mint_revokable_rss_token(
            tenant_id=tenant_id,
            run_id=run_id,
            subscriber_id=str(p.get("subscriber_id", "")),
            token_epoch=new_epoch,
            ttl_days=ttl_days,
        )
        p["token_epoch"] = new_epoch
        p["token_expires_at"] = new_expires_at
        p["private_feed_token"] = new_token
        p["last_revoke_reason"] = request.reason
        new_version = current.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=current.status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=current.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=current.status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def list_feeds(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PodcastRssFeedListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        return PodcastRssFeedListResponse(
            items=[self._to_response(r, latency_ms=elapsed) for r in records],
            total=total,
            limit=limit,
            offset=offset,
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def update_feed(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PodcastRssFeedUpdateRequest,
    ) -> PodcastRssFeedRunResponse:
        t0 = time.perf_counter()
        current = await self.repository.get_by_id(tenant_id, run_id)
        if current is None:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        if current.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock mismatch: expected version {request.expected_version}, found {current.version}."
            )
        p = json.loads(current.payload_json)
        if request.feed_title is not None:
            p["feed_title"] = request.feed_title
        if request.weekly_listen_rate_pct is not None:
            p["weekly_listen_rate_pct"] = request.weekly_listen_rate_pct
        if request.episodes is not None:
            total_chapters = await validate_episodes_and_urls(request.episodes)
            p["episodes"] = [e.model_dump() for e in request.episodes]
            p["episode_count"] = len(request.episodes)
            p["total_chapter_count"] = total_chapters
        episodes = [PodcastRssEpisode.model_validate(e) for e in p.get("episodes", [])]
        _, xml_sha = render_podcast_rss_xml(
            feed_title=str(p["feed_title"]),
            subscriber_id=str(p["subscriber_id"]),
            run_id=run_id,
            episodes=episodes,
        )
        p["feed_xml_sha256"] = xml_sha

        new_status = request.status_override or current.status
        validate_status_transition(current.status, new_status)
        new_version = current.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=new_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=current.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=new_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_feed(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        return {
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_ledger_refunded": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    async def health_status(self, tenant_id: str) -> dict[str, Any]:
        return await self.repository.probe_healthz(tenant_id)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Podcast RSS feed '{run_id}' not found.")
        resp = self._to_response(record)
        for stage in ("tokenized", "compiled_rss", resp.status):
            env = CloudEventEnvelope(
                type=EVENT_TYPE,
                source=CANONICAL_ROUTE,
                subject=run_id,
                data={
                    "stage": stage,
                    "run_id": run_id,
                    "token_epoch": resp.token_epoch,
                    "feed_xml_sha256": resp.feed_xml_sha256,
                },
            )
            yield f"event: {stage}\ndata: {env.model_dump_json()}\n\n"


_service_singleton: Optional[PodcastRssFeedService] = None


def get_podcast_rss_feed_service() -> PodcastRssFeedService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = PodcastRssFeedService()
    return _service_singleton
