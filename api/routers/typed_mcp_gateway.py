"""FastAPI router for R41-F12 (Typed MCP Server & Tool-Schema Contract)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from api.mcp.typed_mcp_server_tool_schema_contract_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    McpInvocationCreateRequest,
    McpInvocationListResponse,
    McpInvocationRunResponse,
    McpInvocationUpdateRequest,
    McpToolInvokeRequest,
    McpToolInvokeResponse,
)
from api.mcp.typed_mcp_server_tool_schema_contract_service import (
    get_mcp_gateway_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F12 MCP Gateway"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=McpInvocationRunResponse, status_code=201)
    async def invoke_mcp_tool(
        payload: McpInvocationCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpInvocationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_mcp_gateway_service().invoke_tool(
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
                detail=sanitize_internal_error("typed_mcp_gateway.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def mcp_gateway_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_mcp_gateway_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=McpInvocationListResponse)
    async def list_mcp_invocations(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> McpInvocationListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mcp_gateway_service().list_invocations(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("typed_mcp_gateway.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=McpInvocationRunResponse)
    async def get_mcp_invocation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> McpInvocationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mcp_gateway_service().get_invocation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("typed_mcp_gateway.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=McpInvocationRunResponse)
    async def decide_mcp_approval(
        run_id: str,
        payload: McpInvocationUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpInvocationRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mcp_gateway_service().decide_approval(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("typed_mcp_gateway.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_mcp_invocation(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mcp_gateway_service().delete_invocation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("typed_mcp_gateway.op_5", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/invoke", response_model=McpToolInvokeResponse)
    async def invoke_mcp_tool_for_run(
        run_id: str,
        payload: McpToolInvokeRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpToolInvokeResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mcp_gateway_service().invoke_tool(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                request=payload,
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("typed_mcp_gateway.op_7", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_mcp_invocation(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_mcp_gateway_service().get_invocation(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_mcp_gateway_service().stream_events(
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
                detail=sanitize_internal_error("typed_mcp_gateway.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
