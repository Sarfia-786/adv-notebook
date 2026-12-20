"""FastAPI router for R41-F57: Source-Change Diff Alerts & Automated Brief Re-Synthesis."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.source_diff_alerts.source_diff_alerts_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SourceDiffActionRequest,
    SourceDiffActionResponse,
    SourceDiffCreateRequest,
    SourceDiffListResponse,
    SourceDiffRunResponse,
    SourceDiffUpdateRequest,
)
from research.source_diff_alerts.source_diff_alerts_service import (
    get_source_diff_alerts_service,
)

router = APIRouter(tags=["R41-F57 Source Diff Alerts"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SourceDiffRunResponse, status_code=201)
    async def create_source_diff_alert(
        payload: SourceDiffCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SourceDiffRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_source_diff_alerts_service().create_diff_alert(
                tenant_id=auth.tenant_id,
                request=payload,
                idempotency_key=idempotency_key,
            )
            if result.replayed:
                response.status_code = 200
            return result
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def source_diff_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_diff_alerts_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=SourceDiffListResponse)
    async def list_source_diff_alerts(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SourceDiffListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_diff_alerts_service().list_diff_alerts(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SourceDiffRunResponse)
    async def get_source_diff_alert(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SourceDiffRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_diff_alerts_service().get_diff_alert(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SourceDiffRunResponse)
    async def update_source_diff_alert(
        run_id: str,
        payload: SourceDiffUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SourceDiffRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_diff_alerts_service().update_diff_alert(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_source_diff_alert(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_source_diff_alerts_service().delete_diff_alert(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/diff", response_model=SourceDiffActionResponse)
    async def run_source_diff_action(
        run_id: str,
        payload: SourceDiffActionRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SourceDiffActionResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_diff_alerts_service().evaluate_diff(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_diff_alerts.diff", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_source_diff_alert(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_source_diff_alerts_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
