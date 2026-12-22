"""Constitutional Priority & Deterministic Conflict Arbitration Schemas.

Generalizes battle-tested hardware design constitutions where regulatory safety,
PI/SI/thermal integrity, RF/antenna physics, UX, industrial design, and BOM cost
carry explicit priority weights and veto power so cross-lane conflicts resolve
deterministically rather than via LLM group chat.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HardRule(BaseModel):
    """Quantitative physical or regulatory red-line rule."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    metric: str
    operator: Literal["<=", ">=", "==", "within"]
    limit: float | str | list[float]
    unit: str = ""
    rationale: str = ""


class ConstitutionArticle(BaseModel):
    """Prioritized engineering domain article."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    title: str
    priority: int = Field(ge=0, le=100)
    veto_power: bool = False
    owner_lanes: list[str] = Field(default_factory=list)
    hard_rules: list[HardRule] = Field(default_factory=list)


class ArbitrationPolicy(BaseModel):
    """Pre-registered conflict resolution playbook between two hardware lanes."""

    model_config = ConfigDict(extra="forbid")

    conflict_type: str
    parties: list[str]
    winning_article: str
    resolution_strategy: Literal["DENY", "APPROVE", "CONDITIONAL_COMPENSATION", "KEEP_OUT_PARTITION", "HYBRID_STACKUP"]
    description: str
    mandated_actions: list[str] = Field(default_factory=list)


class ConstitutionPolicy(BaseModel):
    """Complete hardware design constitution loaded onto the Blackboard."""

    model_config = ConfigDict(extra="forbid")

    constitution_version: str = "1.0.0"
    product_class: str = "Generic_Wireless_Hardware"
    articles: list[ConstitutionArticle] = Field(default_factory=list)
    arbitration_policies: list[ArbitrationPolicy] = Field(default_factory=list)

    @model_validator(mode="after")
    def _winning_articles_exist(self) -> "ConstitutionPolicy":
        ids = {a.id for a in self.articles}
        unknown = sorted({p.winning_article for p in self.arbitration_policies} - ids)
        if unknown:
            raise ValueError(f"arbitration_policies reference unknown articles: {unknown}")
        return self


class ConflictProposal(BaseModel):
    """Structured cross-lane change request that violates another lane's boundary."""

    conflict_id: str
    conflict_type: str
    proposing_lane: str
    opposing_lane: str
    proposed_parameter: str
    proposed_value: Any
    baseline_value: Any
    impact_summary: str


class ArbitrationDecision(BaseModel):
    """Deterministic constitutional ruling recorded in the Blackboard audit log."""

    conflict_id: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    winning_article_id: str
    winning_article_title: str
    winning_priority: int
    losing_priority: int
    veto_triggered: bool = False
    ruling: Literal["DENY", "APPROVE", "CONDITIONAL_COMPENSATION"]
    locked_constraints: dict[str, Any] = Field(default_factory=dict)
    mandated_actions: list[str] = Field(default_factory=list)
    operating_conditions_added: list[str] = Field(default_factory=list)
    rationale: str
