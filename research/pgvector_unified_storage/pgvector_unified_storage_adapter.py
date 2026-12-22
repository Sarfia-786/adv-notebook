"""SurrealDB repository and PG17/pgvector RLS migration planner for R41-F71."""

from __future__ import annotations

from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.pgvector_unified_storage.pgvector_unified_storage_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


def compile_pg17_pgvector_migration_plan(
    *,
    run_id: str,
    tenant_id: str,
    target_schema: str,
    table_name: str,
    embedding_dims: int = 1536,
    enable_rls: bool = True,
    hnsw_m: int = 16,
    include_recursive_cte_graph: bool = True,
) -> dict[str, Any]:
    """Generate parameterized Postgres 17 + pgvector DDL, RLS policies, and recursive CTE graph query."""
    fq_table = f"{target_schema}.{table_name}"
    ddl_sql = (
        f"CREATE SCHEMA IF NOT EXISTS {target_schema};\n"
        "CREATE EXTENSION IF NOT EXISTS vector;\n"
        f"CREATE TABLE IF NOT EXISTS {fq_table} (\n"
        "  id TEXT PRIMARY KEY,\n"
        "  tenant_id TEXT NOT NULL,\n"
        "  idempotency_key TEXT NOT NULL,\n"
        "  payload_json JSONB NOT NULL,\n"
        f"  embedding vector({embedding_dims}),\n"
        "  version INTEGER NOT NULL DEFAULT 1,\n"
        "  deleted_at TIMESTAMPTZ NULL,\n"
        "  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),\n"
        "  UNIQUE (tenant_id, idempotency_key)\n"
        ");\n"
        f"CREATE INDEX IF NOT EXISTS idx_{table_name}_hnsw ON {fq_table} "
        f"USING hnsw (embedding vector_cosine_ops) WITH (m = {hnsw_m}, ef_construction = 64);"
    )
    rls_policy_sql = ""
    if enable_rls:
        rls_policy_sql = (
            f"ALTER TABLE {fq_table} ENABLE ROW LEVEL SECURITY;\n"
            f"ALTER TABLE {fq_table} FORCE ROW LEVEL SECURITY;\n"
            f"CREATE POLICY {table_name}_tenant_isolation ON {fq_table} "
            "USING (tenant_id = current_setting('app.current_tenant_id', true));"
        )
    recursive_cte_sql = ""
    if include_recursive_cte_graph:
        recursive_cte_sql = (
            "WITH RECURSIVE graph_hop(node_id, depth) AS (\n"
            "  SELECT id, 0 FROM graph_nodes WHERE tenant_id = $1 AND id = $2\n"
            "  UNION ALL\n"
            "  SELECT e.target_id, gh.depth + 1 FROM graph_edges e\n"
            "  JOIN graph_hop gh ON e.source_id = gh.node_id\n"
            "  WHERE e.tenant_id = $1 AND gh.depth < 3\n"
            ") SELECT DISTINCT node_id, depth FROM graph_hop;"
        )
    parity_checks = {
        "pg17_jsonb_ready": True,
        "pgvector_hnsw_indexed": True,
        "multi_tenant_rls_enabled": enable_rls,
        "optimistic_locking_version": True,
        "recursive_cte_graph_parity": include_recursive_cte_graph,
    }
    plan_sha256 = sha256_hex(f"{ddl_sql}\n{rls_policy_sql}\n{recursive_cte_sql}")
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "ddl_sql": ddl_sql,
        "rls_policy_sql": rls_policy_sql,
        "recursive_cte_sql": recursive_cte_sql,
        "rls_enforced": enable_rls,
        "parity_checks": parity_checks,
        "plan_sha256": plan_sha256,
    }


class PgvectorUnifiedStorageRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F71."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
