"""FastAPI router for R41-F13 (R03 CloudEvents & Durable Workflow Bridge)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    WorkflowBridgeCreateRequest,
    WorkflowBridgeListResponse,
    WorkflowBridgeRunResponse,
    WorkflowBridgeUpdateRequest,
)
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_service import (
    get_workflow_bridge_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F13 Workflow Bridge"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=WorkflowBridgeRunResponse, status_code=201)
    async def create_workflow_bridge(
        payload: WorkflowBridgeCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> WorkflowBridgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_workflow_bridge_service().create_bridge(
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
                detail=sanitize_internal_error("r03_workflow_bridge.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def workflow_bridge_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_workflow_bridge_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=WorkflowBridgeListResponse)
    async def list_workflow_bridges(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> WorkflowBridgeListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_workflow_bridge_service().list_bridges(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r03_workflow_bridge.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=WorkflowBridgeRunResponse)
    async def get_workflow_bridge(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> WorkflowBridgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_workflow_bridge_service().get_bridge(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r03_workflow_bridge.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=WorkflowBridgeRunResponse)
    async def update_workflow_bridge(
        run_id: str,
        payload: WorkflowBridgeUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> WorkflowBridgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_workflow_bridge_service().update_bridge(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r03_workflow_bridge.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_workflow_bridge(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_workflow_bridge_service().delete_bridge(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r03_workflow_bridge.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_workflow_bridge(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_workflow_bridge_service().get_bridge(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_workflow_bridge_service().stream_events(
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
                detail=sanitize_internal_error("r03_workflow_bridge.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
