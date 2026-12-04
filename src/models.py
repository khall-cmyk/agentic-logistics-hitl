"""Domain Pydantic schemas for shipments, cost-benefit options, agent outputs, and HITL audit logs."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
ActionCode = Literal[
    "STANDARD_MONITORING",
    "PROACTIVE_ETA_NOTIFICATION",
    "DYNAMIC_CORRIDOR_REROUTE",
    "EXPEDITED_BACKUP_CARRIER",
    "EMERGENCY_SPLIT_AIR_FREIGHT",
]
DecisionType = Literal["APPROVE", "EDIT", "ESCALATE"]


class MitigationOption(BaseModel):
    """Evaluated Supply Chain mitigation scenario with explicit cost-benefit economics."""

    action_code: ActionCode
    action_label: str
    estimated_hours_saved: float = Field(ge=0.0)
    residual_delay_hours: float = Field(ge=0.0)
    action_cost_eur: float = Field(ge=0.0)
    residual_sla_penalty_eur: float = Field(ge=0.0)
    total_expected_cost_eur: float = Field(ge=0.0)
    net_expected_saving_eur: float
    feasibility_score: float = Field(ge=0.0, le=1.0)
    operational_notes: str


class LLMReasoningOutput(BaseModel):
    """Structured recommendation produced by Gemini API or the local deterministic engine."""

    recommended_action: ActionCode
    confidence_score: float = Field(
        ge=0.0,
        le=1.0,
        description="Calibrated agent confidence between 0.0 and 1.0.",
    )
    executive_rationale: str = Field(
        description="Concise quantitative & operational justification for Control Tower operators."
    )
    risk_factors_highlighted: list[str] = Field(
        default_factory=list,
        description="Key operational risk drivers identified from telemetry and SLA terms.",
    )
    drafted_stakeholder_message: str = Field(
        description="Ready-to-send operational notification for customer/carrier stakeholders."
    )


class HITLSubmission(BaseModel):
    """Human-in-the-Loop operator decision payload."""

    run_id: str
    shipment_id: str
    reviewer_name: str = Field(min_length=2)
    decision_type: DecisionType
    final_action: ActionCode
    final_action_cost_eur: float = Field(ge=0.0)
    override_reason: str = ""
    escalation_target: str = ""
    edited_message: str = ""
    review_latency_seconds: int = Field(default=45, ge=1)
    comments: str = ""
