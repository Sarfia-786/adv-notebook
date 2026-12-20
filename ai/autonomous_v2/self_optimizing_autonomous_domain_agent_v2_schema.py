"""Pydantic v2 contract schemas for R41-F35 (Self-Optimizing Autonomous Domain Agent v2)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F35"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_autonomous_agent_runs_f35"
CANONICAL_ROUTE = "/api/v2/adv_notebook/self-optimizing-autonomous-domain-agent-v2"
ALIAS_ROUTE = "/api/v2/adv_notebook/autonomous-v2"
EVENT_TYPE = "com.strataiq.r41.self_optimizing_autonomous_domain_agent_v2.v1"

AgentRunStatus = Literal["planned", "executing", "completed", "halted"]


class PlanStepInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=160)
    depends_on: list[str] = Field(default_factory=list, max_length=16)


class AutonomousAgentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_name: str = Field(min_length=1, max_length=120)
    goal: str = Field(min_length=3, max_length=1000)
    max_steps: int = Field(default=8, ge=1, le=25)
    sandbox_spinup_ms: float = Field(default=420.0, gt=0.0, le=30000.0)
    plan_steps: list[PlanStepInput] = Field(min_length=1, max_length=25)


class AutonomousAgentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    add_steps: list[PlanStepInput] = Field(default_factory=list)
    status_override: Optional[
        Literal["planned", "executing", "completed", "halted"]
    ] = None


class AutonomousAgentRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    agent_name: str
    goal: str
    max_steps: int
    sandbox_spinup_ms: float
    spinup_sla_met: bool
    execution_order: list[str]
    step_count: int
    plan_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class AutonomousAgentListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[AutonomousAgentRunResponse]
    total: int
    degraded: bool = False
