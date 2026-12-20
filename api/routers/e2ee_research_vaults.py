"""FastAPI router for R41-F69: R08 End-to-End Encrypted Private Research Vaults."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.e2ee_research_vaults.e2ee_research_vaults_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    E2eeSealRequest,
    E2eeSealResponse,
    E2eeVaultCreateRequest,
    E2eeVaultListResponse,
    E2eeVaultRunResponse,
    E2eeVaultUpdateRequest,
)
from research.e2ee_research_vaults.e2ee_research_vaults_service import (
    get_e2ee_research_vaults_service,
)

router = APIRouter(tags=["R41-F69 E2EE Research Vaults"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=E2eeVaultRunResponse, status_code=201)
    async def create_e2ee_vault(
        payload: E2eeVaultCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> E2eeVaultRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_e2ee_research_vaults_service().create_vault(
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
                detail=sanitize_internal_error("e2ee_research_vaults.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def e2ee_vault_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_research_vaults_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=E2eeVaultListResponse)
    async def list_e2ee_vaults(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> E2eeVaultListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_research_vaults_service().list_vaults(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=E2eeVaultRunResponse)
    async def get_e2ee_vault(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> E2eeVaultRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_research_vaults_service().get_vault(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=E2eeVaultRunResponse)
    async def update_e2ee_vault(
        run_id: str,
        payload: E2eeVaultUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> E2eeVaultRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_research_vaults_service().update_vault(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_e2ee_vault(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_e2ee_research_vaults_service().delete_vault(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/seal", response_model=E2eeSealResponse)
    async def run_e2ee_seal_action(
        run_id: str,
        payload: E2eeSealRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> E2eeSealResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_research_vaults_service().seal_payload(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("e2ee_research_vaults.seal", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_e2ee_vault(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_e2ee_research_vaults_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
