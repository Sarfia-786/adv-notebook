"""FastAPI router for R41-F02 (R02 646-Lang Multi-Speaker Podcasts)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from core.r02.r02_646_lang_multi_speaker_podcasts_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    PodcastCompileRequest,
    PodcastCompileResponse,
    PodcastV2CreateRequest,
    PodcastV2ListResponse,
    PodcastV2RunResponse,
    PodcastV2UpdateRequest,
)
from core.r02.r02_646_lang_multi_speaker_podcasts_service import get_podcast_v2_service
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F02 Podcasts V2"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=PodcastV2RunResponse, status_code=201)
    async def create_podcast_v2(
        payload: PodcastV2CreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastV2RunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_podcast_v2_service().create_episode(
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
                detail=sanitize_internal_error("r02_podcasts_v2.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def podcast_v2_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_podcast_v2_service().repository.probe_healthz(auth.tenant_id)

    @router.get(prefix, response_model=PodcastV2ListResponse)
    async def list_podcasts_v2(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PodcastV2ListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_v2_service().list_episodes(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_podcasts_v2.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=PodcastV2RunResponse)
    async def get_podcast_v2(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> PodcastV2RunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_v2_service().get_episode(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_podcasts_v2.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=PodcastV2RunResponse)
    async def update_podcast_v2(
        run_id: str,
        payload: PodcastV2UpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastV2RunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_v2_service().update_episode(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_podcasts_v2.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_podcast_v2(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_v2_service().delete_episode(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_podcasts_v2.op_5", exc),
            ) from exc

    @router.post(
        f"{prefix}/{{run_id}}/compile",
        response_model=PodcastCompileResponse,
    )
    async def compile_podcast_v2(
        run_id: str,
        payload: PodcastCompileRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> PodcastCompileResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_podcast_v2_service().compile_podcast_ssml(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except HTTPException:
            raise
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("r02_podcasts_v2.compile", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_podcast_v2(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_podcast_v2_service().get_episode(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_podcast_v2_service().stream_events(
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
                detail=sanitize_internal_error("r02_podcasts_v2.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
