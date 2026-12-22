"""FastAPI router for R41-F72: Immutable Research Provenance & Audit Ledger (R07)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.provenance_audit_ledger.provenance_audit_ledger_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ProvenanceLedgerCreateRequest,
    ProvenanceLedgerListResponse,
    ProvenanceLedgerRunResponse,
    ProvenanceLedgerUpdateRequest,
    ProvenanceVerifyRequest,
    ProvenanceVerifyResponse,
)
from research.provenance_audit_ledger.provenance_audit_ledger_service import (
    get_provenance_audit_ledger_service,
)

router = APIRouter(tags=["R41-F72 Provenance Audit Ledger"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=ProvenanceLedgerRunResponse, status_code=201)
    async def create_provenance_ledger(
        payload: ProvenanceLedgerCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ProvenanceLedgerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_provenance_audit_ledger_service().create_ledger(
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
                detail=sanitize_internal_error("provenance_audit_ledger.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def provenance_ledger_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_provenance_audit_ledger_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=ProvenanceLedgerListResponse)
    async def list_provenance_ledgers(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ProvenanceLedgerListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_provenance_audit_ledger_service().list_ledgers(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=ProvenanceLedgerRunResponse)
    async def get_provenance_ledger(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> ProvenanceLedgerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_provenance_audit_ledger_service().get_ledger(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=ProvenanceLedgerRunResponse)
    async def update_provenance_ledger(
        run_id: str,
        payload: ProvenanceLedgerUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ProvenanceLedgerRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_provenance_audit_ledger_service().update_ledger(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_provenance_ledger(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_provenance_audit_ledger_service().delete_ledger(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.delete", exc),
            ) from exc

    @router.post(f"{prefix}/{{run_id}}/verify", response_model=ProvenanceVerifyResponse)
    async def run_provenance_verify_action(
        run_id: str,
        payload: ProvenanceVerifyRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> ProvenanceVerifyResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_provenance_audit_ledger_service().verify_chain(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("provenance_audit_ledger.verify", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_provenance_ledger(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_provenance_audit_ledger_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
