"""FastAPI router for R41-F21 (Edge Caching, Streaming & Latency Optimization)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.perf.edge_caching_streaming_latency_optimization_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    EdgeCacheBenchmarkRequest,
    EdgeCacheBenchmarkResponse,
    PerfBenchmarkCreateRequest,
    PerfBenchmarkListResponse,
    PerfBenchmarkRunResponse,
    PerfBenchmarkUpdateRequest,
)
from core.perf.edge_caching_streaming_latency_optimization_service import (
    get_perf_cache_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F21 Edge Caching & Perf"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PerfBenchmarkRunResponse, status_code=201)
    async def create_perf_benchmark(
        payload: PerfBenchmarkCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PerfBenchmarkRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_perf_cache_service().create_benchmark(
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
                detail=sanitize_internal_error("perf_edge_cache.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def perf_benchmark_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_perf_cache_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=PerfBenchmarkListResponse)
    async def list_perf_benchmarks(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PerfBenchmarkListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_perf_cache_service().list_benchmarks(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("perf_edge_cache.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PerfBenchmarkRunResponse)
    async def get_perf_benchmark(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PerfBenchmarkRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_perf_cache_service().get_benchmark(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("perf_edge_cache.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PerfBenchmarkRunResponse)
    async def update_perf_benchmark(
        run_id: str,
        payload: PerfBenchmarkUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PerfBenchmarkRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_perf_cache_service().update_benchmark(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("perf_edge_cache.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_perf_benchmark(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_perf_cache_service().delete_benchmark(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("perf_edge_cache.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/benchmark", response_model=EdgeCacheBenchmarkResponse
    )
    async def run_edge_cache_benchmark(
        run_id: str,
        payload: EdgeCacheBenchmarkRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EdgeCacheBenchmarkResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_perf_cache_service().run_cache_benchmark(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                request=payload,
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("perf_edge_cache.op_7", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_perf_benchmark(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_perf_cache_service().get_benchmark(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_perf_cache_service().stream_events(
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
                detail=sanitize_internal_error("perf_edge_cache.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
