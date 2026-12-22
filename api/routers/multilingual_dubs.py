"""FastAPI router for R41-F51 (Multilingual 646-Language Dubbed Audio Briefs)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.multilingual_dubs.multilingual_646_language_dubbed_audio_briefs_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    MultilingualDubCreateRequest,
    MultilingualDubListResponse,
    MultilingualDubRunResponse,
    MultilingualDubUpdateRequest,
    VerifyConsentRequest,
    VerifyConsentResponse,
)
from research.multilingual_dubs.multilingual_646_language_dubbed_audio_briefs_service import (
    get_multilingual_dubs_service,
)

router = APIRouter(tags=["R41-F51 Multilingual Dubs"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MultilingualDubRunResponse, status_code=201)
    async def create_multilingual_dub(
        payload: MultilingualDubCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MultilingualDubRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_multilingual_dubs_service().create_dub(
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
                detail=sanitize_internal_error("multilingual_dub.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def multilingual_dub_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().probe_healthz(auth.tenant_id)
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=MultilingualDubListResponse)
    async def list_multilingual_dubs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MultilingualDubListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().list_dubs(
                tenant_id=auth.tenant_id,
                limit=limit,
                offset=offset,
                status=status,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MultilingualDubRunResponse)
    async def get_multilingual_dub(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MultilingualDubRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().get_dub(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.read", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MultilingualDubRunResponse)
    async def update_multilingual_dub(
        run_id: str,
        payload: MultilingualDubUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MultilingualDubRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().update_dub(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_multilingual_dub(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().delete_dub(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/verify-consent",
        response_model=VerifyConsentResponse,
    )
    async def verify_multilingual_dub_consent(
        run_id: str,
        payload: VerifyConsentRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> VerifyConsentResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multilingual_dubs_service().verify_consent(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multilingual_dub.verify_consent", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_multilingual_dub(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_multilingual_dubs_service().get_dub(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_multilingual_dubs_service().stream_events(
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
                detail=sanitize_internal_error("multilingual_dub.stream", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
