"""FastAPI router for R41-F09 (R22 Authzed ReBAC & Tenant Isolation)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from auth.rebac.r22_authzed_rebac_tenant_isolation_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    RebacCreateRequest,
    RebacEvaluateRequest,
    RebacEvaluateResponse,
    RebacListResponse,
    RebacRunResponse,
    RebacUpdateRequest,
)
from auth.rebac.r22_authzed_rebac_tenant_isolation_service import get_rebac_service
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F09 Authzed ReBAC"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=RebacRunResponse, status_code=201)
    async def evaluate_rebac(
        payload: RebacCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> RebacRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_rebac_service().evaluate_check(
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
                detail=sanitize_internal_error("r22_authzed_rebac.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def rebac_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_rebac_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=RebacListResponse)
    async def list_rebac(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> RebacListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_rebac_service().list_checks(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r22_authzed_rebac.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=RebacRunResponse)
    async def get_rebac(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> RebacRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_rebac_service().get_check(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r22_authzed_rebac.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=RebacRunResponse)
    async def update_rebac(
        run_id: str,
        payload: RebacUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> RebacRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_rebac_service().update_check(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r22_authzed_rebac.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_rebac(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_rebac_service().delete_check(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r22_authzed_rebac.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/evaluate",
        response_model=RebacEvaluateResponse,
    )
    async def evaluate_rebac_access_endpoint(
        run_id: str,
        payload: RebacEvaluateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> RebacEvaluateResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_rebac_service().evaluate_access(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r22_authzed_rebac.evaluate", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_rebac(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_rebac_service().get_check(tenant_id=auth.tenant_id, run_id=run_id)
            return StreamingResponse(
                get_rebac_service().stream_events(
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
                detail=sanitize_internal_error("r22_authzed_rebac.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
