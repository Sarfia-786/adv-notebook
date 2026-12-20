"""FastAPI router for R41-F22 (R11 CRDT Multiplayer Co-Editing & Presence)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from collab.crdt.r11_crdt_multiplayer_co_editing_presence_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CollabCrdtCreateRequest,
    CollabCrdtListResponse,
    CollabCrdtRunResponse,
    CollabCrdtUpdateRequest,
    CrdtMergeRequest,
    CrdtMergeResponse,
)
from collab.crdt.r11_crdt_multiplayer_co_editing_presence_service import (
    get_collab_crdt_service,
)
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F22 Collab CRDT Presence"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=CollabCrdtRunResponse, status_code=201)
    async def create_crdt_snapshot(
        payload: CollabCrdtCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CollabCrdtRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_collab_crdt_service().create_snapshot(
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
                detail=sanitize_internal_error("collab_crdt_presence.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def crdt_snapshot_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_collab_crdt_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=CollabCrdtListResponse)
    async def list_crdt_snapshots(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CollabCrdtListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_collab_crdt_service().list_snapshots(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("collab_crdt_presence.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=CollabCrdtRunResponse)
    async def get_crdt_snapshot(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CollabCrdtRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_collab_crdt_service().get_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("collab_crdt_presence.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=CollabCrdtRunResponse)
    async def update_crdt_snapshot(
        run_id: str,
        payload: CollabCrdtUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CollabCrdtRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_collab_crdt_service().update_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("collab_crdt_presence.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_crdt_snapshot(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_collab_crdt_service().delete_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("collab_crdt_presence.op_5", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/merge", response_model=CrdtMergeResponse)
    async def merge_crdt_snapshot_state(
        run_id: str,
        payload: CrdtMergeRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtMergeResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_collab_crdt_service().merge_state(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                request=payload,
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("collab_crdt_presence.op_7", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_crdt_snapshot(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_collab_crdt_service().get_snapshot(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_collab_crdt_service().stream_events(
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
                detail=sanitize_internal_error("collab_crdt_presence.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
