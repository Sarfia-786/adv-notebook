"""FastAPI router for R41-F59 (Structured Extraction Tables - Lit Review / Due Diligence)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.extraction_tables.extraction_tables_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FEATURE_ID,
    ExtractionGridRequest,
    ExtractionGridResponse,
    ExtractionTableCreateRequest,
    ExtractionTableListResponse,
    ExtractionTableRunResponse,
    ExtractionTableUpdateRequest,
)
from research.extraction_tables.extraction_tables_service import (
    get_extraction_tables_service,
)

router = APIRouter(tags=["R41-F59 Structured Extraction Tables"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ExtractionTableRunResponse, status_code=201)
    async def create_extraction_table(
        payload: ExtractionTableCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExtractionTableRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_extraction_tables_service().create_table(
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
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.create_extraction_table", exc
                ),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def extraction_tables_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            service = get_extraction_tables_service()
            return await service.repository.probe_healthz(auth.tenant_id)
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.extraction_tables_healthz", exc
                ),
            ) from exc

    @router.get(prefix, response_model=ExtractionTableListResponse)
    async def list_extraction_tables(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ExtractionTableListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_extraction_tables_service().list_tables(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.list_extraction_tables", exc
                ),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ExtractionTableRunResponse)
    async def get_extraction_table(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ExtractionTableRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_extraction_tables_service().get_table(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.get_extraction_table", exc
                ),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ExtractionTableRunResponse)
    async def update_extraction_table(
        run_id: str,
        payload: ExtractionTableUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExtractionTableRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_extraction_tables_service().update_table(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.update_extraction_table", exc
                ),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_extraction_table(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_extraction_tables_service().delete_table(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.delete_extraction_table", exc
                ),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/extract", response_model=ExtractionGridResponse)
    async def extract_table_grid(
        run_id: str,
        payload: ExtractionGridRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExtractionGridResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_extraction_tables_service().run_extraction(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.extract_table_grid", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_extraction_table(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_extraction_tables_service().get_table(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_extraction_tables_service().stream_events(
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
                detail=sanitize_internal_error(
                    f"{FEATURE_ID}.stream_extraction_table", exc
                ),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
