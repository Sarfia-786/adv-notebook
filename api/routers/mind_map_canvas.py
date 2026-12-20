"""FastAPI router for R41-F58 (Interactive Mind-Map & Causal Concept Canvas)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.mind_map_canvas.mind_map_canvas_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    FEATURE_ID,
    MindMapCreateRequest,
    MindMapLayoutRequest,
    MindMapLayoutResponse,
    MindMapListResponse,
    MindMapRunResponse,
    MindMapUpdateRequest,
)
from research.mind_map_canvas.mind_map_canvas_service import (
    get_mind_map_canvas_service,
)

router = APIRouter(tags=["R41-F58 Interactive Mind-Map & Causal Concept Canvas"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MindMapRunResponse, status_code=201)
    async def create_mind_map_canvas(
        payload: MindMapCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MindMapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_mind_map_canvas_service().create_canvas(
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
                detail=sanitize_internal_error(f"{FEATURE_ID}.create_canvas", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def mind_map_canvas_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            service = get_mind_map_canvas_service()
            probe = await service.repository.probe_healthz(auth.tenant_id)
            return {
                **probe,
                "schema_version": CONTRACT_VERSION,
                "status": "degraded" if probe.get("degraded") else "healthy",
                "otel_buffered_spans": service.otel_buffer.count,
            }
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=MindMapListResponse)
    async def list_mind_map_canvases(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MindMapListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mind_map_canvas_service().list_canvases(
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
                detail=sanitize_internal_error(f"{FEATURE_ID}.list_canvases", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MindMapRunResponse)
    async def get_mind_map_canvas(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MindMapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mind_map_canvas_service().get_canvas(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.get_canvas", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MindMapRunResponse)
    async def update_mind_map_canvas(
        run_id: str,
        payload: MindMapUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MindMapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mind_map_canvas_service().update_canvas(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.update_canvas", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/layout",
        response_model=MindMapLayoutResponse,
    )
    async def compute_mind_map_layout(
        run_id: str,
        payload: MindMapLayoutRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MindMapLayoutResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mind_map_canvas_service().compute_layout(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.compute_layout", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_mind_map_canvas(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_mind_map_canvas_service().delete_canvas(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(f"{FEATURE_ID}.delete_canvas", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_mind_map_canvas(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_mind_map_canvas_service().get_canvas(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_mind_map_canvas_service().stream_events(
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
                detail=sanitize_internal_error(f"{FEATURE_ID}.stream_canvas", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
