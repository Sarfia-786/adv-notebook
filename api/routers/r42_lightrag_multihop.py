"""FastAPI router for R41-F28 (R42 LightRAG Multi-Hop Context Enrichment)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from ai.graph_rag.r42_lightrag_multi_hop_context_enrichment_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    LightRagCreateRequest,
    LightRagListResponse,
    LightRagQueryRequest,
    LightRagQueryResponse,
    LightRagRunResponse,
    LightRagUpdateRequest,
)
from ai.graph_rag.r42_lightrag_multi_hop_context_enrichment_service import (
    get_lightrag_multihop_service,
)
from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F28 LightRAG Multi-Hop"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=LightRagRunResponse, status_code=201)
    async def create_lightrag_enrichment(
        payload: LightRagCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LightRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_lightrag_multihop_service().create_enrichment(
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
                detail=sanitize_internal_error("r42_lightrag_multihop.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def lightrag_enrichment_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_lightrag_multihop_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=LightRagListResponse)
    async def list_lightrag_enrichments(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LightRagListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_lightrag_multihop_service().list_enrichments(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r42_lightrag_multihop.op_2", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/query", response_model=LightRagQueryResponse)
    async def query_lightrag_enrichment(
        run_id: str,
        payload: LightRagQueryRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LightRagQueryResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_lightrag_multihop_service().query_graph(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r42_lightrag_multihop.op_3", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=LightRagRunResponse)
    async def get_lightrag_enrichment(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> LightRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_lightrag_multihop_service().get_enrichment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r42_lightrag_multihop.op_4", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=LightRagRunResponse)
    async def update_lightrag_enrichment(
        run_id: str,
        payload: LightRagUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> LightRagRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_lightrag_multihop_service().update_enrichment(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r42_lightrag_multihop.op_5", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_lightrag_enrichment(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_lightrag_multihop_service().delete_enrichment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r42_lightrag_multihop.op_6", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_lightrag_enrichment(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_lightrag_multihop_service().get_enrichment(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_lightrag_multihop_service().stream_events(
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
                detail=sanitize_internal_error("r42_lightrag_multihop.op_7", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
