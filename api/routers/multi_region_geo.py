"""FastAPI router for R41-F36 (Active-Active Multi-Region Geo-Replication)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from infra.multi_region.active_active_multi_region_geo_replication_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    GeoReplicateRequest,
    GeoReplicateResponse,
    MultiRegionCreateRequest,
    MultiRegionListResponse,
    MultiRegionRunResponse,
    MultiRegionUpdateRequest,
)
from infra.multi_region.active_active_multi_region_geo_replication_service import (
    get_multi_region_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F36 Multi-Region Geo-Replication"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MultiRegionRunResponse, status_code=201)
    async def create_regional_shard(
        payload: MultiRegionCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MultiRegionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_multi_region_service().create_shard(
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
                detail=sanitize_internal_error("multi_region_geo.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def regional_shard_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_multi_region_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=MultiRegionListResponse)
    async def list_regional_shards(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MultiRegionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multi_region_service().list_shards(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multi_region_geo.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MultiRegionRunResponse)
    async def get_regional_shard(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MultiRegionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multi_region_service().get_shard(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multi_region_geo.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MultiRegionRunResponse)
    async def update_regional_shard(
        run_id: str,
        payload: MultiRegionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MultiRegionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multi_region_service().update_shard(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multi_region_geo.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_regional_shard(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multi_region_service().delete_shard(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multi_region_geo.op_5", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/replicate", response_model=GeoReplicateResponse)
    async def replicate_regional_shard_quorum(
        run_id: str,
        payload: GeoReplicateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> GeoReplicateResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_multi_region_service().replicate_quorum(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("multi_region_geo.replicate", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_regional_shard(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_multi_region_service().get_shard(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_multi_region_service().stream_events(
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
                detail=sanitize_internal_error("multi_region_geo.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
