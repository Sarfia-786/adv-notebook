"""FastAPI router for R41-F77: Native Offline Desktop Studio (Tauri + Local Models)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.offline_desktop_studio.offline_desktop_studio_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    OfflineDesktopCreateRequest,
    OfflineDesktopListResponse,
    OfflineDesktopRunResponse,
    OfflineDesktopUpdateRequest,
    OfflineSyncRequest,
    OfflineSyncResponse,
)
from research.offline_desktop_studio.offline_desktop_studio_service import (
    get_offline_desktop_studio_service,
)

router = APIRouter(tags=["R41-F77 Offline Desktop Studio"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=OfflineDesktopRunResponse, status_code=201)
    async def create_offline_desktop_studio(
        payload: OfflineDesktopCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OfflineDesktopRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_offline_desktop_studio_service().create_studio(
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
                detail=sanitize_internal_error("offline_desktop_studio.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def offline_desktop_studio_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_offline_desktop_studio_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=OfflineDesktopListResponse)
    async def list_offline_desktop_studios(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> OfflineDesktopListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_offline_desktop_studio_service().list_studios(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=OfflineDesktopRunResponse)
    async def get_offline_desktop_studio(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> OfflineDesktopRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_offline_desktop_studio_service().get_studio(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=OfflineDesktopRunResponse)
    async def update_offline_desktop_studio(
        run_id: str,
        payload: OfflineDesktopUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OfflineDesktopRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_offline_desktop_studio_service().update_studio(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_offline_desktop_studio(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_offline_desktop_studio_service().delete_studio(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/sync", response_model=OfflineSyncResponse)
    async def sync_offline_desktop_studio(
        run_id: str,
        payload: OfflineSyncRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OfflineSyncResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_offline_desktop_studio_service().sync_vault(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("offline_desktop_studio.sync", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_offline_desktop_studio(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_offline_desktop_studio_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
