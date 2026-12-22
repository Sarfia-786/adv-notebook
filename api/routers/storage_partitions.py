"""FastAPI router for R41-F17 (Postgres/Object-Store Partitioning & Backup)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from api.auth_guard import NO_STORE_HEADERS, ProdAuthContext, require_prod_auth
from core.prod_kernel import sanitize_internal_error
from db.storage.postgres_object_store_partitioning_backup_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    StoragePartitionCreateRequest,
    StoragePartitionListResponse,
    StoragePartitionRunResponse,
    StoragePartitionUpdateRequest,
)
from db.storage.postgres_object_store_partitioning_backup_service import (
    get_storage_partition_service,
)
from open_notebook.exceptions import OpenNotebookError

router = APIRouter(tags=["R41-F17 Storage Partitions"])


def _register_routes(prefix: str) -> None:
    @router.post(prefix, response_model=StoragePartitionRunResponse, status_code=201)
    async def create_storage_partition(
        payload: StoragePartitionCreateRequest,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> StoragePartitionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            result, replayed = await get_storage_partition_service().create_partition(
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
                detail=sanitize_internal_error("storage_partitions.op_1", exc),
            ) from exc

    @router.get(f"{prefix}/healthz")
    async def storage_partition_healthz(
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        return await get_storage_partition_service().repository.probe_healthz(
            auth.tenant_id
        )

    @router.get(prefix, response_model=StoragePartitionListResponse)
    async def list_storage_partitions(
        response: Response,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        status: Optional[str] = Query(default=None),
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StoragePartitionListResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_storage_partition_service().list_partitions(
                tenant_id=auth.tenant_id, limit=limit, offset=offset, status=status
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("storage_partitions.op_2", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}", response_model=StoragePartitionRunResponse)
    async def get_storage_partition(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StoragePartitionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_storage_partition_service().get_partition(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("storage_partitions.op_3", exc),
            ) from exc

    @router.patch(f"{prefix}/{{run_id}}", response_model=StoragePartitionRunResponse)
    async def update_storage_partition(
        run_id: str,
        payload: StoragePartitionUpdateRequest,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> StoragePartitionRunResponse:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_storage_partition_service().update_partition(
                tenant_id=auth.tenant_id, run_id=run_id, request=payload
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("storage_partitions.op_4", exc),
            ) from exc

    @router.delete(f"{prefix}/{{run_id}}")
    async def delete_storage_partition(
        run_id: str,
        response: Response,
        auth: ProdAuthContext = Depends(require_prod_auth(("editor", "admin"))),
    ) -> dict[str, Any]:
        response.headers.update(NO_STORE_HEADERS)
        try:
            return await get_storage_partition_service().delete_partition(
                tenant_id=auth.tenant_id, run_id=run_id
            )
        except OpenNotebookError:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=sanitize_internal_error("storage_partitions.op_5", exc),
            ) from exc

    @router.get(f"{prefix}/{{run_id}}/stream")
    async def stream_storage_partition(
        run_id: str,
        auth: ProdAuthContext = Depends(
            require_prod_auth(("viewer", "editor", "admin"))
        ),
    ) -> StreamingResponse:
        try:
            await get_storage_partition_service().get_partition(
                tenant_id=auth.tenant_id, run_id=run_id
            )
            return StreamingResponse(
                get_storage_partition_service().stream_events(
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
                detail=sanitize_internal_error("storage_partitions.op_6", exc),
            ) from exc


_register_routes(CANONICAL_ROUTE)
_register_routes(ALIAS_ROUTE)
