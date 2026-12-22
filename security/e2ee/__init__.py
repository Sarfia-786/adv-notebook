"""R08 Zero-Knowledge E2EE Sensitive Vault Mode (`R41-F18`) package."""

from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_adapter import (
    AES_GCM_ALGORITHM,
    E2eeVaultRepository,
    build_vault_aad,
    derive_tenant_vault_key,
    rotate_vault_envelope,
    seal_vault_payload,
)
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    E2eeVaultCreateRequest,
    E2eeVaultListResponse,
    E2eeVaultRunResponse,
    E2eeVaultUpdateRequest,
)
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_service import (
    E2eeVaultService,
    get_e2ee_vault_service,
    reset_e2ee_vault_service,
)

__all__ = [
    "AES_GCM_ALGORITHM",
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "E2eeVaultCreateRequest",
    "E2eeVaultListResponse",
    "E2eeVaultRepository",
    "E2eeVaultRunResponse",
    "E2eeVaultService",
    "E2eeVaultUpdateRequest",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "build_vault_aad",
    "derive_tenant_vault_key",
    "get_e2ee_vault_service",
    "reset_e2ee_vault_service",
    "rotate_vault_envelope",
    "seal_vault_payload",
]
