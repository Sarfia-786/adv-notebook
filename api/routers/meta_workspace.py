"""FastAPI router for R41-F44 (Cross-Notebook Federated Synthesis & Meta-Workspaces)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FederatedSynthesizeRequest,
    FederatedSynthesizeResponse,
    MetaWorkspaceCreateRequest,
    MetaWorkspaceListResponse,
    MetaWorkspaceRunResponse,
    MetaWorkspaceUpdateRequest,
)
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_service import (
    get_meta_workspace_service,
)

router = APIRouter(tags=["R41-F44 Cross-Notebook Meta-Workspaces"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MetaWorkspaceRunResponse, status_code=201)
    async def create_meta_workspace(
        payload: MetaWorkspaceCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MetaWorkspaceRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_meta_workspace_service().create_workspace(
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
                detail=sanitize_internal_error("meta_workspace.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def meta_workspace_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_meta_workspace_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=MetaWorkspaceListResponse)
    async def list_meta_workspaces(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MetaWorkspaceListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meta_workspace_service().list_workspaces(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meta_workspace.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MetaWorkspaceRunResponse)
    async def get_meta_workspace(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MetaWorkspaceRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meta_workspace_service().get_workspace(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meta_workspace.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MetaWorkspaceRunResponse)
    async def update_meta_workspace(
        run_id: str,
        payload: MetaWorkspaceUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MetaWorkspaceRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meta_workspace_service().update_workspace(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meta_workspace.op_4", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/synthesize", response_model=FederatedSynthesizeResponse
    )
    async def synthesize_meta_workspace(
        run_id: str,
        payload: FederatedSynthesizeRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FederatedSynthesizeResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meta_workspace_service().synthesize_federated(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meta_workspace.synthesize", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_meta_workspace(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meta_workspace_service().delete_workspace(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meta_workspace.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_meta_workspace(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_meta_workspace_service().get_workspace(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_meta_workspace_service().stream_events(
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
                detail=sanitize_internal_error("meta_workspace.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
