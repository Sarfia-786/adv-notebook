"""FastAPI router for R41-F41 (Unlimited-Scale Multi-Thousand-Source Notebook Engine)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.corpus_scale.unlimited_scale_multi_thousand_source_notebook_engine_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CorpusQueryRequest,
    CorpusQueryResponse,
    UnlimitedCorpusCreateRequest,
    UnlimitedCorpusListResponse,
    UnlimitedCorpusRunResponse,
    UnlimitedCorpusUpdateRequest,
)
from research.corpus_scale.unlimited_scale_multi_thousand_source_notebook_engine_service import (
    get_unlimited_corpus_service,
)

router = APIRouter(tags=["R41-F41 Unlimited Corpus Engine"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=UnlimitedCorpusRunResponse, status_code=201)
    async def create_unlimited_corpus(
        payload: UnlimitedCorpusCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> UnlimitedCorpusRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_unlimited_corpus_service().create_corpus(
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
                detail=sanitize_internal_error("unlimited_corpus.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def unlimited_corpus_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_unlimited_corpus_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=UnlimitedCorpusListResponse)
    async def list_unlimited_corpora(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> UnlimitedCorpusListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_unlimited_corpus_service().list_corpora(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("unlimited_corpus.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=UnlimitedCorpusRunResponse)
    async def get_unlimited_corpus(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> UnlimitedCorpusRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_unlimited_corpus_service().get_corpus(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("unlimited_corpus.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=UnlimitedCorpusRunResponse)
    async def update_unlimited_corpus(
        run_id: str,
        payload: UnlimitedCorpusUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> UnlimitedCorpusRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_unlimited_corpus_service().update_corpus(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("unlimited_corpus.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_unlimited_corpus(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_unlimited_corpus_service().delete_corpus(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("unlimited_corpus.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/query",
        response_model=CorpusQueryResponse,
    )
    async def query_unlimited_corpus(
        run_id: str,
        payload: CorpusQueryRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CorpusQueryResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_unlimited_corpus_service().query_corpus(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("unlimited_corpus.query", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_unlimited_corpus(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_unlimited_corpus_service().get_corpus(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_unlimited_corpus_service().stream_events(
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
                detail=sanitize_internal_error("unlimited_corpus.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
