"""FastAPI router for R41-F33 (Full i18n, RTL & Regional Compliance Pack)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from ux.i18n.full_i18n_rtl_regional_compliance_pack_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    I18nBundleCreateRequest,
    I18nBundleListResponse,
    I18nBundleRunResponse,
    I18nBundleUpdateRequest,
)
from ux.i18n.full_i18n_rtl_regional_compliance_pack_service import (
    get_i18n_compliance_service,
)

router = APIRouter(tags=["R41-F33 i18n & Compliance"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=I18nBundleRunResponse, status_code=201)
    async def create_i18n_bundle(
        payload: I18nBundleCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> I18nBundleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_i18n_compliance_service().create_bundle(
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
                detail=sanitize_internal_error("i18n_compliance.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def i18n_bundle_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_i18n_compliance_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=I18nBundleListResponse)
    async def list_i18n_bundles(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> I18nBundleListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_i18n_compliance_service().list_bundles(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("i18n_compliance.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=I18nBundleRunResponse)
    async def get_i18n_bundle(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> I18nBundleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_i18n_compliance_service().get_bundle(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("i18n_compliance.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=I18nBundleRunResponse)
    async def update_i18n_bundle(
        run_id: str,
        payload: I18nBundleUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> I18nBundleRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_i18n_compliance_service().update_bundle(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("i18n_compliance.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_i18n_bundle(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_i18n_compliance_service().delete_bundle(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("i18n_compliance.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_i18n_bundle(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_i18n_compliance_service().get_bundle(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_i18n_compliance_service().stream_events(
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
                detail=sanitize_internal_error("i18n_compliance.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
