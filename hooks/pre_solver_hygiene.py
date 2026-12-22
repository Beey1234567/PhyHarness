"""Pre-Solver Hygiene, Cross-Tool Semantic Audit & Post-Solver Physical Sanity Hooks.

Encodes hard-won 3D EM / SI / PI physics lessons:
- Pre-Flight: mesh density, mmWave copper roughness (Huray), port de-embedding,
  full-board ODB++ requirement for SI/PI, and strict Power-Pin-Only DC-IR boundary checks.
- Cross-Tool Audit: blocks printed PCB copper from entering Circuit Role and blocks
  ghost Circuit-Role objects with no attached circuit model.
- Post-Solver: enforces passivity (max svd(S) <= 1.001), reciprocity (max |S-S^T| <= 1e-6),
  adaptive mesh convergence (|Delta S| <= 0.015), finite numeric values, and zero vacuous PASS
  when mandatory physical validity metrics are missing.
"""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from adapters.base import SimulationResult
from schemas.hardware_ir import FidelityLevel, HardwareIR
from schemas.verification import VerificationStatus


class SolverHygieneReport(BaseModel):
    stage: str
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    violations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def run_cross_tool_semantic_audit(ir: HardwareIR) -> SolverHygieneReport:
    """Audit PCB -> ODB++ -> EM component role mapping before launching EM."""
    violations: list[str] = []
    warnings: list[str] = []

    if not ir.components:
        return SolverHygieneReport(
            stage="cross_tool_semantic_audit",
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            violations=["No components present in HardwareIR to audit cross-tool Layout/Circuit roles."],
        )

    for comp in ir.components:
        if comp.is_printed_structure and comp.em_role != "Layout":
            violations.append(
                f"Cross-tool role error: printed copper '{comp.refdes}' is in '{comp.em_role}' Role; MUST be 'Layout'."
            )
        if comp.em_role == "Circuit" and not comp.has_circuit_model:
            violations.append(
                f"Ghost Circuit-Role object '{comp.refdes}' ({comp.mpn}): marked Circuit Role with has_circuit_model=False."
            )
        if comp.em_role == "Circuit" and comp.exclude_from_bom and not comp.is_printed_structure:
            warnings.append(
                f"Component '{comp.refdes}' is DNP (exclude_from_bom=True) yet active in Circuit Role — verify intent."
            )

    passed = len(violations) == 0
    return SolverHygieneReport(
        stage="cross_tool_semantic_audit",
        passed=passed,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        violations=violations,
        warnings=warnings,
    )


def run_pre_solver_hygiene_check(
    *,
    fidelity: FidelityLevel,
    analysis_type: str,
    max_freq_ghz: float,
    cells_per_wavelength: float,
    surface_roughness_enabled: bool,
    port_deembedding_enabled: bool,
    uses_full_board_odb: bool = True,
    dc_ir_power_pin_only: bool = True,
    has_dc_0hz_point: bool = True,
    potting_declared_er: float | None = None,
    potting_datasheet_er: float | None = None,
    dc_isolation_ohm: float | None = None,
    min_dc_isolation_ohm: float = 1e5,
) -> SolverHygieneReport:
    """Deterministic Pre-ToolUse check before burning hours of EM/PI/SI solver compute."""
    violations: list[str] = []
    warnings: list[str] = []

    if not math.isfinite(max_freq_ghz) or not math.isfinite(cells_per_wavelength):
        return SolverHygieneReport(
            stage="pre_solver_hygiene",
            passed=False,
            status=VerificationStatus.INVALID,
            violations=["Non-finite max_freq_ghz or cells_per_wavelength supplied to pre-solver hygiene check."],
        )

    min_cpw = 10.0 if fidelity == FidelityLevel.L2_MOM_COARSE_EM else 20.0
    if fidelity != FidelityLevel.L1_CALIBRATED_SCHEMATIC and cells_per_wavelength < min_cpw:
        violations.append(
            f"Mesh too coarse for {fidelity.value}: {cells_per_wavelength} cpw < minimum {min_cpw} cpw."
        )

    if max_freq_ghz >= 24.0 and fidelity == FidelityLevel.L3_FULL_3D_SIGN_OFF and not surface_roughness_enabled:
        violations.append(
            f"mmWave L3 sign-off ({max_freq_ghz:.1f} GHz) MUST enable copper surface roughness (e.g. Huray model)."
        )

    if fidelity != FidelityLevel.L1_CALIBRATED_SCHEMATIC and not port_deembedding_enabled and analysis_type in (
        "rf_matching_sp",
        "mom_planar_antenna",
        "3d_fem_radome",
    ):
        warnings.append("Port de-embedding is disabled; verify launch parasitics are not double-counted.")

    if analysis_type in ("3d_dc_ir", "3d_ac_pdn", "pa_si_eye") and not uses_full_board_odb:
        violations.append(
            f"Analysis '{analysis_type}' MUST import full-board ODB++ (local PCB cutout distorts return paths & PPR)."
        )

    if analysis_type == "3d_dc_ir" and not dc_ir_power_pin_only:
        violations.append(
            "3D DC-IR MUST restrict VRM/Sink attachment to strict Power-Pin-Only pins (avoid false shorting through GND/NC pins)."
        )

    if analysis_type in ("3d_ac_pdn", "pa_si_eye", "pe_smps_em", "pe_conducted_emi") and not has_dc_0hz_point:
        violations.append(f"Analysis '{analysis_type}' requires a 0 Hz DC point for causal transient / IR extraction.")

    if potting_declared_er is not None and potting_datasheet_er is not None:
        if not (math.isfinite(potting_declared_er) and math.isfinite(potting_datasheet_er)):
            return SolverHygieneReport(
                stage="pre_solver_hygiene",
                passed=False,
                status=VerificationStatus.INVALID,
                violations=["Non-finite potting_declared_er or potting_datasheet_er supplied."],
            )
        rel_err = abs(potting_declared_er - potting_datasheet_er) / max(1e-6, potting_datasheet_er)
        if rel_err > 0.15:
            violations.append(
                f"Potting dielectric mismatch: EM stackup uses er={potting_declared_er:.2f} vs datasheet "
                f"er={potting_datasheet_er:.2f} ({rel_err * 100:.1f}% > 15% tolerance); update stackup before EMI sign-off."
            )

    if dc_isolation_ohm is not None:
        if not math.isfinite(dc_isolation_ohm):
            return SolverHygieneReport(
                stage="pre_solver_hygiene",
                passed=False,
                status=VerificationStatus.INVALID,
                violations=["Non-finite dc_isolation_ohm supplied to pre-solver 0 Hz isolation gate."],
            )
        if dc_isolation_ohm < min_dc_isolation_ohm:
            violations.append(
                f"0 Hz DC isolation short detected: R_dc={dc_isolation_ohm:.2f} Ohm < {min_dc_isolation_ohm:.0f} Ohm "
                "(audit inner-plane via antipads before launching transient convolution)."
            )

    passed = len(violations) == 0
    return SolverHygieneReport(
        stage="pre_solver_hygiene",
        passed=passed,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        violations=violations,
        warnings=warnings,
    )


