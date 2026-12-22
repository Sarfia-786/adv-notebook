"""FastAPI router for R41-F37 (Cross-Org Federated Sharing & Data Marketplace)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from enterprise.federation.cross_org_federated_sharing_data_marketplace_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FederationCreateRequest,
    FederationListResponse,
    FederationRunResponse,
    FederationUpdateRequest,
)
from enterprise.federation.cross_org_federated_sharing_data_marketplace_service import (
    get_federation_link_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F37 Cross-Org Federation"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=FederationRunResponse, status_code=201)
    async def create_federation_link(
        payload: FederationCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FederationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_federation_link_service().create_link(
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
                detail=sanitize_internal_error("enterprise_federation.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def federation_link_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_federation_link_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=FederationListResponse)
    async def list_federation_links(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FederationListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_federation_link_service().list_links(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_federation.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=FederationRunResponse)
    async def get_federation_link(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FederationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_federation_link_service().get_link(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_federation.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=FederationRunResponse)
    async def update_federation_link(
        run_id: str,
        payload: FederationUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FederationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_federation_link_service().update_link(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_federation.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_federation_link(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_federation_link_service().delete_link(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_federation.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_federation_link(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_federation_link_service().get_link(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_federation_link_service().stream_events(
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
                detail=sanitize_internal_error("enterprise_federation.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
