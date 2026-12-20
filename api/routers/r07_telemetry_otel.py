"""FastAPI router for R41-F11 (R07 Telemetry, Error & Usage Metering Hook)."""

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
from open_notebook.exceptions import OpenNotebookError
from telemetry.otel.r07_telemetry_error_usage_metering_hook_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    TelemetryCreateRequest,
    TelemetryListResponse,
    TelemetryRunResponse,
    TelemetryUpdateRequest,
)
from telemetry.otel.r07_telemetry_error_usage_metering_hook_service import (
    get_telemetry_service,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["R41-F11 Telemetry OTel"])


def _internal_error(action: str, exc: Exception) -> HTTPException:
    correlation_id = uuid.uuid4().hex[:12]
    logger.exception("Telemetry %s failed [correlation_id=%s]", action, correlation_id)
    return HTTPException(
        status_code=500,
        detail=f"Internal server error during telemetry {action} (correlation_id={correlation_id}).",
    )


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=TelemetryRunResponse, status_code=201)
    async def ingest_telemetry_window(
        payload: TelemetryCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> TelemetryRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_telemetry_service().ingest_window(
                tenant_id=auth.tenant_id,
                idempotency_key=idempotency_key,
                request=payload,
            )
            response.status_code = 200 if replayed else 201
            return result
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("ingest", exc) from exc

    @router.get(f"{prefix}/healthz")
    async def telemetry_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_telemetry_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=TelemetryListResponse)
    async def list_telemetry_windows(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> TelemetryListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_telemetry_service().list_windows(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("list", exc) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=TelemetryRunResponse)
    async def get_telemetry_window(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> TelemetryRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_telemetry_service().get_window(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("read", exc) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=TelemetryRunResponse)
    async def update_telemetry_window(
        run_id: str,
        payload: TelemetryUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> TelemetryRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_telemetry_service().update_window(
                tenant_id=auth.tenant_id,
                run_id=run_id,
                request=payload,
                actor_roles=auth.roles,
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("update", exc) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_telemetry_window(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_telemetry_service().delete_window(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except (ProdAuthError, OpenNotebookError):
            raise
        except Exception as exc:
            raise _internal_error("delete", exc) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_telemetry_window(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_telemetry_service().get_window(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_telemetry_service().stream_events(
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
