"""T-O-V Neuro-Symbolic Node Base Class.

Enforces clean separation inside every hardware engineering swimlane:
  T (Topology)  : Discrete architecture & parameter bounds (LLM / expert rule)
  O (Optimize)  : Continuous/discrete mathematical optimization (ZERO LLM tokens)
  V (Verify)    : Ground-truth physical solver verdict + post-solver sanity checks
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field, model_validator

from schemas.hardware_ir import FidelityLevel, HardwareIR


class TopologyProposal(BaseModel):
    topology_id: str
    description: str
    parameter_bounds: dict[str, tuple[float, float]]
    initial_guess: dict[str, float]
    discrete_series: str | None = None
    fidelity: FidelityLevel = FidelityLevel.L1_CALIBRATED_SCHEMATIC


class OptimizationResult(BaseModel):
    topology_id: str
    best_params: dict[str, float]
    objective_value: float
    evaluations_used: int
    converged: bool
    snapped_components: dict[str, str] = Field(default_factory=dict)


class VerificationVerdict(BaseModel):
    node_id: str
    fidelity: FidelityLevel
    passed: bool
    metrics: dict[str, float] = Field(default_factory=dict)
    violations: list[str] = Field(default_factory=list)
    artifact_paths: list[str] = Field(default_factory=list)
    distilled_hint: str = ""
    raw_summary: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _solver_fidelity_needs_artifacts(self) -> "VerificationVerdict":
        if self.passed and self.fidelity != FidelityLevel.L1_CALIBRATED_SCHEMATIC and not self.artifact_paths:
            raise ValueError(
                f"{self.node_id}: a passing {self.fidelity.value} verdict needs solver artifact_paths; "
                "closed-form estimates must be reported as L1."
            )
        return self


class TOVNodeBase(ABC):
    """Abstract micro-architecture for every domain node in PhyHarness."""

    node_id: str = "unnamed_node"
    domain: str = "generic"

    @abstractmethod
    def propose_topology(
        self,
        ir: HardwareIR,
        feedback: VerificationVerdict | None = None,
        topology_step: int = 0,
    ) -> TopologyProposal:
        """T-stage: Decide discrete circuit/layout topology & parameter bounds."""

    @abstractmethod
    def optimize_parameters(
        self,
        proposal: TopologyProposal,
        ir: HardwareIR,
    ) -> OptimizationResult:
        """O-stage: Deterministic numerical search (strictly 0 LLM tokens)."""

    @abstractmethod
    def verify_physics(
        self,
        candidate: OptimizationResult,
        ir: HardwareIR,
    ) -> VerificationVerdict:
        """V-stage: Invoke an external or reference physics solver for ground truth."""

    def run_single_cycle(
        self,
        ir: HardwareIR,
        feedback: VerificationVerdict | None = None,
        topology_step: int = 0,
    ) -> tuple[TopologyProposal, OptimizationResult, VerificationVerdict]:
        proposal = self.propose_topology(ir, feedback=feedback, topology_step=topology_step)
        opt = self.optimize_parameters(proposal, ir)
        verdict = self.verify_physics(opt, ir)
        return proposal, opt, verdict
