"""FastAPI router for R41-F45 (Visual Bounding-Box PDF & Slide Citation Grounding)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    BboxCitationCreateRequest,
    BboxCitationListResponse,
    BboxCitationRunResponse,
    BboxCitationUpdateRequest,
)
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_service import (
    get_bbox_citation_service,
)

router = APIRouter(tags=["R41-F45 Visual Bounding-Box Citations"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=BboxCitationRunResponse, status_code=201)
    async def create_bbox_citation(
        payload: BboxCitationCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BboxCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_bbox_citation_service().create_citation(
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
                detail=sanitize_internal_error("bbox_citations.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def bbox_citation_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_bbox_citation_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=BboxCitationListResponse)
    async def list_bbox_citations(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BboxCitationListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_bbox_citation_service().list_citations(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("bbox_citations.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=BboxCitationRunResponse)
    async def get_bbox_citation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BboxCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_bbox_citation_service().get_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("bbox_citations.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=BboxCitationRunResponse)
    async def update_bbox_citation(
        run_id: str,
        payload: BboxCitationUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BboxCitationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_bbox_citation_service().update_citation(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("bbox_citations.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_bbox_citation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_bbox_citation_service().delete_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("bbox_citations.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_bbox_citation(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_bbox_citation_service().get_citation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_bbox_citation_service().stream_events(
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
                detail=sanitize_internal_error("bbox_citations.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
