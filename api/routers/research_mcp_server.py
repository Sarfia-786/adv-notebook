"""FastAPI router for R41-F73: Production Research-Notebook MCP Server for Agents."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.research_mcp_server.research_mcp_server_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    McpServerCreateRequest,
    McpServerListResponse,
    McpServerRunResponse,
    McpServerUpdateRequest,
    McpToolInvokeRequest,
    McpToolInvokeResponse,
)
from research.research_mcp_server.research_mcp_server_service import (
    get_research_mcp_server_service,
)

router = APIRouter(tags=["R41-F73 Research MCP Server"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=McpServerRunResponse, status_code=201)
    async def create_research_mcp_server(
        payload: McpServerCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpServerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_research_mcp_server_service().create_server(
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
                detail=sanitize_internal_error("research_mcp_server.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def research_mcp_server_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_mcp_server_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=McpServerListResponse)
    async def list_research_mcp_servers(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> McpServerListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_mcp_server_service().list_servers(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=McpServerRunResponse)
    async def get_research_mcp_server(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> McpServerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_mcp_server_service().get_server(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=McpServerRunResponse)
    async def update_research_mcp_server(
        run_id: str,
        payload: McpServerUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpServerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_mcp_server_service().update_server(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_research_mcp_server(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_research_mcp_server_service().delete_server(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/invoke", response_model=McpToolInvokeResponse)
    async def invoke_research_mcp_tool(
        run_id: str,
        payload: McpToolInvokeRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> McpToolInvokeResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_mcp_server_service().invoke_tool(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_mcp_server.invoke", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_research_mcp_server(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_research_mcp_server_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
