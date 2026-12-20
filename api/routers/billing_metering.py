"""FastAPI router for R41-F20 (Stripe/Usage Metering & Self-Serve Billing)."""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from billing.metering.stripe_usage_metering_self_serve_billing_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    BillingCreateRequest,
    BillingListResponse,
    BillingRunResponse,
    BillingUpdateRequest,
)
from billing.metering.stripe_usage_metering_self_serve_billing_service import (
    get_billing_service,
    verify_billing_webhook_signature,
)
from open_notebook.exceptions import OpenNotebookError
from open_notebook.utils.encryption import get_secret_from_env

router = APIRouter(tags=["R41-F20 Billing Metering"])


def _get_webhook_secret() -> str:
    stripe_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if stripe_secret:
        return stripe_secret
    fallback = get_secret_from_env("OPEN_NOTEBOOK_ENCRYPTION_KEY")
    return fallback.strip() if fallback else ""


def _register_routes(prefix: str) -> None:
    @router.post(f"{prefix}/webhook")
    async def billing_webhook(
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        raw_body = await request.body()
        signature = (
            request.headers.get("Stripe-Signature")
            or request.headers.get("X-Webhook-Signature")
            or ""
        )
        secret = _get_webhook_secret()
        if not secret or not verify_billing_webhook_signature(
            raw_body, signature, secret
        ):
            raise HTTPException(
                status_code=401, detail="Invalid billing webhook signature."
            )
        event_type = "unknown"
        if raw_body:
            try:
                parsed = json.loads(raw_body.decode("utf-8"))
                if isinstance(parsed, dict) and parsed.get("type"):
                    event_type = str(parsed["type"])
            except Exception:
                event_type = "unparsed"
        return {"received": True, "verified": True, "event_type": event_type}

    @router.post(prefix, response_model=BillingRunResponse, status_code=201)
    async def create_billing_entitlement(
        payload: BillingCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BillingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_billing_service().create_entitlement(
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
                status_code=500, detail="Billing entitlement create failed."
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def billing_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_billing_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=BillingListResponse)
    async def list_billing_entitlements(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BillingListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_billing_service().list_entitlements(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Billing entitlement list failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=BillingRunResponse)
    async def get_billing_entitlement(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> BillingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_billing_service().get_entitlement(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Billing entitlement read failed."
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=BillingRunResponse)
    async def update_billing_entitlement(
        run_id: str,
        payload: BillingUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> BillingRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_billing_service().update_entitlement(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Billing entitlement update failed."
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_billing_entitlement(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_billing_service().delete_entitlement(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Billing entitlement delete failed."
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_billing_entitlement(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_billing_service().get_entitlement(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_billing_service().stream_events(
                    tenant_id=auth.tenant_id, run_id=run_id
                ),
                media_type="text/event-stream",
                headers=dict(NO_STORE_HEADERS),
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Billing entitlement stream failed."
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
