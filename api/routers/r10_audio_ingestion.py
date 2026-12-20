"""FastAPI router for R41-F05 (R10 Local Audio/Meeting Ingestion)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from core.r10.r10_local_audio_meeting_ingestion_schema import (
    CANONICAL_ROUTE,
    AudioIngestionCreateRequest,
    AudioIngestionListResponse,
    AudioIngestionRunResponse,
    AudioIngestionUpdateRequest,
)
from core.r10.r10_local_audio_meeting_ingestion_service import (
    get_audio_ingestion_service,
)
from open_notebook.exceptions import OpenNotebookError

ALIAS_ROUTE = "/api/v2/adv_notebook/audio-ingestion"
router = APIRouter(tags=["R41-F05 Audio Ingestion"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=AudioIngestionRunResponse, status_code=201)
    async def create_audio_ingestion(
        payload: AudioIngestionCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AudioIngestionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_audio_ingestion_service().create_ingestion(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if result.replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r10_audio_ingestion.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def audio_ingestion_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_audio_ingestion_service().repo.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=AudioIngestionListResponse)
    async def list_audio_ingestions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AudioIngestionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_ingestion_service().list_ingestions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r10_audio_ingestion.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=AudioIngestionRunResponse)
    async def get_audio_ingestion(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AudioIngestionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_ingestion_service().get_ingestion(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r10_audio_ingestion.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=AudioIngestionRunResponse)
    async def update_audio_ingestion(
        run_id: str,
        payload: AudioIngestionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AudioIngestionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_ingestion_service().update_policy(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r10_audio_ingestion.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_audio_ingestion(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_ingestion_service().delete_ingestion(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r10_audio_ingestion.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_audio_ingestion(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_audio_ingestion_service().get_ingestion(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_audio_ingestion_service().stream_events(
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
                detail=sanitize_internal_error("r10_audio_ingestion.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
