"""Pydantic v2 schemas for R41-F71: SurrealDB-to-Postgres/pgvector Unified Storage Option."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F71"
TABLE_NAME = "adv_notebook_pgvector_unified_storage_f71"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/surrealdb-to-postgres-pgvector-unified-storage-option"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f71"
SCHEMA_VERSION = "1.0.0"


class PgStorageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_schema: str = Field(default="adv_notebook", pattern="^[a-z][a-z0-9_]{1,40}$")
    table_name: str = Field(
        min_length=2, max_length=60, pattern="^[a-z][a-z0-9_]{1,59}$"
    )
    embedding_dims: int = Field(default=1536, ge=64, le=4096)
    enable_rls: bool = Field(default=True)
    hnsw_m: int = Field(default=16, ge=4, le=64)


class PgStorageUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    enable_rls: Optional[bool] = Field(default=None)


class PgStoragePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_schema: str = Field(default="adv_notebook", pattern="^[a-z][a-z0-9_]{1,40}$")
    table_name: str = Field(
        min_length=2, max_length=60, pattern="^[a-z][a-z0-9_]{1,59}$"
    )
    embedding_dims: int = Field(default=1536, ge=64, le=4096)
    enable_rls: bool = Field(default=True)
    hnsw_m: int = Field(default=16, ge=4, le=64)
    include_recursive_cte_graph: bool = Field(default=True)


class PgStoragePlanResponse(BaseModel):
    run_id: str
    tenant_id: str
    ddl_sql: str
    rls_policy_sql: str
    recursive_cte_sql: str
    rls_enforced: bool
    parity_checks: dict[str, bool]
    plan_sha256: str


class PgStorageRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    target_schema: str
    table_name: str
    embedding_dims: int
    rls_enforced: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class PgStorageListResponse(BaseModel):
    items: list[PgStorageRunResponse]
    total: int
    limit: int
    offset: int
