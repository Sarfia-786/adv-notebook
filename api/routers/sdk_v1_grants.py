"""FastAPI router for R41-F16 (Frozen v1.0 OpenAPI/gRPC & Typed Client SDKs)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from open_notebook.exceptions import OpenNotebookError
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SdkV1GrantCreateRequest,
    SdkV1GrantListResponse,
    SdkV1GrantRunResponse,
    SdkV1GrantUpdateRequest,
    SdkV1GrantVerifyRequest,
    SdkV1GrantVerifyResponse,
)
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_service import (
    get_sdk_v1_service,
)

router = APIRouter(tags=["R41-F16 SDK v1 Grants"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SdkV1GrantRunResponse, status_code=201)
    async def create_sdk_grant(
        payload: SdkV1GrantCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SdkV1GrantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_sdk_v1_service().create_grant(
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
                status_code=500, detail="SDK v1 grant creation failed."
            ) from exc

    @router.post(f"{prefix}/verify", response_model=SdkV1GrantVerifyResponse)
    async def verify_sdk_grant_token(
        payload: SdkV1GrantVerifyRequest,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SdkV1GrantVerifyResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sdk_v1_service().verify_token(
                tenant_id=auth.tenant_id,
                raw_token=payload.raw_token,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant verification failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def sdk_v1_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_sdk_v1_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=SdkV1GrantListResponse)
    async def list_sdk_grants(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SdkV1GrantListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sdk_v1_service().list_grants(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant list failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SdkV1GrantRunResponse)
    async def get_sdk_grant(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SdkV1GrantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sdk_v1_service().get_grant(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant read failed."
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SdkV1GrantRunResponse)
    async def update_sdk_grant(
        run_id: str,
        payload: SdkV1GrantUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SdkV1GrantRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sdk_v1_service().update_grant(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_sdk_grant(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_sdk_v1_service().delete_grant(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_sdk_grant(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_sdk_v1_service().get_grant(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_sdk_v1_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="SDK v1 grant stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
