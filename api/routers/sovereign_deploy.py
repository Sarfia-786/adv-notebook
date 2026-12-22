"""FastAPI router for R41-F31 (Air-Gapped Sovereign Docker/Helm Bundle)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from deploy.sovereign.air_gapped_sovereign_docker_helm_bundle_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SovereignDeployCreateRequest,
    SovereignDeployListResponse,
    SovereignDeployRunResponse,
    SovereignDeployUpdateRequest,
)
from deploy.sovereign.air_gapped_sovereign_docker_helm_bundle_service import (
    get_sovereign_deploy_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F31 Sovereign Deploy"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SovereignDeployRunResponse, status_code=201)
    async def create_sovereign_release(
        payload: SovereignDeployCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SovereignDeployRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_sovereign_deploy_service().create_release(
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
                detail=sanitize_internal_error("sovereign_deploy.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def sovereign_release_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_sovereign_deploy_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=SovereignDeployListResponse)
    async def list_sovereign_releases(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SovereignDeployListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_deploy_service().list_releases(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_deploy.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SovereignDeployRunResponse)
    async def get_sovereign_release(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SovereignDeployRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_deploy_service().get_release(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_deploy.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SovereignDeployRunResponse)
    async def update_sovereign_release(
        run_id: str,
        payload: SovereignDeployUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SovereignDeployRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_deploy_service().update_release(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_deploy.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_sovereign_release(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sovereign_deploy_service().delete_release(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("sovereign_deploy.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_sovereign_release(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_sovereign_deploy_service().get_release(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_sovereign_deploy_service().stream_events(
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
                detail=sanitize_internal_error("sovereign_deploy.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
