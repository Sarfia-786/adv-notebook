"""FastAPI router for R41-F04 (Clickable R01 PDF Bounding Citations)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.clickable.clickable_r01_pdf_bounding_citations_schema import (
    CANONICAL_ROUTE,
    PdfCitationCreateRequest,
    PdfCitationListResponse,
    PdfCitationRunResponse,
    PdfCitationUpdateRequest,
)
from core.clickable.clickable_r01_pdf_bounding_citations_service import (
    get_pdf_citation_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

ALIAS_ROUTE = "/api/v2/adv_notebook/pdf-citations"
router = APIRouter(tags=["R41-F04 PDF Citations"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PdfCitationRunResponse, status_code=201)
    async def create_pdf_citation(
        payload: PdfCitationCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PdfCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_pdf_citation_service().create_extraction(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if result.replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("clickable_pdf_citations.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def pdf_citation_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_pdf_citation_service().repo.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=PdfCitationListResponse)
    async def list_pdf_citations(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PdfCitationListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_citation_service().list_extractions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("clickable_pdf_citations.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PdfCitationRunResponse)
    async def get_pdf_citation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PdfCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_citation_service().get_extraction(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("clickable_pdf_citations.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PdfCitationRunResponse)
    async def update_pdf_citation(
        run_id: str,
        payload: PdfCitationUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PdfCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_citation_service().update_verification(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("clickable_pdf_citations.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_pdf_citation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_citation_service().delete_extraction(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("clickable_pdf_citations.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_pdf_citation(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_pdf_citation_service().get_extraction(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_pdf_citation_service().stream_events(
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
                detail=sanitize_internal_error("clickable_pdf_citations.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
