"""FastAPI router for R41-F79: Open-Weight AI Model Research Matrix."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.open_weight_model_research.open_weight_model_research_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    OpenWeightModelCreateRequest,
    OpenWeightModelListResponse,
    OpenWeightModelRunResponse,
    OpenWeightModelUpdateRequest,
    OpenWeightSelectRequest,
    OpenWeightSelectResponse,
)
from research.open_weight_model_research.open_weight_model_research_service import (
    get_open_weight_model_research_service,
)

router = APIRouter(tags=["R41-F79 Open-Weight Model Research"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=OpenWeightModelRunResponse, status_code=201)
    async def create_open_weight_profile(
        payload: OpenWeightModelCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OpenWeightModelRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_open_weight_model_research_service().create_profile(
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
                detail=sanitize_internal_error(
                    "open_weight_model_research.create", exc
                ),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def open_weight_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return (
                await get_open_weight_model_research_service().repository.probe_healthz(
                    auth.tenant_id
                )
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "open_weight_model_research.healthz", exc
                ),
            ) from exc

    @router.get(prefix, response_model=OpenWeightModelListResponse)
    async def list_open_weight_profiles(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> OpenWeightModelListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_open_weight_model_research_service().list_profiles(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("open_weight_model_research.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=OpenWeightModelRunResponse)
    async def get_open_weight_profile(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> OpenWeightModelRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_open_weight_model_research_service().get_profile(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("open_weight_model_research.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=OpenWeightModelRunResponse)
    async def update_open_weight_profile(
        run_id: str,
        payload: OpenWeightModelUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OpenWeightModelRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_open_weight_model_research_service().update_profile(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "open_weight_model_research.update", exc
                ),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_open_weight_profile(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_open_weight_model_research_service().delete_profile(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "open_weight_model_research.delete", exc
                ),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/select", response_model=OpenWeightSelectResponse)
    async def run_open_weight_select_action(
        run_id: str,
        payload: OpenWeightSelectRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> OpenWeightSelectResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_open_weight_model_research_service().select_combo(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "open_weight_model_research.select", exc
                ),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_open_weight_profile(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_open_weight_model_research_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
