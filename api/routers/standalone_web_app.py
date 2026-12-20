"""FastAPI router for R41-F38 (Standalone Web Application)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from apps.web_shell.standalone_web_application_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    WebManifestVerifyRequest,
    WebManifestVerifyResponse,
    WebSessionCreateRequest,
    WebSessionListResponse,
    WebSessionRunResponse,
    WebSessionUpdateRequest,
)
from apps.web_shell.standalone_web_application_service import (
    get_standalone_web_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F38 Standalone Web Application"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=WebSessionRunResponse, status_code=201)
    async def create_web_session(
        payload: WebSessionCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> WebSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_standalone_web_service().create_session(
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
                detail=sanitize_internal_error("standalone_web_app.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def web_session_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_standalone_web_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=WebSessionListResponse)
    async def list_web_sessions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> WebSessionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_standalone_web_service().list_sessions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("standalone_web_app.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=WebSessionRunResponse)
    async def get_web_session(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> WebSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_standalone_web_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("standalone_web_app.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=WebSessionRunResponse)
    async def update_web_session(
        run_id: str,
        payload: WebSessionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> WebSessionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_standalone_web_service().update_session(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("standalone_web_app.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_web_session(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_standalone_web_service().delete_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("standalone_web_app.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/verify-manifest",
        response_model=WebManifestVerifyResponse,
    )
    async def verify_web_session_manifest(
        run_id: str,
        payload: WebManifestVerifyRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> WebManifestVerifyResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_standalone_web_service().verify_manifest(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "standalone_web_app.verify_manifest", exc
                ),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_web_session(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_standalone_web_service().get_session(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_standalone_web_service().stream_events(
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
                detail=sanitize_internal_error("standalone_web_app.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
