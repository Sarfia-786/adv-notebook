"""FastAPI router for R41-F50 (Interactive Live-Interruption Podcast Mode)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.interactive_podcast.interactive_live_interruption_podcast_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    BargeInRequest,
    BargeInResponse,
    InteractivePodcastCreateRequest,
    InteractivePodcastListResponse,
    InteractivePodcastRunResponse,
    InteractivePodcastUpdateRequest,
)
from research.interactive_podcast.interactive_live_interruption_podcast_mode_service import (
    get_interactive_podcast_service,
)

router = APIRouter(tags=["R41-F50 Interactive Live-Interruption Podcast"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=InteractivePodcastRunResponse, status_code=201)
    async def create_interactive_podcast(
        payload: InteractivePodcastCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> InteractivePodcastRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_interactive_podcast_service().create_session(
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
                detail=sanitize_internal_error("interactive_podcast.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def interactive_podcast_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_interactive_podcast_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=InteractivePodcastListResponse)
    async def list_interactive_podcasts(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> InteractivePodcastListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_interactive_podcast_service().list_sessions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("interactive_podcast.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=InteractivePodcastRunResponse)
    async def get_interactive_podcast(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> InteractivePodcastRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_interactive_podcast_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("interactive_podcast.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=InteractivePodcastRunResponse)
    async def update_interactive_podcast(
        run_id: str,
        payload: InteractivePodcastUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> InteractivePodcastRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_interactive_podcast_service().update_session(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("interactive_podcast.op_4", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/barge-in", response_model=BargeInResponse)
    async def barge_in_interactive_podcast(
        run_id: str,
        payload: BargeInRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BargeInResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_interactive_podcast_service().handle_barge_in(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("interactive_podcast.barge_in", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_interactive_podcast(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_interactive_podcast_service().delete_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("interactive_podcast.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_interactive_podcast(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_interactive_podcast_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_interactive_podcast_service().stream_events(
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
                detail=sanitize_internal_error("interactive_podcast.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
