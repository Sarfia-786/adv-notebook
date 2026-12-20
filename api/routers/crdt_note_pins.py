"""FastAPI router for R41-F63: R11 Multiplayer CRDT Research Notebook & Note Pins."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.crdt_note_pins.crdt_note_pins_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CrdtNoteCreateRequest,
    CrdtNoteListResponse,
    CrdtNoteRunResponse,
    CrdtNoteSyncRequest,
    CrdtNoteSyncResponse,
    CrdtNoteUpdateRequest,
)
from research.crdt_note_pins.crdt_note_pins_service import get_crdt_note_pins_service

router = APIRouter(tags=["R41-F63 CRDT Note Pins"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=CrdtNoteRunResponse, status_code=201)
    async def create_crdt_note_run(
        payload: CrdtNoteCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtNoteRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_crdt_note_pins_service().create_run(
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
                detail=sanitize_internal_error("crdt_note_pins.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def crdt_note_pins_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_note_pins_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=CrdtNoteListResponse)
    async def list_crdt_note_runs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CrdtNoteListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_note_pins_service().list_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=CrdtNoteRunResponse)
    async def get_crdt_note_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CrdtNoteRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_note_pins_service().get_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=CrdtNoteRunResponse)
    async def update_crdt_note_run(
        run_id: str,
        payload: CrdtNoteUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtNoteRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_note_pins_service().update_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_crdt_note_run(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_crdt_note_pins_service().delete_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/sync", response_model=CrdtNoteSyncResponse)
    async def sync_crdt_note_pins(
        run_id: str,
        payload: CrdtNoteSyncRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtNoteSyncResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_note_pins_service().sync_notes(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("crdt_note_pins.sync", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_crdt_note_run(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_crdt_note_pins_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
