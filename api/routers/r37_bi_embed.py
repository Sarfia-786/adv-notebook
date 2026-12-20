"""FastAPI router for R41-F23 (R37 Embedded Analytics & Executive Dashboards)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from analytics.bi.r37_embedded_analytics_executive_dashboards_adapter import (
    verify_embed_jwt,
)
from analytics.bi.r37_embedded_analytics_executive_dashboards_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    BiEmbedVerifyRequest,
    BiEmbedVerifyResponse,
    BiScheduleCreateRequest,
    BiScheduleListResponse,
    BiScheduleRunResponse,
    BiScheduleUpdateRequest,
)
from analytics.bi.r37_embedded_analytics_executive_dashboards_service import (
    get_embedded_analytics_service,
)
from api.auth_guard import (
    NO_STORE_HEADERS,
    ProdAuthContext,
    ProdAuthError,
    require_prod_auth,
)
from open_notebook.exceptions import InvalidInputError, OpenNotebookError

router = APIRouter(tags=["R41-F23 Embedded BI Analytics"])


def _register_routes(prefix: str) -> None:
    @router.post(f"{prefix}/verify", response_model=BiEmbedVerifyResponse)
    async def verify_bi_embed_token(
        payload: BiEmbedVerifyRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BiEmbedVerifyResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            claims = verify_embed_jwt(payload.token, auth.tenant_id)
            return BiEmbedVerifyResponse(valid=True, claims=claims)
        except InvalidInputError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except ProdAuthError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI embed token verification failed."
            ) from exc

    @router.post(prefix, response_model=BiScheduleRunResponse, status_code=201)
    async def create_bi_schedule(
        payload: BiScheduleCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BiScheduleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_embedded_analytics_service().create_schedule(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule create failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def bi_schedule_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_embedded_analytics_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=BiScheduleListResponse)
    async def list_bi_schedules(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BiScheduleListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_embedded_analytics_service().list_schedules(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule list failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=BiScheduleRunResponse)
    async def get_bi_schedule(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BiScheduleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_embedded_analytics_service().get_schedule(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule read failed."
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=BiScheduleRunResponse)
    async def update_bi_schedule(
        run_id: str,
        payload: BiScheduleUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BiScheduleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_embedded_analytics_service().update_schedule(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_bi_schedule(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_embedded_analytics_service().delete_schedule(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_bi_schedule(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_embedded_analytics_service().get_schedule(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_embedded_analytics_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="BI schedule stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
