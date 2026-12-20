"""FastAPI router for R41-F76: Cross-Domain Hypothesis & Literature-Gap Detector (R42)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.hypothesis_gap_detector.hypothesis_gap_detector_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    HypothesisDiscoverRequest,
    HypothesisDiscoverResponse,
    HypothesisGapCreateRequest,
    HypothesisGapListResponse,
    HypothesisGapRunResponse,
    HypothesisGapUpdateRequest,
)
from research.hypothesis_gap_detector.hypothesis_gap_detector_service import (
    get_hypothesis_gap_detector_service,
)

router = APIRouter(tags=["R41-F76 Hypothesis Gap Detector"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=HypothesisGapRunResponse, status_code=201)
    async def create_hypothesis_gap(
        payload: HypothesisGapCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> HypothesisGapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_hypothesis_gap_detector_service().create_run(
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
                detail=sanitize_internal_error("hypothesis_gap_detector.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def hypothesis_gap_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hypothesis_gap_detector_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=HypothesisGapListResponse)
    async def list_hypothesis_gaps(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> HypothesisGapListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hypothesis_gap_detector_service().list_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=HypothesisGapRunResponse)
    async def get_hypothesis_gap(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> HypothesisGapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hypothesis_gap_detector_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=HypothesisGapRunResponse)
    async def update_hypothesis_gap(
        run_id: str,
        payload: HypothesisGapUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> HypothesisGapRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hypothesis_gap_detector_service().update_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_hypothesis_gap(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_hypothesis_gap_detector_service().delete_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/discover", response_model=HypothesisDiscoverResponse
    )
    async def run_hypothesis_discover_action(
        run_id: str,
        payload: HypothesisDiscoverRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> HypothesisDiscoverResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hypothesis_gap_detector_service().discover_bridges(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("hypothesis_gap_detector.discover", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_hypothesis_gap(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_hypothesis_gap_detector_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
