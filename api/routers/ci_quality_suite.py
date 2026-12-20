"""FastAPI router for R41-F15 (Automated Contract, Load & Regression CI Suite)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.ci_suite.automated_contract_load_regression_ci_suite_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CiQualityCreateRequest,
    CiQualityListResponse,
    CiQualityRunResponse,
    CiQualityUpdateRequest,
)
from core.ci_suite.automated_contract_load_regression_ci_suite_service import (
    get_ci_quality_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F15 CI Quality Gate"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=CiQualityRunResponse, status_code=201)
    async def create_ci_snapshot(
        payload: CiQualityCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CiQualityRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_ci_quality_service().create_snapshot(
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
                detail=sanitize_internal_error("ci_quality_suite.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def ci_quality_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_ci_quality_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=CiQualityListResponse)
    async def list_ci_snapshots(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CiQualityListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ci_quality_service().list_snapshots(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("ci_quality_suite.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=CiQualityRunResponse)
    async def get_ci_snapshot(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CiQualityRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ci_quality_service().get_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("ci_quality_suite.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=CiQualityRunResponse)
    async def update_ci_snapshot(
        run_id: str,
        payload: CiQualityUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CiQualityRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ci_quality_service().update_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("ci_quality_suite.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_ci_snapshot(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ci_quality_service().delete_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("ci_quality_suite.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_ci_snapshot(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_ci_quality_service().get_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_ci_quality_service().stream_events(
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
                detail=sanitize_internal_error("ci_quality_suite.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
