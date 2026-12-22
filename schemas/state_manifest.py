"""Minimal Traffic-Light State Manifest for Remote Control Planes (e.g. Grok Bot / Mobile DCP).

Intentionally contains ZERO proprietary CAD geometry, netlists, or raw solver files so the
cloud/mobile control plane can monitor progress and approve DCP Pareto trade-offs safely.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class GateTrafficLight(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"
    PENDING = "PENDING"


class LaneManifest(BaseModel):
    """Compact status summary for one IPD engineering swimlane."""

    lane_id: str
    status: GateTrafficLight = GateTrafficLight.PENDING
    active_fidelity: Literal["L1", "L2", "L3", "NONE"] = "NONE"
    iteration: int = 0
    headline_metric: str = ""
    dirty_boxes: list[str] = Field(default_factory=list)
    blocking_reason: str | None = None


class DCPDecisionOption(BaseModel):
    """Quantified Pareto trade-off option pushed to a human architect at Level-3 escalation."""

    option_id: Literal["A", "B", "C"]
    title: str
    summary: str
    bom_delta_usd: float | None = None
    schedule_delta_days: int | None = None
    enclosure_delta_mm: float | None = None
    performance_impact: str = "UNKNOWN (awaiting physics solver evaluation)"
    recommended: bool = False


class StateManifest(BaseModel):
    """Ultra-compact status manifest exported by local PhyHarness to remote approvers."""

    project_id: str
    revision: str
    current_gate: Literal["G0", "TR0", "TR1", "TR2", "TR3", "TR4_DCP"] = "G0"
    overall_light: GateTrafficLight = GateTrafficLight.PENDING
    blackboard_version: int = 0
    frozen_zones_count: int = 0
    active_dirty_boxes: list[str] = Field(default_factory=list)
    lanes: list[LaneManifest] = Field(default_factory=list)
    pending_dcp_prompt: str | None = None
    dcp_options: list[DCPDecisionOption] = Field(default_factory=list)
    signoff_status: str = "IN_PROGRESS"
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
