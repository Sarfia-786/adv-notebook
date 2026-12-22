"""FastAPI router for R41-F06 (R11 CRDT Multiplayer Research Notes)."""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import (
    NO_STORE_HEADERS,
    ProdAuthContext,
    ProdAuthError,
    require_prod_auth,
)
from core.r11.r11_crdt_multiplayer_research_notes_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CrdtNotesCreateRequest,
    CrdtNotesListResponse,
    CrdtNotesRunResponse,
    CrdtNotesUpdateRequest,
)
from core.r11.r11_crdt_multiplayer_research_notes_service import get_crdt_notes_service
from open_notebook.exceptions import OpenNotebookError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["R41-F06 CRDT Notes"])


def _internal_error(action: str, exc: Exception) -> HTTPException:
    correlation_id = uuid.uuid4().hex[:12]
    logger.exception("CRDT notes %s failed [correlation_id=%s]", action, correlation_id)
    return HTTPException(
        status_code=500,
        detail=f"Internal server error during CRDT notes {action} (correlation_id={correlation_id}).",
    )


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=CrdtNotesRunResponse, status_code=201)
    async def create_crdt_notes(
        payload: CrdtNotesCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtNotesRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_crdt_notes_service().create_note_run(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
                actor_id=auth.actor_id,
                actor_roles=auth.roles,
            )
            response.status_code = 200 if replayed else 201
            return result
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("create", exc) from exc

    @router.get(f"{prefix}/healthz")
    async def crdt_notes_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_crdt_notes_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=CrdtNotesListResponse)
    async def list_crdt_notes(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CrdtNotesListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_notes_service().list_note_runs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("list", exc) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=CrdtNotesRunResponse)
    async def get_crdt_notes(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> CrdtNotesRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_notes_service().get_note_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("read", exc) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=CrdtNotesRunResponse)
    async def update_crdt_notes(
        run_id: str,
        payload: CrdtNotesUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> CrdtNotesRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_notes_service().update_note_run(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("update", exc) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_crdt_notes(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_crdt_notes_service().delete_note_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("delete", exc) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_crdt_notes(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_crdt_notes_service().get_note_run(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_crdt_notes_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("stream", exc) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
