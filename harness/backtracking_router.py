"""4-Tier Circuit-Breaker Backtracking Router (Level-0 -> Level-1 -> Level-2 -> Level-3).

Prevents runaway LLM retry loops by enforcing escalating cost tiers:
  L0: In-node deterministic numerical optimizer (0 LLM tokens)
  L1: Expert LLM topology upgrade (domain-specific structural change)
  L2: Constitutional arbitration + cross-lane budget/B-surface renegotiation
  L3: Physical limit circuit-breaker -> domain-specific Pareto options for human DCP
      (zero RF-domain bias on thermal, acoustic, optical, or power failures; unsimulated
      cost/schedule deltas remain None/UNKNOWN until quantified by domain solvers).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable

from pydantic import BaseModel, Field

from schemas.state_manifest import DCPDecisionOption


class BacktrackLevel(str, Enum):
    LEVEL_0_PARAM_OPT = "L0_PARAM_OPT"
    LEVEL_1_TOPOLOGY_UPGRADE = "L1_TOPOLOGY_UPGRADE"
    LEVEL_2_CROSS_LANE_RENEGOTIATE = "L2_CROSS_LANE_RENEGOTIATE"
    LEVEL_3_HUMAN_DCP_PARETO = "L3_HUMAN_DCP_PARETO"


class FailureContext(BaseModel):
    lane_id: str
    metric_name: str
    measured_value: float
    target_value: float
    l0_evals_used: int = 0
    l1_topologies_tried: int = 0
    l2_renegotiations_tried: int = 0
    physical_limit_hit: bool = False
    distilled_gradient_hint: str = ""
    candidate_options: list[DCPDecisionOption] = Field(
        default_factory=list,
        description="Optional solver-quantified Pareto candidates supplied by the failing domain node.",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class BacktrackAction(BaseModel):
    level: BacktrackLevel
    lane_id: str
    instruction: str
    rollback_gate: str | None = None
    dcp_options: list[DCPDecisionOption] = Field(default_factory=list)


DomainStrategyFn = Callable[[FailureContext], list[DCPDecisionOption]]


def _rf_antenna_options(ctx: FailureContext) -> list[DCPDecisionOption]:
    return [
        DCPDecisionOption(
            option_id="A",
            title="Expand B-Surface RF/Antenna Mechanical Keepout",
            summary="Grant RF/antenna lane additional interior B-surface clearance; re-verify via EM solver.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=None,
            performance_impact="Pending EM verification; expected to improve impedance/radiation margin.",
            recommended=True,
        ),
        DCPDecisionOption(
            option_id="B",
            title="Upgrade Matching Topology / Active Aperture Tuning / Substrate",
            summary="Preserve mechanical envelope by upgrading RF laminate or inserting a tunable matching network.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact="Pending circuit/EM verification within original outline.",
        ),
        DCPDecisionOption(
            option_id="C",
            title="Accept Controlled RF Spec Relaxation + Factory Calibration",
            summary="Freeze current layout and relax secondary range/bandwidth spec with factory calibration.",
            bom_delta_usd=0.0,
            schedule_delta_days=0,
            enclosure_delta_mm=0.0,
            performance_impact=f"Metric {ctx.metric_name} held at {ctx.measured_value:.2f} (vs {ctx.target_value:.2f}).",
        ),
    ]


def _thermal_options(ctx: FailureContext) -> list[DCPDecisionOption]:
    return [
        DCPDecisionOption(
            option_id="A",
            title="Increase Thermal Dissipation Path (TIM / Copper Spreader / Heatsink)",
            summary="Lower junction-to-ambient thermal resistance via higher-k TIM pad, thermal via array, or spreader.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=None,
            performance_impact=f"Pending thermal solver re-run to reduce {ctx.metric_name} from {ctx.measured_value:.2f} toward {ctx.target_value:.2f}.",
            recommended=True,
        ),
        DCPDecisionOption(
            option_id="B",
            title="Apply Firmware Duty-Cycle / Power-Cap Throttling",
            summary="Cap sustained active power draw or concurrent burst duty cycle to hold thermal envelope.",
            bom_delta_usd=0.0,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact="Pending coupled electro-thermal verification; zero mechanical change.",
        ),
        DCPDecisionOption(
            option_id="C",
            title="Improve Enclosure Ventilation or Revise Ambient Derating Spec",
            summary="Add convection vents/airflow clearance or formalize operating ambient temperature derating.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=None,
            performance_impact=f"Current {ctx.metric_name}={ctx.measured_value:.2f} vs target {ctx.target_value:.2f}.",
        ),
    ]


def _power_sipi_options(ctx: FailureContext) -> list[DCPDecisionOption]:
    return [
        DCPDecisionOption(
            option_id="A",
            title="Widen Power Pour / Add Parallel Decoupling & Stitching Vias",
            summary="Reduce PDN/IR-drop loop impedance via wider polygon pours and lower-ESR/ESL capacitor array.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact=f"Pending PI/SI solver re-run for {ctx.metric_name} ({ctx.measured_value:.3f} vs {ctx.target_value:.3f}).",
            recommended=True,
        ),
        DCPDecisionOption(
            option_id="B",
            title="Adjust PMIC Voltage Setpoint / Slew-Rate / Series Damping",
            summary="Tune regulator headroom within IC abs-max ratings or add series termination resistors.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact="Pending full PVT corner & transient verification.",
        ),
        DCPDecisionOption(
            option_id="C",
            title="Upgrade Stackup Copper Weight or Shielded Interconnect",
            summary="Increase copper thickness (e.g. 2 oz) or switch to ground-backed shielded interconnect.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact="Requires fab tier & BOM cost review.",
        ),
    ]


def _generic_domain_options(ctx: FailureContext) -> list[DCPDecisionOption]:
    return [
        DCPDecisionOption(
            option_id="A",
            title=f"Relax Internal '{ctx.lane_id}' Physical Geometry / Boundary Margin",
            summary=f"Request additional internal volume or boundary allowance for '{ctx.lane_id}' domain.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=None,
            performance_impact=f"Pending '{ctx.lane_id}' solver evaluation (current {ctx.metric_name}={ctx.measured_value:.2f} vs target {ctx.target_value:.2f}).",
            recommended=True,
        ),
        DCPDecisionOption(
            option_id="B",
            title=f"Upgrade '{ctx.lane_id}' Component / Material Grade",
            summary=f"Keep mechanical envelope fixed by selecting higher-performance components/materials for '{ctx.lane_id}'.",
            bom_delta_usd=None,
            schedule_delta_days=None,
            enclosure_delta_mm=0.0,
            performance_impact="Pending domain solver & BOM cost quantification.",
        ),
        DCPDecisionOption(
            option_id="C",
            title=f"Accept Controlled '{ctx.lane_id}' Spec Relaxation / Waiver",
            summary=f"Record formal product-manager compromise on '{ctx.metric_name}' with operating conditions.",
            bom_delta_usd=0.0,
            schedule_delta_days=0,
            enclosure_delta_mm=0.0,
            performance_impact=f"Metric {ctx.metric_name} held at {ctx.measured_value:.2f} (vs target {ctx.target_value:.2f}).",
        ),
    ]


class BacktrackingRouter:
    """Deterministic escalation engine with pluggable domain-aware DCP strategies."""

    def __init__(
        self,
        max_l0_evals: int = 40,
        max_l1_topologies: int = 2,
        max_l2_renegotiations: int = 2,
        domain_strategies: dict[str, DomainStrategyFn] | None = None,
    ) -> None:
        self.max_l0_evals = max_l0_evals
        self.max_l1_topologies = max_l1_topologies
        self.max_l2_renegotiations = max_l2_renegotiations
        self._strategies: dict[str, DomainStrategyFn] = {
            "rf_matching": _rf_antenna_options,
            "antenna_enclosure": _rf_antenna_options,
            "thermal": _thermal_options,
            "wired_sipi": _power_sipi_options,
            **(domain_strategies or {}),
        }

    def register_domain_strategy(self, lane_id: str, strategy: DomainStrategyFn) -> None:
        """Register a custom Pareto option generator for any physics domain."""
        self._strategies[lane_id] = strategy

    def decide(self, ctx: FailureContext) -> BacktrackAction:
        if ctx.physical_limit_hit:
            return self._escalate_to_human_dcp(ctx, reason="Fundamental physical limit reached.")

        if ctx.l0_evals_used < self.max_l0_evals:
            return BacktrackAction(
                level=BacktrackLevel.LEVEL_0_PARAM_OPT,
                lane_id=ctx.lane_id,
                instruction=(
                    f"Run zero-token numerical optimizer on {ctx.lane_id} "
                    f"({ctx.metric_name}={ctx.measured_value:.3f} vs target {ctx.target_value:.3f}; "
                    f"budget {ctx.l0_evals_used}/{self.max_l0_evals})."
                ),
            )

        if ctx.l1_topologies_tried < self.max_l1_topologies:
            hint = f" Gradient hint: {ctx.distilled_gradient_hint}" if ctx.distilled_gradient_hint else ""
            return BacktrackAction(
                level=BacktrackLevel.LEVEL_1_TOPOLOGY_UPGRADE,
                lane_id=ctx.lane_id,
                instruction=(
                    f"L0 budget exhausted ({ctx.l0_evals_used}). Invoke expert LLM to upgrade topology "
                    f"({ctx.l1_topologies_tried + 1}/{self.max_l1_topologies}).{hint}"
                ),
            )

        if ctx.l2_renegotiations_tried < self.max_l2_renegotiations:
            return BacktrackAction(
                level=BacktrackLevel.LEVEL_2_CROSS_LANE_RENEGOTIATE,
                lane_id=ctx.lane_id,
                rollback_gate="TR1",
                instruction=(
                    f"Topology escalation exhausted ({ctx.l1_topologies_tried}). Trigger ConstitutionalArbiter "
                    f"to renegotiate B-surface keepout, stackup, or cross-domain budgets across swimlanes."
                ),
            )

        return self._escalate_to_human_dcp(
            ctx,
            reason=f"L0/L1/L2 budgets exhausted for {ctx.lane_id} ({ctx.metric_name}={ctx.measured_value:.3f}).",
        )

    def _escalate_to_human_dcp(self, ctx: FailureContext, reason: str) -> BacktrackAction:
        if ctx.candidate_options:
            options = list(ctx.candidate_options)
        else:
            strategy = self._strategies.get(ctx.lane_id, _generic_domain_options)
            options = strategy(ctx)
        return BacktrackAction(
            level=BacktrackLevel.LEVEL_3_HUMAN_DCP_PARETO,
            lane_id=ctx.lane_id,
            instruction=f"CIRCUIT BREAKER TRIPPED: {reason} Presenting domain-scoped Pareto options for human DCP sign-off.",
            dcp_options=options,
        )
