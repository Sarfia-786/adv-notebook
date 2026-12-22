"""FastAPI router for R41-F10 (R38 Unified AI Router & DLP Guardrails)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from ai.router.r38_unified_ai_router_dlp_guardrails_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    AiRouteEvaluateRequest,
    AiRouteEvaluateResponse,
    AiRouterCreateRequest,
    AiRouterListResponse,
    AiRouterRunResponse,
    AiRouterUpdateRequest,
)
from ai.router.r38_unified_ai_router_dlp_guardrails_service import get_ai_router_service
from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F10 AI Router & DLP"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=AiRouterRunResponse, status_code=201)
    async def create_ai_route(
        payload: AiRouterCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AiRouterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_ai_router_service().create_route(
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
                detail=sanitize_internal_error("r38_ai_router_dlp.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def ai_router_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_ai_router_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=AiRouterListResponse)
    async def list_ai_routes(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AiRouterListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ai_router_service().list_routes(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r38_ai_router_dlp.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=AiRouterRunResponse)
    async def get_ai_route(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> AiRouterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ai_router_service().get_route(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r38_ai_router_dlp.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=AiRouterRunResponse)
    async def update_ai_route(
        run_id: str,
        payload: AiRouterUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AiRouterRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ai_router_service().update_route(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r38_ai_router_dlp.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_ai_route(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ai_router_service().delete_route(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r38_ai_router_dlp.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/route",
        response_model=AiRouteEvaluateResponse,
    )
    async def route_ai_request(
        run_id: str,
        payload: AiRouteEvaluateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> AiRouteEvaluateResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_ai_router_service().route_and_scan(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r38_ai_router_dlp.route", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_ai_route(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_ai_router_service().get_route(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_ai_router_service().stream_events(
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
                detail=sanitize_internal_error("r38_ai_router_dlp.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
