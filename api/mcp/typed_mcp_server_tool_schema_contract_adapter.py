"""SurrealDB repository, strict schema validator & capability guard for R41-F12."""

from __future__ import annotations

from typing import Any

from api.mcp.typed_mcp_server_tool_schema_contract_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import AuthenticationError, InvalidInputError

_TYPE_MAP: dict[str, type[Any]] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def validate_mcp_invocation(
    *,
    tool_name: str,
    tool_schema: dict[str, Any],
    arguments: dict[str, Any],
    required_capability: str,
    granted_capabilities: list[str],
) -> tuple[bool, str]:
    """Enforce R22 capability token check + strict JSON-Schema parameter validation.

    Returns `(capability_verified, schema_digest)`.
    """
    if required_capability not in granted_capabilities:
        raise AuthenticationError(
            f"Missing required MCP capability '{required_capability}' for tool '{tool_name}'."
        )

    required_fields = tool_schema.get("required", [])
    if isinstance(required_fields, list):
        for field in required_fields:
            if str(field) not in arguments:
                raise InvalidInputError(
                    f"MCP tool '{tool_name}' missing required argument '{field}'."
                )

    props = tool_schema.get("properties", {})
    if isinstance(props, dict):
        if tool_schema.get("additionalProperties") is False:
            extra = sorted(set(arguments.keys()) - set(props.keys()))
            if extra:
                raise InvalidInputError(
                    f"MCP tool '{tool_name}' received disallowed arguments: {', '.join(extra)}."
                )
        for key, spec in props.items():
            if key not in arguments or not isinstance(spec, dict):
                continue
            expected_type_name = spec.get("type")
            if isinstance(expected_type_name, str) and expected_type_name in _TYPE_MAP:
                expected_py = _TYPE_MAP[expected_type_name]
                val = arguments[key]
                if (
                    expected_type_name == "number"
                    and isinstance(val, (int, float))
                    and not isinstance(val, bool)
                ):
                    continue
                if expected_type_name == "integer" and isinstance(val, bool):
                    raise InvalidInputError(
                        f"MCP argument '{key}' must be integer, got boolean."
                    )
                if not isinstance(val, expected_py):
                    raise InvalidInputError(
                        f"MCP argument '{key}' must be '{expected_type_name}'."
                    )

    digest = sha256_hex(canonical_json({"tool": tool_name, "schema": tool_schema}))
    return True, digest


def validate_and_authorize_mcp_invocation(
    *,
    tool_name: str,
    arguments: dict[str, Any],
    json_schema: dict[str, Any],
    granted_capabilities: list[str],
    required_capabilities: list[str],
    requires_hitl: bool = False,
    hitl_approved: bool = False,
) -> dict[str, Any]:
    """Validate MCP arguments against JSON Schema, capabilities, and HITL gate.

    Returns a non-raising structured decision dictionary with a deterministic
    `invocation_sha256` digest.
    """
    validation_errors: list[str] = []

    required_fields = json_schema.get("required", [])
    if isinstance(required_fields, list):
        for field in required_fields:
            field_name = str(field)
            if field_name not in arguments:
                validation_errors.append(f"Missing required argument '{field_name}'.")

    props = json_schema.get("properties", {})
    if isinstance(props, dict):
        if json_schema.get("additionalProperties") is False:
            extra = sorted(set(arguments.keys()) - set(props.keys()))
            for extra_key in extra:
                validation_errors.append(
                    f"Disallowed additional argument '{extra_key}'."
                )
        for key, spec in props.items():
            if key not in arguments or not isinstance(spec, dict):
                continue
            expected_type_name = spec.get("type")
            if isinstance(expected_type_name, str) and expected_type_name in _TYPE_MAP:
                expected_py = _TYPE_MAP[expected_type_name]
                val = arguments[key]
                if expected_type_name == "number":
                    if not isinstance(val, (int, float)) or isinstance(val, bool):
                        validation_errors.append(f"Argument '{key}' must be 'number'.")
                elif expected_type_name == "integer":
                    if isinstance(val, bool) or not isinstance(val, int):
                        validation_errors.append(f"Argument '{key}' must be 'integer'.")
                elif not isinstance(val, expected_py):
                    validation_errors.append(
                        f"Argument '{key}' must be '{expected_type_name}'."
                    )

    granted_set = set(granted_capabilities)
    missing_capabilities = sorted(
        {cap for cap in required_capabilities if cap not in granted_set}
    )

    if validation_errors:
        allowed = False
        status = "schema_invalid"
    elif missing_capabilities:
        allowed = False
        status = "capability_denied"
    elif requires_hitl and not hitl_approved:
        allowed = False
        status = "pending_hitl"
    else:
        allowed = True
        status = "allowed"

    invocation_sha256 = sha256_hex(
        canonical_json(
            {
                "tool_name": tool_name,
                "arguments": arguments,
                "json_schema": json_schema,
                "granted_capabilities": sorted(set(granted_capabilities)),
                "required_capabilities": sorted(set(required_capabilities)),
                "requires_hitl": requires_hitl,
                "hitl_approved": hitl_approved,
                "allowed": allowed,
                "status": status,
                "validation_errors": validation_errors,
                "missing_capabilities": missing_capabilities,
            }
        )
    )

    return {
        "tool_name": tool_name,
        "allowed": allowed,
        "status": status,
        "validation_errors": validation_errors,
        "missing_capabilities": missing_capabilities,
        "invocation_sha256": invocation_sha256,
    }


class McpGatewayRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_mcp_tool_invocations_f12`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
