"""FastAPI router for R41-F18 (R08 Zero-Knowledge E2EE Sensitive Vault Mode)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import (
    NO_STORE_HEADERS,
    ProdAuthContext,
    ProdAuthError,
    require_prod_auth,
)
from open_notebook.exceptions import OpenNotebookError
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    E2eeVaultCheckAccessResponse,
    E2eeVaultCreateRequest,
    E2eeVaultDecryptResponse,
    E2eeVaultListResponse,
    E2eeVaultRunResponse,
    E2eeVaultUpdateRequest,
)
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_service import (
    get_e2ee_vault_service,
)

router = APIRouter(tags=["R41-F18 E2EE Vault"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=E2eeVaultRunResponse, status_code=201)
    async def create_e2ee_vault(
        payload: E2eeVaultCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> E2eeVaultRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_e2ee_vault_service().create_vault(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault creation failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def e2ee_vault_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_e2ee_vault_service().repository.probe_healthz(auth.tenant_id)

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
            return await get_e2ee_vault_service().list_vaults(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault list failed."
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
            return await get_e2ee_vault_service().get_vault(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault read failed."
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/check-access",
        response_model=E2eeVaultCheckAccessResponse,
    )
    async def check_e2ee_vault_access(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> E2eeVaultCheckAccessResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_vault_service().check_access(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault access check failed."
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/decrypt",
        response_model=E2eeVaultDecryptResponse,
    )
    async def decrypt_e2ee_vault(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> E2eeVaultDecryptResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_vault_service().decrypt_vault(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault decrypt failed."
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
            return await get_e2ee_vault_service().update_vault(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                request=payload,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_e2ee_vault(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_e2ee_vault_service().delete_vault(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_e2ee_vault(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_e2ee_vault_service().get_vault(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                actor_id=auth.actor_id,
                roles=auth.roles,
            )
            return StreamingResponse(
                get_e2ee_vault_service().stream_events(
                    tenant_id=auth.tenant_id,
                    run_id=run_id,
                    actor_id=auth.actor_id,
                    roles=auth.roles,
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except (OpenNotebookError, ProdAuthError):
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="E2EE vault stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
