"""SurrealDB repository and real read-only SQL sandbox engine for R41-F43."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.duckdb_quant.full_precision_spreadsheet_duckdb_quantitative_querying_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

_SQL_COMMENT_RE = re.compile(r"(--[^\n]*|/\*.*?\*/)", re.DOTALL)
_READONLY_START_PATTERN = re.compile(r"^(?:SELECT|WITH)\b", re.IGNORECASE)
_FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|ATTACH|DETACH|COPY|PRAGMA|CREATE|TRUNCATE|"
    r"VACUUM|REINDEX|REPLACE|LOAD_EXTENSION|READ_CSV|READ_CSV_AUTO|READ_PARQUET|"
    r"READ_JSON|READ_JSON_AUTO|HTTPFS)\b",
    re.IGNORECASE,
)
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_]")


def _sanitize_identifier(name: str, fallback: str = "dataset") -> str:
    cleaned = _SAFE_IDENT_RE.sub("_", name.strip())
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}"
    return cleaned[:64]


def validate_readonly_sql(sql: str) -> str:
    """Validate that a SQL statement is strictly read-only, single-statement, and free of external file/SSRF functions."""
    stripped = _SQL_COMMENT_RE.sub(" ", sql).strip()
    if not stripped:
        raise InvalidInputError("SQL query must not be empty.")
    if ";" in stripped:
        raise InvalidInputError("Multi-statement SQL queries are not permitted.")
    if _READONLY_START_PATTERN.match(stripped) is None:
        raise InvalidInputError("SQL query must start with SELECT or WITH.")
    match = _FORBIDDEN_SQL_PATTERN.search(stripped)
    if match is not None:
        raise InvalidInputError(
            f"Forbidden SQL keyword or external-access function detected in read-only sandbox: {match.group(1).upper()}."
        )
    return stripped


def _readonly_sqlite_authorizer(
    action: int,
    arg1: str | None,
    arg2: str | None,
    dbname: str | None,
    source: str | None,
) -> int:
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def execute_sandboxed_sql(
    *,
    dataset_name: str,
    sql_query: str,
    dataset_rows: list[dict[str, Any]],
    max_result_rows: int = 500,
) -> dict[str, Any]:
    """Execute validated read-only SQL against real dataset rows in an isolated in-memory SQL engine."""
    sanitized_sql = validate_readonly_sql(sql_query)
    if not dataset_rows:
        return {
            "executed": False,
            "engine": "metadata_plan_only",
            "columns": [],
            "rows": [],
            "row_count": 0,
            "column_count": 0,
            "truncated_rows": 0,
        }

    table_ident = _sanitize_identifier(dataset_name, fallback="dataset")
    col_names: list[str] = []
    for row in dataset_rows:
        for k in row.keys():
            safe_k = _sanitize_identifier(str(k), fallback="col")
            if safe_k not in col_names:
                col_names.append(safe_k)
    if not col_names:
        raise InvalidInputError("dataset_rows must contain at least one column.")

    conn = sqlite3.connect(":memory:")
    try:
        cols_ddl = ", ".join(f'"{c}"' for c in col_names)
        conn.execute(f'CREATE TABLE "{table_ident}" ({cols_ddl})')
        placeholders = ", ".join("?" for _ in col_names)
        insert_sql = f'INSERT INTO "{table_ident}" ({cols_ddl}) VALUES ({placeholders})'
        # Map original keys to sanitized column names per row
        batch_values: list[tuple[Any, ...]] = []
        for row in dataset_rows:
            norm_row = {
                _sanitize_identifier(str(k), fallback="col"): v for k, v in row.items()
            }
            batch_values.append(tuple(norm_row.get(c) for c in col_names))
        conn.executemany(insert_sql, batch_values)
        # Also expose an alias view `dataset` if dataset_name != "dataset"
        if table_ident.lower() != "dataset":
            conn.execute(f'CREATE VIEW "dataset" AS SELECT * FROM "{table_ident}"')

        conn.set_authorizer(_readonly_sqlite_authorizer)
        cur = conn.execute(sanitized_sql)
        fetched = cur.fetchall()
        out_cols = [desc[0] for desc in (cur.description or [])]
        total_rows = len(fetched)
        truncated = max(0, total_rows - max_result_rows)
        capped = fetched[:max_result_rows]
        out_rows = [dict(zip(out_cols, r)) for r in capped]
        return {
            "executed": True,
            "engine": "sqlite3_readonly_sandbox",
            "columns": out_cols,
            "rows": out_rows,
            "row_count": total_rows,
            "column_count": len(out_cols),
            "truncated_rows": truncated,
        }
    except sqlite3.Error as exc:
        raise InvalidInputError(f"Sandboxed SQL execution failed: {exc}") from exc
    finally:
        conn.close()


def compute_query_plan_sha256(
    *,
    tenant_id: str,
    dataset_name: str,
    sql_query: str,
    row_count: int,
    column_count: int,
) -> str:
    """Compute a deterministic SHA-256 digest for the quantitative query plan."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "dataset_name": dataset_name,
                "sql_query": sql_query,
                "row_count": row_count,
                "column_count": column_count,
            }
        )
    )


class DuckdbQuantRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F43 quantitative queries."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
