"""FastAPI router for R41-F27 (SSO SAML/OIDC, SCIM & Immutable Audit Log)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from enterprise.sso.sso_saml_oidc_scim_immutable_audit_log_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    EnterpriseSsoAuditVerifyResponse,
    EnterpriseSsoCreateRequest,
    EnterpriseSsoListResponse,
    EnterpriseSsoRunResponse,
    EnterpriseSsoUpdateRequest,
)
from enterprise.sso.sso_saml_oidc_scim_immutable_audit_log_service import (
    get_enterprise_sso_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F27 Enterprise SSO & SCIM"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=EnterpriseSsoRunResponse, status_code=201)
    async def create_scim_sync(
        payload: EnterpriseSsoCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EnterpriseSsoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_enterprise_sso_service().create_scim_sync(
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
                detail=sanitize_internal_error("enterprise_sso_scim.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def scim_sync_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_enterprise_sso_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=EnterpriseSsoListResponse)
    async def list_scim_syncs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> EnterpriseSsoListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_enterprise_sso_service().list_scim_syncs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_sso_scim.op_2", exc),
            ) from exc

    @router.get(
        f"{prefix}/{{run_id}}/audit/verify",
        response_model=EnterpriseSsoAuditVerifyResponse,
    )
    async def verify_scim_audit_chain(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> EnterpriseSsoAuditVerifyResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_enterprise_sso_service().verify_audit_chain(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_sso_scim.op_3", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=EnterpriseSsoRunResponse)
    async def get_scim_sync(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> EnterpriseSsoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_enterprise_sso_service().get_scim_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_sso_scim.op_4", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=EnterpriseSsoRunResponse)
    async def update_scim_sync(
        run_id: str,
        payload: EnterpriseSsoUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> EnterpriseSsoRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_enterprise_sso_service().update_scim_sync(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_sso_scim.op_5", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_scim_sync(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_enterprise_sso_service().delete_scim_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("enterprise_sso_scim.op_6", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_scim_sync(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_enterprise_sso_service().get_scim_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_enterprise_sso_service().stream_events(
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
                detail=sanitize_internal_error("enterprise_sso_scim.op_7", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
