"""FastAPI router for R41-F40 (Final Platform Integration — P6 StrataIQ)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from packages.platform_adapter.final_platform_integration_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PlatformBindingCreateRequest,
    PlatformBindingListResponse,
    PlatformBindingRunResponse,
    PlatformBindingUpdateRequest,
)
from packages.platform_adapter.final_platform_integration_service import (
    get_platform_p6_service,
)

router = APIRouter(tags=["R41-F40 Final Platform Integration (P6)"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PlatformBindingRunResponse, status_code=201)
    async def create_platform_binding(
        payload: PlatformBindingCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PlatformBindingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_platform_p6_service().create_binding(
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
                detail=sanitize_internal_error("platform_p6_integration.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def platform_binding_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_platform_p6_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=PlatformBindingListResponse)
    async def list_platform_bindings(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PlatformBindingListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_platform_p6_service().list_bindings(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("platform_p6_integration.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PlatformBindingRunResponse)
    async def get_platform_binding(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PlatformBindingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_platform_p6_service().get_binding(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("platform_p6_integration.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PlatformBindingRunResponse)
    async def update_platform_binding(
        run_id: str,
        payload: PlatformBindingUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PlatformBindingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_platform_p6_service().update_binding(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("platform_p6_integration.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_platform_binding(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_platform_p6_service().delete_binding(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("platform_p6_integration.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_platform_binding(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_platform_p6_service().get_binding(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_platform_p6_service().stream_events(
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
                detail=sanitize_internal_error("platform_p6_integration.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
