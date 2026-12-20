"""FastAPI router for R41-F80: Final Master Launch Readiness, Verification & GTM Gate."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.final_launch_readiness.final_launch_readiness_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    LaunchReadinessCreateRequest,
    LaunchReadinessEvaluateRequest,
    LaunchReadinessEvaluateResponse,
    LaunchReadinessListResponse,
    LaunchReadinessRunResponse,
    LaunchReadinessUpdateRequest,
)
from research.final_launch_readiness.final_launch_readiness_service import (
    get_final_launch_readiness_service,
)

router = APIRouter(tags=["R41-F80 Final Launch Readiness"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=LaunchReadinessRunResponse, status_code=201)
    async def create_final_launch_readiness(
        payload: LaunchReadinessCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LaunchReadinessRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_final_launch_readiness_service().create_readiness_run(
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
                detail=sanitize_internal_error("final_launch_readiness.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def final_launch_readiness_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_final_launch_readiness_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=LaunchReadinessListResponse)
    async def list_final_launch_readiness(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LaunchReadinessListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_final_launch_readiness_service().list_readiness_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=LaunchReadinessRunResponse)
    async def get_final_launch_readiness(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LaunchReadinessRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_final_launch_readiness_service().get_readiness_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=LaunchReadinessRunResponse)
    async def update_final_launch_readiness(
        run_id: str,
        payload: LaunchReadinessUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LaunchReadinessRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_final_launch_readiness_service().update_readiness_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_final_launch_readiness(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_final_launch_readiness_service().delete_readiness_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/evaluate", response_model=LaunchReadinessEvaluateResponse
    )
    async def evaluate_final_launch_readiness_action(
        run_id: str,
        payload: LaunchReadinessEvaluateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LaunchReadinessEvaluateResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_final_launch_readiness_service().evaluate_readiness(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("final_launch_readiness.evaluate", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_final_launch_readiness(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_final_launch_readiness_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
