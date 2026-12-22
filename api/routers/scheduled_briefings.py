"""FastAPI router for R41-F74: Scheduled Autonomous Research Briefings via R03."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.scheduled_briefings.scheduled_briefings_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    BriefingDispatchRequest,
    BriefingDispatchResponse,
    ScheduledBriefingCreateRequest,
    ScheduledBriefingListResponse,
    ScheduledBriefingRunResponse,
    ScheduledBriefingUpdateRequest,
)
from research.scheduled_briefings.scheduled_briefings_service import (
    get_scheduled_briefings_service,
)

router = APIRouter(tags=["R41-F74 Scheduled Briefings"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ScheduledBriefingRunResponse, status_code=201)
    async def create_scheduled_briefing(
        payload: ScheduledBriefingCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ScheduledBriefingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_scheduled_briefings_service().create_briefing(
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
                detail=sanitize_internal_error("scheduled_briefings.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def scheduled_briefings_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_scheduled_briefings_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=ScheduledBriefingListResponse)
    async def list_scheduled_briefings(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ScheduledBriefingListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_scheduled_briefings_service().list_briefings(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ScheduledBriefingRunResponse)
    async def get_scheduled_briefing(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ScheduledBriefingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_scheduled_briefings_service().get_briefing(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ScheduledBriefingRunResponse)
    async def update_scheduled_briefing(
        run_id: str,
        payload: ScheduledBriefingUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ScheduledBriefingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_scheduled_briefings_service().update_briefing(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_scheduled_briefing(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_scheduled_briefings_service().delete_briefing(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/dispatch", response_model=BriefingDispatchResponse
    )
    async def dispatch_scheduled_briefing(
        run_id: str,
        payload: BriefingDispatchRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BriefingDispatchResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_scheduled_briefings_service().dispatch_briefing(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("scheduled_briefings.dispatch", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_scheduled_briefing(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_scheduled_briefings_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
