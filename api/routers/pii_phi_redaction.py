"""FastAPI router for R41-F70: Automated PII/PHI Redaction Before Cloud Synthesis."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.pii_phi_redaction.pii_phi_redaction_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PiiRedactionActionRequest,
    PiiRedactionActionResponse,
    PiiRedactionCreateRequest,
    PiiRedactionListResponse,
    PiiRedactionRunResponse,
    PiiRedactionUpdateRequest,
)
from research.pii_phi_redaction.pii_phi_redaction_service import (
    get_pii_phi_redaction_service,
)

router = APIRouter(tags=["R41-F70 PII/PHI Redaction"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PiiRedactionRunResponse, status_code=201)
    async def create_pii_redaction(
        payload: PiiRedactionCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PiiRedactionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_pii_phi_redaction_service().create_redaction_policy(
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
                detail=sanitize_internal_error("pii_phi_redaction.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def pii_redaction_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pii_phi_redaction_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=PiiRedactionListResponse)
    async def list_pii_redactions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PiiRedactionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pii_phi_redaction_service().list_redaction_policies(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PiiRedactionRunResponse)
    async def get_pii_redaction(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PiiRedactionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pii_phi_redaction_service().get_redaction_policy(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PiiRedactionRunResponse)
    async def update_pii_redaction(
        run_id: str,
        payload: PiiRedactionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PiiRedactionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pii_phi_redaction_service().update_redaction_policy(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_pii_redaction(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_pii_phi_redaction_service().delete_redaction_policy(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/redact", response_model=PiiRedactionActionResponse
    )
    async def run_pii_redaction_action(
        run_id: str,
        payload: PiiRedactionActionRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PiiRedactionActionResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_pii_phi_redaction_service().redact_text(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("pii_phi_redaction.redact", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_pii_redaction(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_pii_phi_redaction_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
