"""Solver-Agnostic Adapter Interface (MCP / Local CLI / Pure Python).

Every backend — whether the zero-dependency Python reference engine, an open-source
community solver (KiCad / openEMS / Palace / ngspice), or a user-supplied external
MCP physics backend (BYO-Solver) — implements this exact contract with explicit
capability negotiation and output-schema validation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import math
from typing import Any

from pydantic import BaseModel, Field

from schemas.hardware_ir import FidelityLevel
from schemas.verification import VerificationStatus


# Canonical required output metrics per analysis family (prevents cross-domain fake success)
DEFAULT_REQUIRED_OUTPUT_METRICS: dict[str, set[str]] = {
    "rf_matching_sp": {"s11_at_target_db", "resonant_freq_ghz", "transducer_loss_db"},
    "rf_2port_sp": {"s11_at_target_db"},
    "mom_planar_antenna": {"s11_at_target_db"},
    "3d_fem_radome": {"s11_at_target_db"},
    "3d_dc_ir": {"v_min_v", "ir_drop_mv"},
    "3d_ac_pdn": {"max_impedance_ohm"},
    "pa_si_eye": {"eye_height_mv"},
    "thermal_steady": {"max_temp_c"},
    "acoustic_spl": {"spl_db"},
    "optical_coupling": {"insertion_loss_db"},
}


class SolverCapabilities(BaseModel):
    """Declarative capability contract advertised by every SolverAdapter."""

    supported_analyses: set[str] = Field(default_factory=set)
    supported_fidelities: set[FidelityLevel] = Field(default_factory=set)
    supported_dimensions: set[str] = Field(default_factory=lambda: {"2D"})
    supported_input_formats: set[str] = Field(default_factory=lambda: {"hardware_ir"})
    required_output_metrics: dict[str, set[str]] = Field(default_factory=dict)


class AdapterHealth(BaseModel):
    adapter_name: str
    ready: bool
    version: str = "unknown"
    license_mode: str = "open"
    endpoint_or_path: str = "[REDACTED]"
    notes: str = ""


class SimulationRequest(BaseModel):
    request_id: str
    fidelity: FidelityLevel
    analysis_type: str = Field(
        description="e.g. 'rf_matching_sp', 'mom_planar_antenna', '3d_fem_radome', '3d_dc_ir', '3d_ac_pdn', 'pa_si_eye', 'thermal_steady'"
    )
    freq_ghz: list[float] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    full_odb_path: str | None = None
    cutout_enclosure_bbox_mm: tuple[float, float, float, float, float, float] | None = None


class SimulationResult(BaseModel):
    request_id: str
    adapter_name: str
    fidelity: FidelityLevel
    success: bool
    status: VerificationStatus = VerificationStatus.PASS
    analysis_type: str = ""
    freq_ghz: list[float] = Field(default_factory=list)
    s11_complex: list[tuple[float, float]] = Field(
        default_factory=list,
        description="Complex S11 as (real, imag) pairs per frequency point.",
    )
    s21_complex: list[tuple[float, float]] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)
    max_singular_value: float | None = Field(
        default=None,
        description="Passivity check metric: max(svd(S)) must be <= 1.001 for passive networks.",
    )
    max_reciprocity_error: float | None = Field(
        default=None,
        description="Reciprocity check metric: max(|S - S^T|) must be <= 1e-6 for passive reciprocal networks.",
    )
    mesh_delta_s: float | None = None
    artifact_paths: list[str] = Field(default_factory=list)
    error_message: str | None = None


class SolverAdapter(ABC):
    """Abstract base class for pluggable physics solvers with mandatory capability negotiation."""

    adapter_name: str = "abstract_solver"
    supported_fidelities: set[FidelityLevel] = {FidelityLevel.L1_CALIBRATED_SCHEMATIC}
    supported_analyses: set[str] = set()
    supported_dimensions: set[str] = {"2D"}
    supported_input_formats: set[str] = {"hardware_ir"}

    def capabilities(self) -> SolverCapabilities:
        req_out = {
            a: set(DEFAULT_REQUIRED_OUTPUT_METRICS[a])
            for a in self.supported_analyses
            if a in DEFAULT_REQUIRED_OUTPUT_METRICS
        }
        return SolverCapabilities(
            supported_analyses=set(self.supported_analyses),
            supported_fidelities=set(self.supported_fidelities),
            supported_dimensions=set(self.supported_dimensions),
            supported_input_formats=set(self.supported_input_formats),
            required_output_metrics=req_out,
        )

    def validate_request(self, request: SimulationRequest) -> str | None:
        """Return an error string if the request violates adapter capabilities, else None."""
        caps = self.capabilities()
        if request.fidelity not in caps.supported_fidelities:
            return (
                f"Capability mismatch: adapter '{self.adapter_name}' does not support fidelity "
                f"'{request.fidelity.value}' (supported: {sorted(f.value for f in caps.supported_fidelities)})."
            )
        if caps.supported_analyses and request.analysis_type not in caps.supported_analyses:
            return (
                f"Capability mismatch: adapter '{self.adapter_name}' does not support analysis_type "
                f"'{request.analysis_type}' (supported: {sorted(caps.supported_analyses)})."
            )
        return None

    def validate_result(self, request: SimulationRequest, result: SimulationResult) -> SimulationResult:
        """Verify non-finite metrics and analysis-specific required output schema."""
        if not result.success:
            if result.status == VerificationStatus.PASS:
                result.status = VerificationStatus.FAIL
            return result

        # Check all reported metrics are finite
        bad_nonfinite = [k for k, v in result.metrics.items() if not math.isfinite(float(v))]
        if bad_nonfinite:
            result.success = False
            result.status = VerificationStatus.INVALID
            result.error_message = f"Non-finite metrics returned by '{self.adapter_name}': {bad_nonfinite}"
            return result

        caps = self.capabilities()
        required = caps.required_output_metrics.get(request.analysis_type, set())
        if not required and not result.metrics:
            result.success = False
            result.status = VerificationStatus.INCOMPLETE
            result.error_message = f"'{self.adapter_name}' returned no metrics for '{request.analysis_type}'."
            return result
        missing = sorted(k for k in required if k not in result.metrics)
        if missing:
            result.success = False
            result.status = VerificationStatus.INCOMPLETE
            result.error_message = (
                f"Output schema mismatch for '{request.analysis_type}' on '{self.adapter_name}': "
                f"missing required metrics {missing}."
            )
            return result

        result.analysis_type = request.analysis_type
        result.status = VerificationStatus.PASS
        return result

    @abstractmethod
    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        """Probe solver reachability and backend health."""

    @abstractmethod
    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        """Execute a deterministic physical simulation and return verifiable results."""
