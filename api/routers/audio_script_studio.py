"""FastAPI router for R41-F49 (Script-Editable Multi-Speaker Audio Overview Studio)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.audio_script_studio.script_editable_multi_speaker_audio_overview_studio_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    AudioScriptCreateRequest,
    AudioScriptListResponse,
    AudioScriptRunResponse,
    AudioScriptUpdateRequest,
)
from research.audio_script_studio.script_editable_multi_speaker_audio_overview_studio_service import (
    get_audio_script_studio_service,
)

router = APIRouter(tags=["R41-F49 Audio Script Studio"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=AudioScriptRunResponse, status_code=201)
    async def create_audio_script(
        payload: AudioScriptCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AudioScriptRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_audio_script_studio_service().create_script(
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
                detail=sanitize_internal_error("audio_script_studio.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def audio_script_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_audio_script_studio_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=AudioScriptListResponse)
    async def list_audio_scripts(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AudioScriptListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_script_studio_service().list_scripts(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("audio_script_studio.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=AudioScriptRunResponse)
    async def get_audio_script(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AudioScriptRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_script_studio_service().get_script(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("audio_script_studio.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=AudioScriptRunResponse)
    async def update_audio_script(
        run_id: str,
        payload: AudioScriptUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AudioScriptRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_script_studio_service().update_script(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("audio_script_studio.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_audio_script(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_audio_script_studio_service().delete_script(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("audio_script_studio.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_audio_script(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_audio_script_studio_service().get_script(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_audio_script_studio_service().stream_events(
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
                detail=sanitize_internal_error("audio_script_studio.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
