"""FastAPI router for R41-F53 (Chaptered Podcast RSS Feed & Private Exec Briefing Push)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.podcast_rss_feeds.chaptered_podcast_rss_feed_private_exec_briefing_push_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FEATURE_ID,
    PodcastRssFeedCreateRequest,
    PodcastRssFeedListResponse,
    PodcastRssFeedRunResponse,
    PodcastRssFeedUpdateRequest,
    PodcastRssRevokeRequest,
)
from research.podcast_rss_feeds.chaptered_podcast_rss_feed_private_exec_briefing_push_service import (
    get_podcast_rss_feed_service,
)

router = APIRouter(tags=["R41-F53 Podcast RSS Feeds"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PodcastRssFeedRunResponse, status_code=201)
    async def create_rss_feed(
        payload: PodcastRssFeedCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastRssFeedRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_podcast_rss_feed_service().create_feed(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.create_rss_feed", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def rss_feed_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_podcast_rss_feed_service().health_status(auth.tenant_id)

    @router.get(prefix, response_model=PodcastRssFeedListResponse)
    async def list_rss_feeds(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PodcastRssFeedListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_rss_feed_service().list_feeds(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.list_rss_feeds", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PodcastRssFeedRunResponse)
    async def get_rss_feed(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PodcastRssFeedRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_rss_feed_service().get_feed(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.get_rss_feed", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/feed.xml")
    async def get_rss_feed_xml(
        run_id: str,
        token: str = Query(..., min_length=10),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> Response:
        try:
            xml_str = (
                await get_podcast_rss_feed_service().render_authenticated_feed_xml(
                    tenant_id=auth.tenant_id, run_id=run_id, feed_token=token
                )
            )
            return Response(
                content=xml_str,
                media_type="application/rss+xml; charset=utf-8",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.get_rss_feed_xml", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/revoke-token", response_model=PodcastRssFeedRunResponse
    )
    async def revoke_rss_feed_token(
        run_id: str,
        payload: PodcastRssRevokeRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastRssFeedRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_rss_feed_service().revoke_and_rotate_token(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.revoke_rss_feed_token", exc
                ),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PodcastRssFeedRunResponse)
    async def update_rss_feed(
        run_id: str,
        payload: PodcastRssFeedUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastRssFeedRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_rss_feed_service().update_feed(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.update_rss_feed", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_rss_feed(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_rss_feed_service().delete_feed(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.delete_rss_feed", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_rss_feed(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_podcast_rss_feed_service().get_feed(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_podcast_rss_feed_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.stream_rss_feed", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
