"""FastAPI router for R41-F24 (R01 Deterministic PDF & Branded Report Export)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from export.pdf.r01_deterministic_pdf_branded_report_export_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PdfExportCreateRequest,
    PdfExportListResponse,
    PdfExportRunResponse,
    PdfExportUpdateRequest,
)
from export.pdf.r01_deterministic_pdf_branded_report_export_service import (
    get_pdf_export_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F24 Deterministic PDF Export"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PdfExportRunResponse, status_code=201)
    async def create_pdf_export(
        payload: PdfExportCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PdfExportRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_pdf_export_service().create_export(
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
                status_code=500, detail="PDF export create failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def pdf_export_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_pdf_export_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=PdfExportListResponse)
    async def list_pdf_exports(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PdfExportListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_export_service().list_exports(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export list failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PdfExportRunResponse)
    async def get_pdf_export(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PdfExportRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_export_service().get_export(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export read failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/download")
    async def download_pdf_export(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> Response:
        try:
            pdf_bytes, filename = await get_pdf_export_service().get_export_pdf_bytes(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={
                    **NO_STORE_HEADERS,
                    "Content-Disposition": f'attachment; filename="{filename}"',
                },
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export download failed."
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PdfExportRunResponse)
    async def update_pdf_export(
        run_id: str,
        payload: PdfExportUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PdfExportRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_export_service().update_export(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_pdf_export(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pdf_export_service().delete_export(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_pdf_export(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_pdf_export_service().get_export(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_pdf_export_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="PDF export stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
