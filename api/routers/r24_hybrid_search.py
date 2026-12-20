"""FastAPI router for R41-F14 (R24 Hybrid Lexical-Vector Search Adapter)."""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from open_notebook.exceptions import OpenNotebookError
from search.meili.r24_hybrid_lexical_vector_search_adapter_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    HybridSearchCreateRequest,
    HybridSearchListResponse,
    HybridSearchQueryRequest,
    HybridSearchQueryResponse,
    HybridSearchRunResponse,
    HybridSearchUpdateRequest,
)
from search.meili.r24_hybrid_lexical_vector_search_adapter_service import (
    get_hybrid_search_service,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["R41-F14 Hybrid Search"])


def _internal_error(action: str, exc: Exception) -> HTTPException:
    correlation_id = uuid.uuid4().hex[:12]
    logger.exception(
        "Hybrid search %s failed [correlation_id=%s]", action, correlation_id
    )
    return HTTPException(
        status_code=500,
        detail=f"Internal server error during hybrid search {action} (correlation_id={correlation_id}).",
    )


def _register_routes(prefix: str) -> None:
    @router.post(
        f"{prefix}/query",
        response_model=HybridSearchQueryResponse,
        status_code=200,
    )
    async def query_hybrid_search(
        payload: HybridSearchQueryRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> HybridSearchQueryResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return get_hybrid_search_service().run_ephemeral_query(
                tenant_id=auth.tenant_id,
                request=payload,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("query", exc) from exc

    @router.post(prefix, response_model=HybridSearchRunResponse, status_code=201)
    async def create_hybrid_search(
        payload: HybridSearchCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> HybridSearchRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_hybrid_search_service().create_search(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("create", exc) from exc

    @router.get(f"{prefix}/healthz")
    async def hybrid_search_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_hybrid_search_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=HybridSearchListResponse)
    async def list_hybrid_searches(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> HybridSearchListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hybrid_search_service().list_searches(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("list", exc) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=HybridSearchRunResponse)
    async def get_hybrid_search(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> HybridSearchRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hybrid_search_service().get_search(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("read", exc) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=HybridSearchRunResponse)
    async def update_hybrid_search_checkpoint(
        run_id: str,
        payload: HybridSearchUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> HybridSearchRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hybrid_search_service().update_checkpoint(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("update", exc) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_hybrid_search(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_hybrid_search_service().delete_search(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("delete", exc) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_hybrid_search(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_hybrid_search_service().get_search(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_hybrid_search_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise _internal_error("stream", exc) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
