"""FastAPI router for R41-F68: Sovereign Air-Gapped & Open-Weight Local Mode (R38)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.sovereign_local_mode.sovereign_local_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SovereignAuditRequest,
    SovereignAuditResponse,
    SovereignLocalCreateRequest,
    SovereignLocalListResponse,
    SovereignLocalRunResponse,
    SovereignLocalUpdateRequest,
)
from research.sovereign_local_mode.sovereign_local_mode_service import (
    get_sovereign_local_mode_service,
)

router = APIRouter(tags=["R41-F68 Sovereign Local Mode"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SovereignLocalRunResponse, status_code=201)
    async def create_sovereign_local_mode(
        payload: SovereignLocalCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SovereignLocalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_sovereign_local_mode_service().create_run(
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
                detail=sanitize_internal_error("sovereign_local_mode.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def sovereign_local_mode_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_local_mode_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=SovereignLocalListResponse)
    async def list_sovereign_local_modes(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SovereignLocalListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_local_mode_service().list_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SovereignLocalRunResponse)
    async def get_sovereign_local_mode(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SovereignLocalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_local_mode_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SovereignLocalRunResponse)
    async def update_sovereign_local_mode(
        run_id: str,
        payload: SovereignLocalUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SovereignLocalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_local_mode_service().update_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_sovereign_local_mode(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_sovereign_local_mode_service().delete_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/audit", response_model=SovereignAuditResponse)
    async def audit_sovereign_local_mode(
        run_id: str,
        payload: SovereignAuditRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SovereignAuditResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_local_mode_service().audit_policy(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_local_mode.audit", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_sovereign_local_mode(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_sovereign_local_mode_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
