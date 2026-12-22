"""Pydantic v2 contract schemas for R41-F43 (Full-Precision Spreadsheet & DuckDB Quantitative Querying)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F43"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_duckdb_quant_queries_f43"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/full-precision-spreadsheet-duckdb-quantitative-querying"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/duckdb-quant"
EVENT_TYPE = (
    "com.strataiq.r41.full_precision_spreadsheet_duckdb_quantitative_querying.v1"
)

DuckdbQuantStatus = Literal["executed", "cached", "aborted"]


class DuckdbQuantCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_name: str = Field(min_length=1, max_length=120)
    sql_query: str = Field(min_length=6, max_length=4096)
    dataset_rows: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    row_count: int = Field(default=100000, ge=1, le=50000000)
    column_count: int = Field(default=24, ge=1, le=1000)
    truncated_rows: int = Field(default=0, ge=0)


class DuckdbQuantUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    sql_query: Optional[str] = Field(default=None, min_length=6, max_length=4096)
    status_override: Optional[Literal["executed", "cached", "aborted"]] = None


class DuckdbQuantRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    dataset_name: str
    sql_query: str
    row_count: int
    column_count: int
    truncated_rows: int
    zero_truncation_sla_met: bool
    query_plan_sha256: str
    result_columns: list[str] = Field(default_factory=list)
    result_rows: list[dict[str, Any]] = Field(default_factory=list)
    execution_engine: str = "sqlite3_readonly_sandbox"
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class DuckdbQuantListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[DuckdbQuantRunResponse]
    total: int
    degraded: bool = False
