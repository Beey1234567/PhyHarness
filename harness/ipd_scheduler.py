"""2D IPD Asynchronous Gate Scheduler (G0 -> TR0 -> TR1 -> TR2 -> TR3 -> TR4/DCP).

Implements:
- Hard G0 Fact & Fab Gate admission control
- Dynamic plugin-based lane registration (`register_lane`) so any domain
  (thermal, acoustics, optics_photonics, mechanical, custom third-party) is automatically
  dispatched without modifying the core scheduler
- Speculative execution at TR2 (fast lanes launch alongside heavy physics lanes)
- Selective dirty-lane wake-up when a slow lane expands a B-surface boundary
- Band- and geometry-aware L1-L3 fidelity funnel routing (skipping L1 for antennas/3D)
- Strict rollback evidence invalidation (prevents stale downstream sign-offs after rollback)
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from harness.blackboard import TypedPhysicalBlackboard
from schemas.hardware_ir import EMRFPort, FidelityLevel
from schemas.state_manifest import GateTrafficLight
from schemas.verification import VerificationStatus


class IPDGate(str, Enum):
    G0_FACT_AND_FAB = "G0"
    TR0_STUB_RELEASE = "TR0"
    TR1_ARCH_LOCK = "TR1"
    TR2_SPECULATIVE_OPT = "TR2"
    TR3_COEXISTENCE_GATE = "TR3"
    TR4_YIELD_AND_DCP = "TR4_DCP"


GATE_ORDER = [
    IPDGate.G0_FACT_AND_FAB,
    IPDGate.TR0_STUB_RELEASE,
    IPDGate.TR1_ARCH_LOCK,
    IPDGate.TR2_SPECULATIVE_OPT,
    IPDGate.TR3_COEXISTENCE_GATE,
    IPDGate.TR4_YIELD_AND_DCP,
]

# Check name -> report class that must back it. Matched by class name so the harness
# does not have to import hooks/ or nodes/ (they depend on harness/, not vice versa).
GATE_REPORT_TYPES: dict[str, str] = {
    "datasheet_forensic_lock": "ForensicAuditReport",
    "fab_capability_lock": "FabCapabilityReport",
    "semantic_erc_passed": "SemanticERCReport",
}


class GateAttestation(BaseModel):
    """Named human sign-off for gate items that no hook can compute (stub release, coexistence)."""

    attested_by: str
    evidence_ref: str = Field(description="Where the evidence lives: report path, ticket, review minutes.")
    passed: bool = True
    status: VerificationStatus = VerificationStatus.PASS

    @field_validator("attested_by", "evidence_ref")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("attestation needs a named approver and an evidence reference")
        return v


FAST_SPECULATIVE_LANES = {"erc_semantic", "wired_sipi", "dfm_bom"}
HEAVY_EM_LANES = {"rf_matching", "antenna_enclosure"}


class LaneRegistration(BaseModel):
    """Declarative metadata for any built-in or third-party engineering swimlane plugin."""

    lane_id: str
    domain: str
    execution_class: Literal["fast", "heavy"] = "heavy"
    requires: list[str] = Field(default_factory=list)
    produces: list[str] = Field(default_factory=list)
    supported_fidelities: list[str] = Field(default_factory=lambda: ["L2", "L3"])


DEFAULT_LANE_REGISTRY: dict[str, LaneRegistration] = {
    "erc_semantic": LaneRegistration(lane_id="erc_semantic", domain="electrical", execution_class="fast", supported_fidelities=["L1"]),
    "wired_sipi": LaneRegistration(lane_id="wired_sipi", domain="sipi", execution_class="fast", supported_fidelities=["L1", "L2", "L3"]),
    "dfm_bom": LaneRegistration(lane_id="dfm_bom", domain="dfm_bom", execution_class="fast", supported_fidelities=["L1"]),
    "rf_matching": LaneRegistration(lane_id="rf_matching", domain="rf", execution_class="heavy", supported_fidelities=["L1", "L2", "L3"]),
    "antenna_enclosure": LaneRegistration(lane_id="antenna_enclosure", domain="antenna", execution_class="heavy", supported_fidelities=["L2", "L3"]),
    "magnetics_3d": LaneRegistration(lane_id="magnetics_3d", domain="magnetics", execution_class="heavy", supported_fidelities=["L1", "L2", "L3"]),
    "power_electronics": LaneRegistration(lane_id="power_electronics", domain="power_electronics", execution_class="heavy", supported_fidelities=["L1", "L2", "L3"]),
    "thermal": LaneRegistration(lane_id="thermal", domain="thermal", execution_class="heavy", supported_fidelities=["L2", "L3"]),
    "acoustics": LaneRegistration(lane_id="acoustics", domain="acoustics", execution_class="heavy", supported_fidelities=["L2", "L3"]),
    "optics_photonics": LaneRegistration(lane_id="optics_photonics", domain="optics", execution_class="heavy", supported_fidelities=["L2", "L3"]),
}


class IPDScheduler:
    """Controls 2D IPD milestone gating, dynamic plugin lane dispatch, and fidelity routing."""

    def __init__(
        self,
        blackboard: TypedPhysicalBlackboard,
        enabled_lanes: list[str] | None = None,
        lane_registry: dict[str, LaneRegistration] | None = None,
    ) -> None:
        self.bb = blackboard
        self.lane_registry: dict[str, LaneRegistration] = {
            **DEFAULT_LANE_REGISTRY,
            **(lane_registry or {}),
        }
        self.enabled_lanes = list(
            enabled_lanes
            or [
                "erc_semantic",
                "wired_sipi",
                "rf_matching",
                "antenna_enclosure",
                "dfm_bom",
            ]
        )
        # Auto-register any custom enabled lane as a heavy plugin lane so nothing silently stalls
        for lid in self.enabled_lanes:
            if lid not in self.lane_registry:
                self.lane_registry[lid] = LaneRegistration(lane_id=lid, domain=lid, execution_class="heavy")

        self.current_gate: IPDGate = IPDGate.G0_FACT_AND_FAB
        self.gate_evidence: dict[IPDGate, dict[str, bool]] = {g: {} for g in GATE_ORDER}

    def register_lane(
        self,
        lane_id: str,
        *,
        domain: str | None = None,
        execution_class: Literal["fast", "heavy"] = "heavy",
        requires: list[str] | None = None,
        produces: list[str] | None = None,
        supported_fidelities: list[str] | None = None,
        enable: bool = True,
    ) -> LaneRegistration:
        """Register a custom multi-physics swimlane plugin dynamically without editing core."""
        reg = LaneRegistration(
            lane_id=lane_id,
            domain=domain or lane_id,
            execution_class=execution_class,
            requires=list(requires or []),
            produces=list(produces or []),
            supported_fidelities=list(supported_fidelities or ["L2", "L3"]),
        )
        self.lane_registry[lane_id] = reg
        if enable and lane_id not in self.enabled_lanes:
            self.enabled_lanes.append(lane_id)
        return reg

    @staticmethod
    def select_starting_fidelity(port: EMRFPort) -> FidelityLevel:
        """Band- and structure-aware L1-L3 funnel entry router.

        Iron law: Custom radiators, planar antenna arrays, and 3D coupled structures
        MUST skip L1 equivalent-circuit approximations and start directly at L2 MoM/coarse EM.
        """
        if port.structure_kind in ("planar_antenna_array", "custom_3d_radiator"):
            return FidelityLevel.L2_MOM_COARSE_EM
        if port.structure_kind == "pdn_power_rail" and port.freq_max_ghz >= 0.1:
            return FidelityLevel.L2_MOM_COARSE_EM
        if port.structure_kind in ("sub6_lumped_matching", "mmwave_distributed_feed", "highspeed_diff_pair"):
            return FidelityLevel.L1_CALIBRATED_SCHEMATIC
        return FidelityLevel.L2_MOM_COARSE_EM

    def record_gate_check(self, gate: IPDGate, check_name: str, evidence: BaseModel) -> bool:
        """Record a gate check from the report that proves it. A bare True/False is rejected."""
        expected = GATE_REPORT_TYPES.get(check_name, "GateAttestation")
        actual = type(evidence).__name__
        if actual != expected:
            raise TypeError(f"Gate check '{check_name}' needs a {expected} as evidence, got {actual}.")
        passed = evidence.passed is True and evidence.status == VerificationStatus.PASS
        self.gate_evidence[gate][check_name] = passed
        self.bb._record(
            "IPDScheduler",
            "GATE_CHECK",
            f"{gate.value}/{check_name}: {evidence.status.value}",
            {"evidence_type": actual, "evidence": evidence.model_dump(mode="json")},
        )
        return passed

    def can_advance(self, target_gate: IPDGate) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        cur_idx = GATE_ORDER.index(self.current_gate)
        tgt_idx = GATE_ORDER.index(target_gate)
        if tgt_idx != cur_idx + 1:
            reasons.append(f"Cannot jump directly from {self.current_gate.value} to {target_gate.value}.")
            return False, reasons

        checks = self.gate_evidence[self.current_gate]
        if self.current_gate == IPDGate.G0_FACT_AND_FAB:
            for req in ("datasheet_forensic_lock", "fab_capability_lock"):
                if not checks.get(req, False):
                    reasons.append(f"G0 prerequisite '{req}' has not passed.")
        elif self.current_gate == IPDGate.TR0_STUB_RELEASE:
            if not checks.get("stubs_released", False):
                reasons.append("TR0 stubs (enclosure/stackup/budget) have not been released.")
        elif self.current_gate == IPDGate.TR1_ARCH_LOCK:
            if not checks.get("semantic_erc_passed", False):
                reasons.append("TR1 semantic ERC has not passed.")
        elif self.current_gate == IPDGate.TR2_SPECULATIVE_OPT:
            if self.bb.dirty_boxes:
                reasons.append(f"TR2 still has unresolved DIRTY boxes: {sorted(self.bb.dirty_boxes.keys())}")
            for lane in self.enabled_lanes:
                lm = self.bb.lane_manifests.get(lane)
                if lm is None or lm.status != GateTrafficLight.GREEN:
                    reasons.append(f"Lane '{lane}' is not GREEN at TR2.")
        elif self.current_gate == IPDGate.TR3_COEXISTENCE_GATE:
            if not checks.get("coexistence_passed", False):
                reasons.append("TR3 cross-domain coexistence audit has not passed.")
            diffs = self.bb.audit_frozen_zones(raise_on_violation=False)
            if diffs:
                reasons.append(f"Frozen golden-zone diff detected: {diffs}")

        return (len(reasons) == 0), reasons

    def advance_gate(self, target_gate: IPDGate) -> IPDGate:
        ok, reasons = self.can_advance(target_gate)
        if not ok:
            raise RuntimeError(f"Gate transition {self.current_gate.value} -> {target_gate.value} blocked: {reasons}")
        self.current_gate = target_gate
        return self.current_gate

    def next_runnable_lanes(self) -> list[str]:
        """Compute which lanes should execute next under TR2 speculative concurrency."""
        if self.current_gate == IPDGate.TR2_SPECULATIVE_OPT:
            dirty_enabled = sorted(self.bb.dirty_lanes & set(self.enabled_lanes))
            if dirty_enabled:
                return dirty_enabled

            pending_fast: list[str] = []
            pending_heavy: list[str] = []
            for lid in self.enabled_lanes:
                reg = self.lane_registry.get(lid)
                exec_cls = reg.execution_class if reg is not None else "heavy"
                lm = self.bb.lane_manifests.get(lid)
                if exec_cls == "fast":
                    if lm is None or lm.status != GateTrafficLight.GREEN:
                        pending_fast.append(lid)
                else:
                    if lm is None or lm.status != GateTrafficLight.GREEN:
                        pending_heavy.append(lid)
            # Fast speculative lanes launch immediately alongside heavy multi-physics lanes!
            return pending_fast + pending_heavy
        if self.current_gate in (IPDGate.TR3_COEXISTENCE_GATE, IPDGate.TR4_YIELD_AND_DCP):
            return list(self.enabled_lanes)
        return []

    def rollback_to(self, gate: IPDGate, reason: str) -> IPDGate:
        """Level-2 cross-lane backtracking rollback with strict downstream evidence invalidation."""
        target_idx = GATE_ORDER.index(gate)
        if target_idx > GATE_ORDER.index(self.current_gate):
            raise ValueError(f"Cannot roll back forward from {self.current_gate.value} to {gate.value}.")
        self.current_gate = gate
        self.bb.signoff_ledger = None
        # Invalidate gate evidence at and downstream of the rollback target
        for g in GATE_ORDER[target_idx:]:
            self.gate_evidence[g].clear()
        # If rolling back to or before TR2, reset lane GREEN states so stale TR2 runs cannot bypass TR3
        if target_idx <= GATE_ORDER.index(IPDGate.TR2_SPECULATIVE_OPT):
            for lid, lm in self.bb.lane_manifests.items():
                lm.status = GateTrafficLight.PENDING
                lm.blocking_reason = f"Invalidated by rollback to {gate.value}: {reason}"
        self.bb._record(
            "IPDScheduler",
            "GATE_ROLLBACK",
            f"Rolled back to {gate.value} (invalidated downstream evidence): {reason}",
        )
        return self.current_gate
