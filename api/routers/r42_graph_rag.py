"""FastAPI router for R41-F01 (R42 Graph RAG Cross-Notebook Engine)."""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.r42.r42_graph_rag_cross_notebook_engine_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    GraphRagCreateRequest,
    GraphRagListResponse,
    GraphRagRunResponse,
    GraphRagUpdateRequest,
)
from core.r42.r42_graph_rag_cross_notebook_engine_service import get_graph_rag_service
from open_notebook.exceptions import OpenNotebookError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["R41-F01 Graph RAG"])


def _internal_error(action: str, exc: Exception) -> HTTPException:
    correlation_id = uuid.uuid4().hex[:12]
    logger.exception("Graph RAG %s failed [correlation_id=%s]", action, correlation_id)
    return HTTPException(
        status_code=500,
        detail=f"Internal server error during Graph RAG {action} (correlation_id={correlation_id}).",
    )


def _register_routes(prefix: str) -> None:
    @router.post(
        prefix,
        response_model=GraphRagRunResponse,
        status_code=201,
    )
    async def create_graph_rag_run(
        payload: GraphRagCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> GraphRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_graph_rag_service().create_run(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("execution", exc) from exc

    @router.get(f"{prefix}/healthz")
    async def graph_rag_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_graph_rag_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=GraphRagListResponse)
    async def list_graph_rag_runs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> GraphRagListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_graph_rag_service().list_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("list", exc) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=GraphRagRunResponse)
    async def get_graph_rag_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> GraphRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_graph_rag_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("read", exc) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=GraphRagRunResponse)
    async def update_graph_rag_run(
        run_id: str,
        payload: GraphRagUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> GraphRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_graph_rag_service().update_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("update", exc) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_graph_rag_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_graph_rag_service().delete_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("delete", exc) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_graph_rag_events(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_graph_rag_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_graph_rag_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("stream", exc) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
