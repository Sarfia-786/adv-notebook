"""FastAPI router for R41-F25 (R16 Feature Flags & Controlled Rollout SDK)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    FeatureFlagCreateRequest,
    FeatureFlagEvaluateRequest,
    FeatureFlagEvaluateResponse,
    FeatureFlagListResponse,
    FeatureFlagRunResponse,
    FeatureFlagUpdateRequest,
)
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_service import (
    get_feature_flags_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F25 Feature Flags SDK"])


def _register_routes(prefix: str) -> None:
    @router.post(f"{prefix}/evaluate", response_model=FeatureFlagEvaluateResponse)
    async def evaluate_feature_flag_stateless(
        payload: FeatureFlagEvaluateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FeatureFlagEvaluateResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return get_feature_flags_service().evaluate_stateless(
                tenant_id=auth.tenant_id,
                request=payload,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag evaluation failed."
            ) from exc

    @router.post(prefix, response_model=FeatureFlagRunResponse, status_code=201)
    async def evaluate_feature_flag(
        payload: FeatureFlagCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FeatureFlagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_feature_flags_service().evaluate_flag(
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
                status_code=500, detail="Feature flag evaluation failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def feature_flag_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_feature_flags_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=FeatureFlagListResponse)
    async def list_feature_flags(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FeatureFlagListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_feature_flags_service().list_assignments(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag list failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=FeatureFlagRunResponse)
    async def get_feature_flag(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> FeatureFlagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_feature_flags_service().get_assignment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag read failed."
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=FeatureFlagRunResponse)
    async def update_feature_flag(
        run_id: str,
        payload: FeatureFlagUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> FeatureFlagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_feature_flags_service().update_assignment(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_feature_flag(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_feature_flags_service().delete_assignment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_feature_flag(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_feature_flags_service().get_assignment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_feature_flags_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Feature flag stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
