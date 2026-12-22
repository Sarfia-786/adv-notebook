"""FastAPI router for R41-F64: Granular R22 ReBAC Source-Level & Notebook Permissions."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.source_rebac_acl.source_rebac_acl_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SourceAclCreateRequest,
    SourceAclFilterRequest,
    SourceAclFilterResponse,
    SourceAclListResponse,
    SourceAclRunResponse,
    SourceAclUpdateRequest,
)
from research.source_rebac_acl.source_rebac_acl_service import (
    get_source_rebac_acl_service,
)

router = APIRouter(tags=["R41-F64 Source ReBAC ACL"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SourceAclRunResponse, status_code=201)
    async def create_source_rebac_acl(
        payload: SourceAclCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SourceAclRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_source_rebac_acl_service().create_policy_run(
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
                detail=sanitize_internal_error("source_rebac_acl.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def source_rebac_acl_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_rebac_acl_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=SourceAclListResponse)
    async def list_source_rebac_acls(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SourceAclListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_rebac_acl_service().list_policy_runs(
                tenant_id=auth.tenant_id,
                limit=limit,
                offset=offset,
                status=status,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SourceAclRunResponse)
    async def get_source_rebac_acl(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SourceAclRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_rebac_acl_service().get_policy_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SourceAclRunResponse)
    async def update_source_rebac_acl(
        run_id: str,
        payload: SourceAclUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SourceAclRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_rebac_acl_service().update_policy_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_source_rebac_acl(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_source_rebac_acl_service().delete_policy_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/filter", response_model=SourceAclFilterResponse)
    async def filter_source_rebac_chunks(
        run_id: str,
        payload: SourceAclFilterRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SourceAclFilterResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_source_rebac_acl_service().filter_chunks(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("source_rebac_acl.filter", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_source_rebac_acl(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_source_rebac_acl_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
