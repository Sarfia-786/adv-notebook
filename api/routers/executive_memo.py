"""FastAPI router for R41-F62: Executive Briefing Memo & Redlined Policy Brief Builder."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.executive_memo.executive_memo_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ExecutiveMemoBuildRequest,
    ExecutiveMemoBuildResponse,
    ExecutiveMemoCreateRequest,
    ExecutiveMemoListResponse,
    ExecutiveMemoRunResponse,
    ExecutiveMemoUpdateRequest,
)
from research.executive_memo.executive_memo_service import get_executive_memo_service

router = APIRouter(tags=["R41-F62 Executive Memo"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ExecutiveMemoRunResponse, status_code=201)
    async def create_executive_memo(
        payload: ExecutiveMemoCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExecutiveMemoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_executive_memo_service().create_memo(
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
                detail=sanitize_internal_error("executive_memo.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def executive_memo_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_executive_memo_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=ExecutiveMemoListResponse)
    async def list_executive_memos(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ExecutiveMemoListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_executive_memo_service().list_memos(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ExecutiveMemoRunResponse)
    async def get_executive_memo(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ExecutiveMemoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_executive_memo_service().get_memo(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ExecutiveMemoRunResponse)
    async def update_executive_memo(
        run_id: str,
        payload: ExecutiveMemoUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExecutiveMemoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_executive_memo_service().update_memo(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_executive_memo(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_executive_memo_service().delete_memo(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/build", response_model=ExecutiveMemoBuildResponse
    )
    async def run_executive_memo_build(
        run_id: str,
        payload: ExecutiveMemoBuildRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ExecutiveMemoBuildResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_executive_memo_service().build_memo(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("executive_memo.build", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_executive_memo(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_executive_memo_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
