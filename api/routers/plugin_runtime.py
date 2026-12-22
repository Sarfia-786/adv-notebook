"""FastAPI router for R41-F32 (Sandboxed Plugin & Marketplace Hook Runtime)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from plugins.runtime.sandboxed_plugin_marketplace_hook_runtime_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PluginRuntimeCreateRequest,
    PluginRuntimeListResponse,
    PluginRuntimeRunResponse,
    PluginRuntimeUpdateRequest,
)
from plugins.runtime.sandboxed_plugin_marketplace_hook_runtime_service import (
    get_plugin_runtime_service,
)

router = APIRouter(tags=["R41-F32 Plugin Runtime"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PluginRuntimeRunResponse, status_code=201)
    async def install_plugin_extension(
        payload: PluginRuntimeCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PluginRuntimeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_plugin_runtime_service().install_plugin(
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
                detail=sanitize_internal_error("plugin_runtime.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def plugin_runtime_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_plugin_runtime_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=PluginRuntimeListResponse)
    async def list_plugin_extensions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PluginRuntimeListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_plugin_runtime_service().list_plugins(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("plugin_runtime.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PluginRuntimeRunResponse)
    async def get_plugin_extension(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PluginRuntimeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_plugin_runtime_service().get_plugin(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("plugin_runtime.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PluginRuntimeRunResponse)
    async def update_plugin_extension(
        run_id: str,
        payload: PluginRuntimeUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PluginRuntimeRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_plugin_runtime_service().update_plugin(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("plugin_runtime.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_plugin_extension(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_plugin_runtime_service().delete_plugin(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("plugin_runtime.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_plugin_extension(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_plugin_runtime_service().get_plugin(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_plugin_runtime_service().stream_events(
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
                detail=sanitize_internal_error("plugin_runtime.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
