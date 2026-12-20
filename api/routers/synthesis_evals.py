"""FastAPI router for R41-F75: R16 Synthesis Prompt, Chunking & Citation-Mode Evals."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from open_notebook.exceptions import OpenNotebookError
from research.synthesis_evals.synthesis_evals_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    SynthesisEvalCreateRequest,
    SynthesisEvalListResponse,
    SynthesisEvalRunRequest,
    SynthesisEvalRunResponse,
    SynthesisEvalRunResponseAction,
    SynthesisEvalUpdateRequest,
)
from research.synthesis_evals.synthesis_evals_service import (
    get_synthesis_evals_service,
)

router = APIRouter(tags=["R41-F75 Synthesis Evals"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=SynthesisEvalRunResponse, status_code=201)
    async def create_synthesis_eval(
        payload: SynthesisEvalCreateRequest,
        response: Response,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SynthesisEvalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result = await get_synthesis_evals_service().create_eval(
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
                detail=sanitize_internal_error("synthesis_evals.create", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def synthesis_evals_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_synthesis_evals_service().repository.probe_healthz(
                auth.tenant_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.healthz", exc),
            ) from exc

    @router.get(prefix, response_model=SynthesisEvalListResponse)
    async def list_synthesis_evals(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SynthesisEvalListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_synthesis_evals_service().list_evals(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.list", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=SynthesisEvalRunResponse)
    async def get_synthesis_eval(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> SynthesisEvalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_synthesis_evals_service().get_eval(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.get", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=SynthesisEvalRunResponse)
    async def update_synthesis_eval(
        run_id: str,
        payload: SynthesisEvalUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SynthesisEvalRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_synthesis_evals_service().update_eval(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.update", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_synthesis_eval(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            await get_synthesis_evals_service().delete_eval(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return {"deleted": True, "id": run_id}
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.delete", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/evaluate", response_model=SynthesisEvalRunResponseAction
    )
    async def run_synthesis_eval_action(
        run_id: str,
        payload: SynthesisEvalRunRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> SynthesisEvalRunResponseAction:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_synthesis_evals_service().run_eval(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("synthesis_evals.evaluate", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_synthesis_eval(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        return StreamingResponse(
            get_synthesis_evals_service().stream_events(
                tenant_id=auth.tenant_id, run_id=run_id
            ),
            media_type="text/event-stream",
            headers=NO_STORE_HEADERS,
        )


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
