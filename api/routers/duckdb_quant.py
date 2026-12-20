"""FastAPI router for R41-F43 (Full-Precision Spreadsheet & DuckDB Quantitative Querying)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.duckdb_quant.full_precision_spreadsheet_duckdb_quantitative_querying_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    DuckdbQuantCreateRequest,
    DuckdbQuantListResponse,
    DuckdbQuantRunResponse,
    DuckdbQuantUpdateRequest,
)
from research.duckdb_quant.full_precision_spreadsheet_duckdb_quantitative_querying_service import (
    get_duckdb_quant_service,
)

router = APIRouter(tags=["R41-F43 DuckDB Quantitative Querying"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=DuckdbQuantRunResponse, status_code=201)
    async def create_duckdb_query(
        payload: DuckdbQuantCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> DuckdbQuantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_duckdb_quant_service().create_query(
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
                detail=sanitize_internal_error("duckdb_quant.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def duckdb_query_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_duckdb_quant_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=DuckdbQuantListResponse)
    async def list_duckdb_queries(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> DuckdbQuantListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_duckdb_quant_service().list_queries(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("duckdb_quant.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=DuckdbQuantRunResponse)
    async def get_duckdb_query(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> DuckdbQuantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_duckdb_quant_service().get_query(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("duckdb_quant.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=DuckdbQuantRunResponse)
    async def update_duckdb_query(
        run_id: str,
        payload: DuckdbQuantUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> DuckdbQuantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_duckdb_quant_service().update_query(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("duckdb_quant.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_duckdb_query(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_duckdb_quant_service().delete_query(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("duckdb_quant.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_duckdb_query(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_duckdb_quant_service().get_query(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_duckdb_quant_service().stream_events(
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
                detail=sanitize_internal_error("duckdb_quant.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
