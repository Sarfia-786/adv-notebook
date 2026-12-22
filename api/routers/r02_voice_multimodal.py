"""FastAPI router for R41-F29 (R02 Multilingual TTS & R10 Voice Command Mode)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from voice.multimodal.r02_multilingual_tts_r10_voice_command_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    VoiceSessionCreateRequest,
    VoiceSessionListResponse,
    VoiceSessionRunResponse,
    VoiceSessionUpdateRequest,
)
from voice.multimodal.r02_multilingual_tts_r10_voice_command_mode_service import (
    get_voice_multimodal_service,
)

router = APIRouter(tags=["R41-F29 Voice Multimodal"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=VoiceSessionRunResponse, status_code=201)
    async def create_voice_session(
        payload: VoiceSessionCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> VoiceSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_voice_multimodal_service().create_session(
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
                detail=sanitize_internal_error("r02_voice_multimodal.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def voice_session_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_voice_multimodal_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=VoiceSessionListResponse)
    async def list_voice_sessions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> VoiceSessionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_voice_multimodal_service().list_sessions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_voice_multimodal.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=VoiceSessionRunResponse)
    async def get_voice_session(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> VoiceSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_voice_multimodal_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_voice_multimodal.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=VoiceSessionRunResponse)
    async def update_voice_session(
        run_id: str,
        payload: VoiceSessionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> VoiceSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_voice_multimodal_service().update_session(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_voice_multimodal.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_voice_session(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_voice_multimodal_service().delete_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_voice_multimodal.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_voice_session(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_voice_multimodal_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_voice_multimodal_service().stream_events(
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
                detail=sanitize_internal_error("r02_voice_multimodal.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
