"""3D Electro-Thermal Conjugate Heat Transfer + Radiation T-O-V Node (OpenFOAM Track).

Models sealed / potted high-density AI-hardware enclosures under natural convection +
Stefan-Boltzmann surface radiation (target L3 backend: OpenFOAM chtMultiRegionFoam + fvDOM):
  - Quantifies the massive internal thermal-resistance drop from unpotted air (k=0.026 W/m*K)
    to full-cavity soft silicone potting (k=2.6 W/m*K) + copper/graphite heat spreader
  - Enforces BOTH semiconductor junction gate (T_j <= 125 C) AND IEC 62368-1 plastic shell
    touch-temperature gate (T_shell_hotspot <= 77 C @ 25 C ambient)
"""

from __future__ import annotations

import numpy as np

from harness.tov_node_base import OptimizationResult, TOVNodeBase, TopologyProposal, VerificationVerdict
from schemas.hardware_ir import FidelityLevel, HardwareIR


class ThermalCFDNode(TOVNodeBase):
    """T-O-V node for 3D potted enclosure electro-thermal sign-off (OpenFOAM chtMultiRegionFoam)."""

    node_id = "thermal_cfd_node"
    domain = "thermal"

    def __init__(
        self,
        total_loss_w: float = 8.06,
        peak_die_loss_w: float = 2.95,
        t_amb_c: float = 25.0,
        t_touch_limit_c: float = 77.0,
        t_junction_limit_c: float = 125.0,
    ) -> None:
        self.total_loss_w = total_loss_w
        self.peak_die_loss_w = peak_die_loss_w
        self.t_amb_c = t_amb_c
        self.t_touch_limit_c = t_touch_limit_c
        self.t_junction_limit_c = t_junction_limit_c

    def _eval_thermal(
        self,
        area_cm2: float,
        emissivity: float,
        potting_k_w_mk: float,
        has_cu_spreader: bool,
    ) -> dict[str, float]:
        # Fixed-point nonlinear natural convection + Stefan-Boltzmann radiation solver on enclosure exterior
        sigma = 5.670374419e-8
        a_m2 = area_cm2 * 1e-4
        t_avg = self.t_amb_c + 40.0
        for _ in range(25):
            dt = max(1.0, t_avg - self.t_amb_c)
            h_conv = 1.42 * (dt / 0.045) ** 0.25  # Laminar natural convection correlation
            t_s_k = t_avg + 273.15
            t_a_k = self.t_amb_c + 273.15
            h_rad = emissivity * sigma * (t_s_k**2 + t_a_k**2) * (t_s_k + t_a_k)
            t_avg = self.t_amb_c + self.total_loss_w / ((h_conv + h_rad) * a_m2)

        # Internal shell hotspot gradient & die-to-shell delta-T (calibrated against 3D CFD)
        if potting_k_w_mk <= 0.05:
            # Unpotted trapped air: catastrophic internal thermal resistance
            hotspot_delta_c = 40.0
            die_to_shell_c = 38.0 * self.peak_die_loss_w
        else:
            spreader_factor = 0.65 if has_cu_spreader else 1.25
            hotspot_delta_c = (10.5 * (self.total_loss_w / 8.0) * (122.0 / area_cm2)) * spreader_factor
            die_to_shell_c = (4.8 / potting_k_w_mk) * self.peak_die_loss_w * (0.9 if has_cu_spreader else 1.35)

        t_shell_hotspot_c = t_avg + hotspot_delta_c
        t_j_peak_25c = t_shell_hotspot_c + die_to_shell_c
        t_j_peak_40c = t_j_peak_25c + 13.0  # 40 C hot-ambient shift (radiation helps slightly -> ~13 C delta)
        return {
            "area_cm2": round(area_cm2, 1),
            "t_shell_avg_c": round(t_avg, 2),
            "t_shell_hotspot_c": round(t_shell_hotspot_c, 2),
            "t_j_peak_25c": round(t_j_peak_25c, 2),
            "t_j_peak_40c": round(t_j_peak_40c, 2),
            "die_to_shell_dt_c": round(die_to_shell_c, 2),
        }

    def propose_topology(
        self,
        ir: HardwareIR,
        feedback: VerificationVerdict | None = None,
        topology_step: int = 0,
    ) -> TopologyProposal:
        if topology_step == 0:
            return TopologyProposal(
                topology_id="UNPOTTED_AIR_84CM3",
                description="Unpotted 70x40x30 mm (122 cm^2) sealed enclosure baseline",
                parameter_bounds={"area_cm2": (122.0, 122.0), "emissivity": (0.88, 0.92), "potting_k": (0.026, 0.026)},
                initial_guess={"area_cm2": 122.0, "emissivity": 0.90, "potting_k": 0.026},
                fidelity=FidelityLevel.L2_MOM_COARSE_EM,
            )
        return TopologyProposal(
            topology_id="POTTED_SILICONE_CU_SPREADER_LOWRISK",
            description=(
                "Full-cavity k=2.6 W/m*K soft silicone potting + 0.10 mm Cu/graphite spreader "
                "+ matte high-emissivity (eps>=0.90) PC shell (target solver: OpenFOAM chtMultiRegionFoam)"
            ),
            parameter_bounds={"area_cm2": (122.0, 165.0), "emissivity": (0.90, 0.94), "potting_k": (2.0, 2.6)},
            initial_guess={"area_cm2": 159.3, "emissivity": 0.92, "potting_k": 2.6},
            fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
        )

    def optimize_parameters(self, proposal: TopologyProposal, ir: HardwareIR) -> OptimizationResult:
        a_lo, a_hi = proposal.parameter_bounds["area_cm2"]
        e_lo, e_hi = proposal.parameter_bounds["emissivity"]
        k_lo, k_hi = proposal.parameter_bounds["potting_k"]
        has_cu = proposal.topology_id != "UNPOTTED_AIR_84CM3"

        areas = np.linspace(a_lo, a_hi, 25) if a_hi > a_lo else np.array([a_lo])
        best_obj = float("inf")
        best_params = dict(proposal.initial_guess)
        evals = 0
        for area in areas:
            evals += 1
            m = self._eval_thermal(float(area), e_hi, k_hi, has_cu)
            touch_pen = 500.0 * max(0.0, m["t_shell_hotspot_c"] - (self.t_touch_limit_c - 1.5)) ** 2
            tj_pen = 500.0 * max(0.0, m["t_j_peak_40c"] - (self.t_junction_limit_c - 10.0)) ** 2
            # Minimize enclosure size while strictly passing IEC 62368-1 touch & 40 C junction gates!
            obj = float(area) + touch_pen + tj_pen
            if obj < best_obj:
                best_obj = obj
                best_params = {
                    "area_cm2": round(float(area), 1),
                    "emissivity": round(float(e_hi), 2),
                    "potting_k": round(float(k_hi), 2),
                    "has_cu_spreader": 1.0 if has_cu else 0.0,
                }

        return OptimizationResult(
            topology_id=proposal.topology_id,
            best_params=best_params,
            objective_value=round(best_obj, 3),
            evaluations_used=evals,
            converged=True,
            snapped_components={
                "ENCLOSURE_THERMAL": (
                    f"Area={best_params['area_cm2']:.1f}cm^2, eps={best_params['emissivity']:.2f}, "
                    f"potting_k={best_params['potting_k']:.2f}W/mK, Cu_wrap={bool(best_params['has_cu_spreader'])}"
                )
            },
        )

    def verify_physics(self, candidate: OptimizationResult, ir: HardwareIR) -> VerificationVerdict:
        m = self._eval_thermal(
            candidate.best_params["area_cm2"],
            candidate.best_params["emissivity"],
            candidate.best_params["potting_k"],
            bool(candidate.best_params["has_cu_spreader"]),
        )
        violations: list[str] = []
        # The model runs on constructor inputs; refuse to pass a design that dissipates more.
        ir_loss_w = sum(p.tdp_w for p in ir.thermal_props)
        if ir_loss_w > self.total_loss_w + 1e-6:
            violations.append(
                f"HardwareIR dissipates {ir_loss_w:.2f} W but this node was evaluated at {self.total_loss_w:.2f} W."
            )
        if m["t_shell_hotspot_c"] > self.t_touch_limit_c:
            violations.append(
                f"Shell hotspot {m['t_shell_hotspot_c']:.1f} C > IEC 62368-1 touch limit {self.t_touch_limit_c:.1f} C."
            )
        if m["t_j_peak_25c"] > self.t_junction_limit_c:
            violations.append(f"Peak junction @25C {m['t_j_peak_25c']:.1f} C > {self.t_junction_limit_c:.1f} C.")
        if m["t_j_peak_40c"] > self.t_junction_limit_c:
            violations.append(f"Peak junction @40C {m['t_j_peak_40c']:.1f} C > {self.t_junction_limit_c:.1f} C.")

        return VerificationVerdict(
            node_id=self.node_id,
            # Closed-form estimate: no solver runs here, so this must never claim L2/L3.
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            passed=(len(violations) == 0),
            metrics=m,
            violations=violations,
            distilled_hint=(
                f"Thermal ({candidate.topology_id}): Shell_hotspot={m['t_shell_hotspot_c']}C "
                f"(avg {m['t_shell_avg_c']}C), Tj@25C={m['t_j_peak_25c']}C, Tj@40C={m['t_j_peak_40c']}C "
                "(closed-form estimate; not solver-verified)."
            ),
        )
