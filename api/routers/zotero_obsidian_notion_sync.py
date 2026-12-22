"""FastAPI router for R41-F08 (Zotero/Obsidian/Notion Sync & MCP API)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from core.zotero_obsidian_notion.zotero_obsidian_notion_sync_mcp_api_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    KnowledgeSyncCreateRequest,
    KnowledgeSyncListResponse,
    KnowledgeSyncRunResponse,
    KnowledgeSyncUpdateRequest,
)
from core.zotero_obsidian_notion.zotero_obsidian_notion_sync_mcp_api_service import (
    get_knowledge_sync_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F08 Knowledge Sync & MCP"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=KnowledgeSyncRunResponse, status_code=201)
    async def create_knowledge_sync(
        payload: KnowledgeSyncCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> KnowledgeSyncRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_knowledge_sync_service().create_sync(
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
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def knowledge_sync_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_knowledge_sync_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=KnowledgeSyncListResponse)
    async def list_knowledge_syncs(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> KnowledgeSyncListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_knowledge_sync_service().list_syncs(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=KnowledgeSyncRunResponse)
    async def get_knowledge_sync(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> KnowledgeSyncRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_knowledge_sync_service().get_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=KnowledgeSyncRunResponse)
    async def update_knowledge_sync(
        run_id: str,
        payload: KnowledgeSyncUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> KnowledgeSyncRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_knowledge_sync_service().update_sync(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_knowledge_sync(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_knowledge_sync_service().delete_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_knowledge_sync(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_knowledge_sync_service().get_sync(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_knowledge_sync_service().stream_events(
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
                detail=sanitize_internal_error("zotero_obsidian_notion_sync.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
