"""FastAPI router for R41-F48 (Strict Source-Only Zero-Parametric Audit Mode)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.zero_parametric_audit.strict_source_only_zero_parametric_audit_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ZeroParametricAuditCreateRequest,
    ZeroParametricAuditListResponse,
    ZeroParametricAuditRunResponse,
    ZeroParametricAuditUpdateRequest,
)
from research.zero_parametric_audit.strict_source_only_zero_parametric_audit_mode_service import (
    get_zero_parametric_audit_service,
)

router = APIRouter(tags=["R41-F48 Zero-Parametric Audit Mode"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ZeroParametricAuditRunResponse, status_code=201)
    async def create_zero_parametric_audit(
        payload: ZeroParametricAuditCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ZeroParametricAuditRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_zero_parametric_audit_service().create_audit(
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
                detail=sanitize_internal_error("zero_parametric_audit.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def zero_parametric_audit_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_zero_parametric_audit_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=ZeroParametricAuditListResponse)
    async def list_zero_parametric_audits(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ZeroParametricAuditListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_zero_parametric_audit_service().list_audits(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zero_parametric_audit.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ZeroParametricAuditRunResponse)
    async def get_zero_parametric_audit(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ZeroParametricAuditRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_zero_parametric_audit_service().get_audit(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zero_parametric_audit.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ZeroParametricAuditRunResponse)
    async def update_zero_parametric_audit(
        run_id: str,
        payload: ZeroParametricAuditUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ZeroParametricAuditRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_zero_parametric_audit_service().update_audit(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zero_parametric_audit.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_zero_parametric_audit(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_zero_parametric_audit_service().delete_audit(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zero_parametric_audit.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_zero_parametric_audit(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_zero_parametric_audit_service().get_audit(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_zero_parametric_audit_service().stream_events(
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
                detail=sanitize_internal_error("zero_parametric_audit.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
