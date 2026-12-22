"""G0 Read-Only Fab Capability Tier Lock.

Revokes any agent's ability to silently loosen DRC rules or smuggle ultra-fine-pitch /
hybrid-substrate / blind-via designs past a standard quick-turn fab tier without
explicit human cost & lead-time approval.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from schemas.hardware_ir import HardwareIR
from schemas.verification import VerificationStatus


class FabTierSpec(BaseModel):
    tier_id: Literal["standard_quickturn", "precision_rf_hybrid"]
    display_name: str
    min_trace_width_mm: float
    min_clearance_mm: float
    min_drill_mm: float
    allow_blind_buried_vias: bool
    allow_hybrid_rf_stackup: bool
    allowed_finishes: list[str]
    qualified_fabs: list[str]
    typical_lead_time_days: str
    cost_multiplier: float


FAB_TIERS: dict[str, FabTierSpec] = {
    "standard_quickturn": FabTierSpec(
        tier_id="standard_quickturn",
        display_name="Standard Quick-Turn Multi-Layer (e.g. JLCPCB/Huaqiu 4-6L FR4)",
        min_trace_width_mm=0.089,  # 3.5 mil
        min_clearance_mm=0.089,    # 3.5 mil
        min_drill_mm=0.20,
        allow_blind_buried_vias=False,
        allow_hybrid_rf_stackup=False,
        allowed_finishes=["HASL", "ENIG", "OSP"],
        qualified_fabs=["JLCPCB Standard 4-6L", "Huaqiu QuickTurn", "PCBWay Standard"],
        typical_lead_time_days="2-4 days",
        cost_multiplier=1.0,
    ),
    "precision_rf_hybrid": FabTierSpec(
        tier_id="precision_rf_hybrid",
        display_name="Precision High-Frequency Hybrid Stackup (Rogers/RO4835LoPro + FR4, ImAg/ENIG)",
        min_trace_width_mm=0.075,  # ~3.0 mil
        min_clearance_mm=0.075,
        min_drill_mm=0.15,
        allow_blind_buried_vias=True,
        allow_hybrid_rf_stackup=True,
        allowed_finishes=["ImAg", "ENIG", "OSP"],
        qualified_fabs=[
            "JLCPCB Advanced RF/Hybrid",
            "Fastprint (兴森快捷) mmWave Line",
            "SCC (深南电路) High-Freq Proto",
            "Victory Giant / AT&S Precision",
        ],
        typical_lead_time_days="7-14 days",
        cost_multiplier=4.5,
    ),
}


class FabCapabilityReport(BaseModel):
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    locked_tier: str
    escalation_required: bool = False
    recommended_tier: str | None = None
    qualified_fabs: list[str] = Field(default_factory=list)
    estimated_cost_multiplier: float = 1.0
    estimated_lead_time_days: str = ""
    violations: list[str] = Field(default_factory=list)


def run_g0_fab_capability_lock(
    ir: HardwareIR,
    locked_tier: Literal["standard_quickturn", "precision_rf_hybrid"] = "standard_quickturn",
) -> FabCapabilityReport:
    """Audit all boards in HardwareIR against a read-only fab capability contract (board-scoped)."""
    spec = FAB_TIERS[locked_tier]
    if not ir.boards:
        return FabCapabilityReport(
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            locked_tier=locked_tier,
            violations=["HardwareIR contains 0 PCBGeometry boards; G0 fab capability lock cannot vacuously PASS."],
        )

    violations: list[str] = []

    for board_id, board in ir.boards.items():
        # Board-scoped max RF frequency: Board A's 60 GHz ports must NOT pollute Board B's ENIG check!
        board_rf_ports = [p for p in ir.em_rf_ports if p.board_id == board_id]
        max_rf_freq_ghz = max((p.freq_max_ghz for p in board_rf_ports), default=0.0)
        if board.min_trace_width_mm < spec.min_trace_width_mm:
            violations.append(
                f"[{board_id}] min_trace_width={board.min_trace_width_mm:.3f} mm < {spec.tier_id} limit {spec.min_trace_width_mm:.3f} mm."
            )
        if board.min_clearance_mm < spec.min_clearance_mm:
            violations.append(
                f"[{board_id}] min_clearance={board.min_clearance_mm:.3f} mm < {spec.tier_id} limit {spec.min_clearance_mm:.3f} mm."
            )
        if board.min_drill_mm < spec.min_drill_mm:
            violations.append(
                f"[{board_id}] min_drill={board.min_drill_mm:.3f} mm < {spec.tier_id} limit {spec.min_drill_mm:.3f} mm."
            )
        if board.surface_finish not in spec.allowed_finishes:
            violations.append(
                f"[{board_id}] surface_finish='{board.surface_finish}' not supported in {spec.tier_id} ({spec.allowed_finishes})."
            )
        if max_rf_freq_ghz >= 24.0 and board.surface_finish == "ENIG":
            violations.append(
                f"[{board_id}] mmWave ({max_rf_freq_ghz:.1f} GHz) forbids nickel-bearing ENIG due to ferromagnetic skin loss; mandate ImAg."
            )

        has_blind = any(v.is_blind_or_buried for v in board.vias)
        if has_blind and not spec.allow_blind_buried_vias:
            violations.append(
                f"[{board_id}] Blind/buried microvias detected — forbidden in '{spec.tier_id}'."
            )

        dielectric_materials = {
            ly.material.upper() for ly in board.stackup if ly.kind == "dielectric"
        }
        has_rf_laminate = any(
            any(tok in mat for tok in ("ROGERS", "RO4", "MEGTRON", "TACONIC", "ISOLA", "PTFE"))
            for mat in dielectric_materials
        )
        if has_rf_laminate and not spec.allow_hybrid_rf_stackup:
            violations.append(
                f"[{board_id}] High-frequency laminate ({sorted(dielectric_materials)}) requires precision_rf_hybrid tier."
            )

        for seg in board.traces:
            if seg.width_mm < spec.min_trace_width_mm:
                violations.append(
                    f"[{board_id}] Trace on net '{seg.net_name}' width={seg.width_mm:.3f} mm < limit {spec.min_trace_width_mm:.3f} mm."
                )

    if violations and locked_tier == "standard_quickturn":
        rec = FAB_TIERS["precision_rf_hybrid"]
        return FabCapabilityReport(
            passed=False,
            status=VerificationStatus.FAIL,
            locked_tier=locked_tier,
            escalation_required=True,
            recommended_tier=rec.tier_id,
            qualified_fabs=rec.qualified_fabs,
            estimated_cost_multiplier=rec.cost_multiplier,
            estimated_lead_time_days=rec.typical_lead_time_days,
            violations=violations,
        )

    ok = len(violations) == 0
    return FabCapabilityReport(
        passed=ok,
        status=VerificationStatus.PASS if ok else VerificationStatus.FAIL,
        locked_tier=locked_tier,
        escalation_required=False,
        qualified_fabs=spec.qualified_fabs,
        estimated_cost_multiplier=spec.cost_multiplier,
        estimated_lead_time_days=spec.typical_lead_time_days,
        violations=violations,
    )
