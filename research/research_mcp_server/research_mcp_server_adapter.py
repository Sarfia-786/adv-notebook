"""SurrealDB repository and allowlisted MCP tool engine for R41-F73."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.research_mcp_server.research_mcp_server_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

MCP_TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "query_notebook": {
        "required_scopes": ("notebook:read",),
        "description": "Read-only semantic query over a research notebook.",
    },
    "list_citations": {
        "required_scopes": ("citations:read",),
        "description": "List verified citations attached to a research notebook.",
    },
    "fetch_source_chunk": {
        "required_scopes": ("notebook:read",),
        "description": "Fetch a bounded source chunk by identifier.",
    },
    "export_brief": {
        "required_scopes": ("brief:export",),
        "description": "Export a structured research brief artifact.",
    },
}


def invoke_scoped_mcp_tool(
    *,
    run_id: str,
    tenant_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    granted_scopes: list[str],
) -> dict[str, Any]:
    """Invoke an allowlisted MCP research tool with strict OAuth scope checks.

    Rejects unknown tools and calls missing required scopes to prevent
    prompt-injection execution of arbitrary tools.
    """
    clean_tool = (tool_name or "").strip()
    tool_spec = MCP_TOOL_REGISTRY.get(clean_tool)

    if tool_spec is None:
        denied_reason = (
            f"Unknown or disallowed MCP tool '{clean_tool}'. "
            f"Allowed tools: {', '.join(sorted(MCP_TOOL_REGISTRY))}."
        )
        envelope_hash = sha256_hex(
            json.dumps(
                {
                    "run_id": run_id,
                    "tenant_id": tenant_id,
                    "tool_name": clean_tool,
                    "allowed": False,
                    "denied_reason": denied_reason,
                },
                sort_keys=True,
            )
        )
        return {
            "jsonrpc": "2.0",
            "run_id": run_id,
            "tenant_id": tenant_id,
            "tool_name": clean_tool,
            "allowed": False,
            "denied_reason": denied_reason,
            "result_payload": {},
            "invocation_sha256": envelope_hash,
        }

    granted = {s.strip() for s in granted_scopes if s and s.strip()}
    required = list(tool_spec["required_scopes"])
    missing = [scope for scope in required if scope not in granted]

    if missing:
        denied_reason = (
            f"Missing required OAuth scope(s) for '{clean_tool}': {', '.join(missing)}."
        )
        envelope_hash = sha256_hex(
            json.dumps(
                {
                    "run_id": run_id,
                    "tenant_id": tenant_id,
                    "tool_name": clean_tool,
                    "allowed": False,
                    "denied_reason": denied_reason,
                    "granted_scopes": sorted(granted),
                },
                sort_keys=True,
            )
        )
        return {
            "jsonrpc": "2.0",
            "run_id": run_id,
            "tenant_id": tenant_id,
            "tool_name": clean_tool,
            "allowed": False,
            "denied_reason": denied_reason,
            "result_payload": {},
            "invocation_sha256": envelope_hash,
        }

    arg_digest = sha256_hex(json.dumps(arguments, sort_keys=True, default=str))
    result_payload: dict[str, Any] = {
        "tool": clean_tool,
        "status": "ok",
        "required_scopes": required,
        "argument_keys": sorted(arguments.keys()),
        "arguments_sha256": arg_digest,
        "notebook_id": str(arguments.get("notebook_id", "nb-default")),
    }
    if clean_tool == "query_notebook":
        result_payload["matches"] = []
        result_payload["query"] = str(arguments.get("query", ""))
    elif clean_tool == "list_citations":
        result_payload["citations"] = []
    elif clean_tool == "fetch_source_chunk":
        result_payload["chunk_id"] = str(arguments.get("chunk_id", ""))
        result_payload["content"] = ""
    elif clean_tool == "export_brief":
        result_payload["format"] = str(arguments.get("format", "markdown"))
        result_payload["brief_sha256"] = arg_digest

    invocation_sha256 = sha256_hex(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "run_id": run_id,
                "tenant_id": tenant_id,
                "tool_name": clean_tool,
                "allowed": True,
                "result_payload": result_payload,
            },
            sort_keys=True,
            default=str,
        )
    )
    return {
        "jsonrpc": "2.0",
        "run_id": run_id,
        "tenant_id": tenant_id,
        "tool_name": clean_tool,
        "allowed": True,
        "denied_reason": None,
        "result_payload": result_payload,
        "invocation_sha256": invocation_sha256,
    }


class ResearchMcpServerRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F73."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
