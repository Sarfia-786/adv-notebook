"""FastAPI router for R41-F54 (Live Auto-Syncing Source Connectors)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.live_connectors.live_auto_syncing_source_connectors_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ConnectorCreateRequest,
    ConnectorListResponse,
    ConnectorRunResponse,
    ConnectorSyncRequest,
    ConnectorUpdateRequest,
)
from research.live_connectors.live_auto_syncing_source_connectors_service import (
    get_live_connectors_service,
)

router = APIRouter(tags=["R41-F54 Live Auto-Syncing Source Connectors"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ConnectorRunResponse, status_code=201)
    async def create_live_connector(
        payload: ConnectorCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ConnectorRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_live_connectors_service().create_connector(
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
                detail=sanitize_internal_error("live_connector.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def live_connectors_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().probe_health(auth.tenant_id)
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=ConnectorListResponse)
    async def list_live_connectors(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ConnectorListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().list_connectors(
                tenant_id=auth.tenant_id,
                limit=limit,
                offset=offset,
                status=status,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ConnectorRunResponse)
    async def get_live_connector(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ConnectorRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().get_connector(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.read", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ConnectorRunResponse)
    async def update_live_connector(
        run_id: str,
        payload: ConnectorUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ConnectorRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().update_connector(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.update", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/sync", response_model=ConnectorRunResponse)
    async def sync_live_connector(
        run_id: str,
        payload: ConnectorSyncRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ConnectorRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().sync_connector(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.sync", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_live_connector(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_live_connectors_service().delete_connector(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("live_connector.delete", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_live_connector(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_live_connectors_service().get_connector(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_live_connectors_service().stream_events(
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
                detail=sanitize_internal_error("live_connector.stream", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
