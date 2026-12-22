"""FastAPI router for R41-F46 (Video/Audio Source Timestamp Citations)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.media_timestamps.video_audio_source_timestamp_citations_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    MediaTimestampCreateRequest,
    MediaTimestampListResponse,
    MediaTimestampRunResponse,
    MediaTimestampUpdateRequest,
)
from research.media_timestamps.video_audio_source_timestamp_citations_service import (
    get_media_timestamp_service,
)

router = APIRouter(tags=["R41-F46 Media Timestamp Citations"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MediaTimestampRunResponse, status_code=201)
    async def create_media_timestamp(
        payload: MediaTimestampCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MediaTimestampRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_media_timestamp_service().create_citation(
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
                detail=sanitize_internal_error("media_timestamps.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def media_timestamp_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_media_timestamp_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=MediaTimestampListResponse)
    async def list_media_timestamps(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MediaTimestampListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_media_timestamp_service().list_citations(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("media_timestamps.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MediaTimestampRunResponse)
    async def get_media_timestamp(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MediaTimestampRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_media_timestamp_service().get_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("media_timestamps.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MediaTimestampRunResponse)
    async def update_media_timestamp(
        run_id: str,
        payload: MediaTimestampUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MediaTimestampRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_media_timestamp_service().update_citation(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("media_timestamps.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_media_timestamp(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_media_timestamp_service().delete_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("media_timestamps.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_media_timestamp(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_media_timestamp_service().get_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_media_timestamp_service().stream_events(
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
                detail=sanitize_internal_error("media_timestamps.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