def run_post_solver_sanity_check(
    result: SimulationResult,
    *,
    is_passive_network: bool = True,
    is_reciprocal_network: bool = True,
    max_allowed_delta_s: float = 0.015,
    require_mesh_convergence: bool = False,
) -> SolverHygieneReport:
    """Deterministic Post-ToolUse physical validity gate on solver S-parameters & convergence."""
    violations: list[str] = []
    warnings: list[str] = []
    has_invalid = False
    has_incomplete = False

    if not result.success:
        violations.append(f"Solver execution failed: {result.error_message or 'unknown error'}.")
        return SolverHygieneReport(
            stage="post_solver_sanity",
            passed=False,
            status=VerificationStatus.FAIL,
            violations=violations,
        )

    # Check all reported scalar metrics are finite
    for mk, mv in result.metrics.items():
        if not math.isfinite(float(mv)):
            has_invalid = True
            violations.append(f"Non-finite solver metric '{mk}'={mv!r} (NaN/Inf rejected).")

    if is_passive_network:
        if result.max_singular_value is None:
            has_incomplete = True
            violations.append("Passivity check required, but max_singular_value was not reported by solver.")
        elif not math.isfinite(result.max_singular_value):
            has_invalid = True
            violations.append(f"Non-finite passivity metric: max_singular_value={result.max_singular_value!r}.")
        elif result.max_singular_value > 1.001:
            violations.append(
                f"Passivity violation: max(svd(S))={result.max_singular_value:.6f} > 1.001 on passive network."
            )

    if is_reciprocal_network:
        if result.max_reciprocity_error is None:
            has_incomplete = True
            violations.append("Reciprocity check required, but max_reciprocity_error was not reported by solver.")
        elif not math.isfinite(result.max_reciprocity_error):
            has_invalid = True
            violations.append(f"Non-finite reciprocity metric: max_reciprocity_error={result.max_reciprocity_error!r}.")
        elif result.max_reciprocity_error > 1e-6:
            violations.append(
                f"Reciprocity violation: max(|S - S^T|)={result.max_reciprocity_error:.2e} > 1e-6."
            )

    if require_mesh_convergence:
        if result.mesh_delta_s is None:
            has_incomplete = True
            violations.append("L3 mesh convergence required, but mesh_delta_s was not reported by solver.")
        elif not math.isfinite(result.mesh_delta_s):
            has_invalid = True
            violations.append(f"Non-finite mesh convergence metric: mesh_delta_s={result.mesh_delta_s!r}.")
        elif result.mesh_delta_s > max_allowed_delta_s:
            violations.append(
                f"Mesh unconverged: |Delta S|={result.mesh_delta_s:.4f} > limit {max_allowed_delta_s:.4f}."
            )

    if has_invalid:
        status = VerificationStatus.INVALID
    elif violations and not has_incomplete:
        status = VerificationStatus.FAIL
    elif has_incomplete:
        status = VerificationStatus.INCOMPLETE
    else:
        status = VerificationStatus.PASS

    return SolverHygieneReport(
        stage="post_solver_sanity",
        passed=(status == VerificationStatus.PASS),
        status=status,
        violations=violations,
        warnings=warnings,
    )
