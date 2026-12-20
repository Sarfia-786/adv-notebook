"""FastAPI router for R41-F26 (R25 Branded Email Edge & Inbound Reply Pipe)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from comms.email.r25_branded_email_edge_inbound_reply_pipe_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    EmailEdgeCreateRequest,
    EmailEdgeInboundRequest,
    EmailEdgeInboundResponse,
    EmailEdgeListResponse,
    EmailEdgeRunResponse,
    EmailEdgeUpdateRequest,
)
from comms.email.r25_branded_email_edge_inbound_reply_pipe_service import (
    get_email_edge_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F26 Branded Email Edge"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=EmailEdgeRunResponse, status_code=201)
    async def create_email_dispatch(
        payload: EmailEdgeCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EmailEdgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_email_edge_service().create_dispatch(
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
                detail=sanitize_internal_error("r25_email_edge.op_1", exc),
            ) from exc

    @router.post(f"{prefix}/inbound", response_model=EmailEdgeInboundResponse)
    async def verify_inbound_reply(
        payload: EmailEdgeInboundRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EmailEdgeInboundResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_email_edge_service().verify_inbound_reply(
                tenant_id=auth.tenant_id,
                request=payload,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r25_email_edge.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def email_dispatch_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_email_edge_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=EmailEdgeListResponse)
    async def list_email_dispatches(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> EmailEdgeListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_email_edge_service().list_dispatches(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r25_email_edge.op_3", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=EmailEdgeRunResponse)
    async def get_email_dispatch(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> EmailEdgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_email_edge_service().get_dispatch(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r25_email_edge.op_4", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=EmailEdgeRunResponse)
    async def update_email_dispatch(
        run_id: str,
        payload: EmailEdgeUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EmailEdgeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_email_edge_service().update_dispatch(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r25_email_edge.op_5", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_email_dispatch(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_email_edge_service().delete_dispatch(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r25_email_edge.op_6", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_email_dispatch(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_email_edge_service().get_dispatch(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_email_edge_service().stream_events(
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
                detail=sanitize_internal_error("r25_email_edge.op_7", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
