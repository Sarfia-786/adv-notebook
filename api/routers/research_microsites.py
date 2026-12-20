"""FastAPI router for R41-F65: Client-Facing Branded Read-Only Research Microsites."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.research_microsites.research_microsites_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    MicrositeCreateRequest,
    MicrositeListResponse,
    MicrositePublishRequest,
    MicrositePublishResponse,
    MicrositeRunResponse,
    MicrositeUpdateRequest,
)
from research.research_microsites.research_microsites_service import (
    get_research_microsites_service,
)

router = APIRouter(tags=["R41-F65 Research Microsites"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MicrositeRunResponse, status_code=201)
    async def create_research_microsite(
        payload: MicrositeCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MicrositeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_research_microsites_service().create_microsite(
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
                detail=sanitize_internal_error("research_microsites.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def research_microsites_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_microsites_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=MicrositeListResponse)
    async def list_research_microsites(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MicrositeListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_microsites_service().list_microsites(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MicrositeRunResponse)
    async def get_research_microsite(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MicrositeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_microsites_service().get_microsite(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MicrositeRunResponse)
    async def update_research_microsite(
        run_id: str,
        payload: MicrositeUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MicrositeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_microsites_service().update_microsite(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_research_microsite(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_research_microsites_service().delete_microsite(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/publish", response_model=MicrositePublishResponse
    )
    async def publish_research_microsite(
        run_id: str,
        payload: MicrositePublishRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MicrositePublishResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_research_microsites_service().publish_microsite(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("research_microsites.publish", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_research_microsite(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_research_microsites_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
