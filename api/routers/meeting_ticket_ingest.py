"""FastAPI router for R41-F55 (R10 Meeting-Series & R21 Ticket-Cluster Auto-Ingest)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    IngestBatchRequest,
    MeetingTicketIngestCreateRequest,
    MeetingTicketIngestListResponse,
    MeetingTicketIngestRunResponse,
    MeetingTicketIngestUpdateRequest,
    PipelineStatus,
)
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_service import (
    get_meeting_ticket_ingest_service,
)

router = APIRouter(tags=["R41-F55 Meeting & Ticket Auto-Ingest"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=MeetingTicketIngestRunResponse, status_code=201)
    async def create_meeting_ticket_ingest(
        payload: MeetingTicketIngestCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MeetingTicketIngestRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            (
                result,
                replayed,
            ) = await get_meeting_ticket_ingest_service().create_pipeline(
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
                detail=sanitize_internal_error("meeting_ticket_ingest.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def meeting_ticket_ingest_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meeting_ticket_ingest.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=MeetingTicketIngestListResponse)
    async def list_meeting_ticket_ingests(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: PipelineStatus | None = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MeetingTicketIngestListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().list_pipelines(
                tenant_id=auth.tenant_id,
                limit=limit,
                offset=offset,
                status=status,
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meeting_ticket_ingest.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=MeetingTicketIngestRunResponse)
    async def get_meeting_ticket_ingest(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> MeetingTicketIngestRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().get_pipeline(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meeting_ticket_ingest.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=MeetingTicketIngestRunResponse)
    async def update_meeting_ticket_ingest(
        run_id: str,
        payload: MeetingTicketIngestUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MeetingTicketIngestRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().update_pipeline(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meeting_ticket_ingest.update", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/ingest-batch",
        response_model=MeetingTicketIngestRunResponse,
    )
    async def ingest_meeting_ticket_batch(
        run_id: str,
        payload: IngestBatchRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> MeetingTicketIngestRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().ingest_batch(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error(
                    "meeting_ticket_ingest.ingest_batch", exc
                ),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_meeting_ticket_ingest(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_meeting_ticket_ingest_service().delete_pipeline(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("meeting_ticket_ingest.delete", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_meeting_ticket_ingest(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_meeting_ticket_ingest_service().get_pipeline(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_meeting_ticket_ingest_service().stream_events(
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
                detail=sanitize_internal_error("meeting_ticket_ingest.stream", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
