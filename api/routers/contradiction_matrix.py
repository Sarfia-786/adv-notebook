"""FastAPI router for R41-F47 (Automated Contradiction, Consensus & Bias Matrix)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ContradictionMatrixCreateRequest,
    ContradictionMatrixListResponse,
    ContradictionMatrixRunResponse,
    ContradictionMatrixUpdateRequest,
)
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_service import (
    get_contradiction_matrix_service,
)

router = APIRouter(tags=["R41-F47 Contradiction & Consensus Matrix"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ContradictionMatrixRunResponse, status_code=201)
    async def create_contradiction_matrix(
        payload: ContradictionMatrixCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ContradictionMatrixRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_contradiction_matrix_service().create_matrix(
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
                detail=sanitize_internal_error("contradiction_matrix.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def contradiction_matrix_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_contradiction_matrix_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=ContradictionMatrixListResponse)
    async def list_contradiction_matrices(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ContradictionMatrixListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_contradiction_matrix_service().list_matrices(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("contradiction_matrix.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ContradictionMatrixRunResponse)
    async def get_contradiction_matrix(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ContradictionMatrixRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_contradiction_matrix_service().get_matrix(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("contradiction_matrix.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ContradictionMatrixRunResponse)
    async def update_contradiction_matrix(
        run_id: str,
        payload: ContradictionMatrixUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ContradictionMatrixRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_contradiction_matrix_service().update_matrix(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("contradiction_matrix.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_contradiction_matrix(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_contradiction_matrix_service().delete_matrix(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("contradiction_matrix.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_contradiction_matrix(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_contradiction_matrix_service().get_matrix(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_contradiction_matrix_service().stream_events(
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
                detail=sanitize_internal_error("contradiction_matrix.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
