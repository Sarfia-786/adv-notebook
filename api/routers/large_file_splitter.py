"""FastAPI router for R41-F42 (Large-File Streaming Splitter & R34 OCR Bridge)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FileSplitRequest,
    FileSplitResponse,
    LargeFileSplitterCreateRequest,
    LargeFileSplitterListResponse,
    LargeFileSplitterRunResponse,
    LargeFileSplitterUpdateRequest,
)
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_service import (
    get_large_file_splitter_service,
)

router = APIRouter(tags=["R41-F42 Large-File Streaming Splitter"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=LargeFileSplitterRunResponse, status_code=201)
    async def create_splitter_job(
        payload: LargeFileSplitterCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LargeFileSplitterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_large_file_splitter_service().create_job(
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
                detail=sanitize_internal_error("large_file_splitter.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def splitter_job_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_large_file_splitter_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=LargeFileSplitterListResponse)
    async def list_splitter_jobs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LargeFileSplitterListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_large_file_splitter_service().list_jobs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("large_file_splitter.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=LargeFileSplitterRunResponse)
    async def get_splitter_job(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LargeFileSplitterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_large_file_splitter_service().get_job(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("large_file_splitter.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=LargeFileSplitterRunResponse)
    async def update_splitter_job(
        run_id: str,
        payload: LargeFileSplitterUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LargeFileSplitterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_large_file_splitter_service().update_job(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("large_file_splitter.op_4", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/split", response_model=FileSplitResponse)
    async def split_splitter_job(
        run_id: str,
        payload: FileSplitRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FileSplitResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_large_file_splitter_service().split_file_batches(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("large_file_splitter.split", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_splitter_job(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_large_file_splitter_service().delete_job(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("large_file_splitter.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_splitter_job(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_large_file_splitter_service().get_job(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_large_file_splitter_service().stream_events(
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
                detail=sanitize_internal_error("large_file_splitter.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
