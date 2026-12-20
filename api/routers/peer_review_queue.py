"""FastAPI router for R41-F66: Annotated Team Peer-Review & Fact-Check Sign-Off Queue."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.peer_review_queue.peer_review_queue_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PeerReviewCreateRequest,
    PeerReviewListResponse,
    PeerReviewRunResponse,
    PeerReviewSignOffRequest,
    PeerReviewSignOffResponse,
    PeerReviewUpdateRequest,
)
from research.peer_review_queue.peer_review_queue_service import (
    get_peer_review_queue_service,
)

router = APIRouter(tags=["R41-F66 Peer Review Queue"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PeerReviewRunResponse, status_code=201)
    async def create_peer_review(
        payload: PeerReviewCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PeerReviewRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_peer_review_queue_service().create_review(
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
                detail=sanitize_internal_error("peer_review_queue.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def peer_review_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_peer_review_queue_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=PeerReviewListResponse)
    async def list_peer_reviews(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PeerReviewListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_peer_review_queue_service().list_reviews(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PeerReviewRunResponse)
    async def get_peer_review(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PeerReviewRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_peer_review_queue_service().get_review(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PeerReviewRunResponse)
    async def update_peer_review(
        run_id: str,
        payload: PeerReviewUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PeerReviewRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_peer_review_queue_service().update_review(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_peer_review(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_peer_review_queue_service().delete_review(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/signoff", response_model=PeerReviewSignOffResponse
    )
    async def run_peer_review_signoff(
        run_id: str,
        payload: PeerReviewSignOffRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PeerReviewSignOffResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_peer_review_queue_service().sign_off(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("peer_review_queue.signoff", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_peer_review(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_peer_review_queue_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
