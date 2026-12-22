"""FastAPI router for R41-F35 (Self-Optimizing Autonomous Domain Agent v2)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from ai.autonomous_v2.self_optimizing_autonomous_domain_agent_v2_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    AutonomousAgentCreateRequest,
    AutonomousAgentListResponse,
    AutonomousAgentRunResponse,
    AutonomousAgentUpdateRequest,
)
from ai.autonomous_v2.self_optimizing_autonomous_domain_agent_v2_service import (
    get_autonomous_agent_v2_service,
)
from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F35 Autonomous Agent v2"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=AutonomousAgentRunResponse, status_code=201)
    async def create_autonomous_run(
        payload: AutonomousAgentCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AutonomousAgentRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_autonomous_agent_v2_service().create_run(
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
                detail=sanitize_internal_error("autonomous_v2.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def autonomous_run_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_autonomous_agent_v2_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=AutonomousAgentListResponse)
    async def list_autonomous_runs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AutonomousAgentListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_autonomous_agent_v2_service().list_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("autonomous_v2.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=AutonomousAgentRunResponse)
    async def get_autonomous_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AutonomousAgentRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_autonomous_agent_v2_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("autonomous_v2.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=AutonomousAgentRunResponse)
    async def update_autonomous_run(
        run_id: str,
        payload: AutonomousAgentUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AutonomousAgentRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_autonomous_agent_v2_service().update_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("autonomous_v2.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_autonomous_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_autonomous_agent_v2_service().delete_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("autonomous_v2.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_autonomous_run(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_autonomous_agent_v2_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_autonomous_agent_v2_service().stream_events(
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
                detail=sanitize_internal_error("autonomous_v2.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
