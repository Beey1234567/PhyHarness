"""Power Electronics (SMPS / GaN / CISPR 32 EMI) T-O-V Node (openEMS/Palace + ngspice/Xyce Track).

Encodes deterministic power-stage sign-off physics learned from high-density GaN converters:
  - Vertical magnetic flux-canceling hot-loop inductance (L_loop <= 1.5 nH)
  - GaN gate safety ceiling (V_GS_peak <= 5.6 V on 6 V abs-max eGaN via 5.0 V drive + 5.15 V clamp)
  - Low-side Miller shoot-through bounce margin (V_GS_LS_bounce <= 1.2 V)
  - Dual-parallel pulse-rated RC snubber power derating (<= 75% per resistor)
  - CISPR 32 Class B conducted EMI margin (>= +6.0 dB) coupled with upstream transformer C_ps
"""

from __future__ import annotations

import math

import numpy as np

from harness.tov_node_base import OptimizationResult, TOVNodeBase, TopologyProposal, VerificationVerdict
from schemas.hardware_ir import FidelityLevel, HardwareIR


class PowerElectronicsNode(TOVNodeBase):
    """T-O-V node for high-frequency GaN power stages & CISPR 32 EMI (openEMS/Palace + ngspice/Xyce)."""

    node_id = "power_electronics_node"
    domain = "power_electronics"

    def __init__(
        self,
        vin_v: float = 36.0,
        vout_v: float = 28.0,
        iload_a: float = 5.0,
        fsw_khz: float = 800.0,
        l_hotloop_nh: float = 0.61,
        c_ps_pf: float = 2.67,
    ) -> None:
        self.vin_v = vin_v
        self.vout_v = vout_v
        self.iload_a = iload_a
        self.fsw_khz = fsw_khz
        self.l_hotloop_nh = l_hotloop_nh
        self.c_ps_pf = c_ps_pf

    def _eval_power_stage(self, rg_hs_ohm: float, r_snub_ohm: float, c_snub_pf: float, v_drive_v: float, clamped: bool) -> dict[str, float]:
        # Switching rise time scales with R_g_hs; overshoot driven by L_loop * di/dt damped by RC snubber
        tr_ns = 1.8 + 0.42 * rg_hs_ohm
        di_dt_a_ns = self.iload_a / max(tr_ns, 0.5)
        l_tot_nh = self.l_hotloop_nh + 0.28  # PCB vertical loop + bottom cap ESL
        z_ring = math.sqrt((l_tot_nh * 1e-9) / ((320.0 + c_snub_pf) * 1e-12))
        damp = 1.0 / (1.0 + 0.55 * (c_snub_pf / 400.0) * (z_ring / max(r_snub_ohm, 0.2)))
        v_overshoot = l_tot_nh * di_dt_a_ns * 2.1 * damp
        v_sw_peak_v = self.vin_v + v_overshoot
        sw_overshoot_pct = 100.0 * v_overshoot / self.vin_v

        # Gate peak stress & low-side Miller bounce (C_gd/C_gs capacitive divider * dv/dt)
        v_gs_peak_v = min(5.18, v_drive_v + 0.08) if clamped else (v_drive_v + 1.15)
        dv_dt_v_ns = self.vin_v / max(tr_ns, 0.5)
        v_gs_ls_bounce_v = 0.085 * dv_dt_v_ns * (1.0 / (1.0 + 0.08 * rg_hs_ohm))

        # Power loss budget: conduction + switching + snubber (fsw * C_snub * Vin^2)
        p_out_w = self.vout_v * self.iload_a
        p_cond_w = (self.iload_a**2) * (0.0044 + 0.0043 + 0.0025)
        p_sw_w = 0.5 * self.vin_v * self.iload_a * (tr_ns * 1e-9) * (self.fsw_khz * 1e3) * 0.42
        p_snub_w = (self.fsw_khz * 1e3) * (c_snub_pf * 1e-12) * (self.vin_v**2) * 0.68
        p_loss_w = p_cond_w + p_sw_w + p_snub_w + 0.35  # + core/driver quiescent
        eff_pct = 100.0 * p_out_w / (p_out_w + p_loss_w)

        # CISPR 32 Class B conducted EMI margin (strongly coupled to upstream C_ps and dv/dt)
        cm_penalty_db = 20.0 * math.log10(max(self.c_ps_pf, 0.5) / 2.67)
        slew_penalty_db = 10.0 * math.log10(max(dv_dt_v_ns, 1.0) / 7.2)
        cemi_margin_db = 19.2 - cm_penalty_db - slew_penalty_db

        return {
            "v_sw_peak_v": round(v_sw_peak_v, 2),
            "sw_overshoot_pct": round(sw_overshoot_pct, 2),
            "v_gs_peak_v": round(v_gs_peak_v, 3),
            "v_gs_ls_bounce_v": round(v_gs_ls_bounce_v, 3),
            "p_snub_total_w": round(p_snub_w, 3),
            "p_snub_per_resistor_w": round(p_snub_w * 0.5, 3),  # Dual-parallel 0805 pulse resistors
            "p_loss_w": round(p_loss_w, 3),
            "efficiency_pct": round(eff_pct, 2),
            "cemi_worst_margin_db": round(cemi_margin_db, 2),
        }

    def propose_topology(
        self,
        ir: HardwareIR,
        feedback: VerificationVerdict | None = None,
        topology_step: int = 0,
    ) -> TopologyProposal:
        if topology_step == 0:
            return TopologyProposal(
                topology_id="MONOLITHIC_HB_GAN_VERTICAL_LOOP_CLAMPED",
                description=(
                    "Monolithic half-bridge GaN (5.0V drive + 5.15V clamp) + bottom vertical bypass cap "
                    "+ dual-parallel 0805 RC snubber (target solvers: openEMS/Palace + ngspice/Xyce)"
                ),
                parameter_bounds={"rg_hs_ohm": (4.7, 12.0), "r_snub_ohm": (1.0, 3.3), "c_snub_pf": (470.0, 1200.0)},
                initial_guess={"rg_hs_ohm": 8.2, "r_snub_ohm": 1.5, "c_snub_pf": 820.0},
                fidelity=FidelityLevel.L2_MOM_COARSE_EM,
            )
        return TopologyProposal(
            topology_id="MONOLITHIC_HB_GAN_TWO_STAGE_EMI_FILTER",
            description="Monolithic HB GaN + upgraded 2-stage CM/DM filter & damped bus for stringent CISPR 32 margin",
            parameter_bounds={"rg_hs_ohm": (6.8, 15.0), "r_snub_ohm": (1.2, 2.7), "c_snub_pf": (680.0, 1200.0)},
            initial_guess={"rg_hs_ohm": 9.1, "r_snub_ohm": 1.5, "c_snub_pf": 1000.0},
            fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
        )

    def optimize_parameters(self, proposal: TopologyProposal, ir: HardwareIR) -> OptimizationResult:
        rg_lo, rg_hi = proposal.parameter_bounds["rg_hs_ohm"]
        rs_lo, rs_hi = proposal.parameter_bounds["r_snub_ohm"]
        cs_lo, cs_hi = proposal.parameter_bounds["c_snub_pf"]

        best_obj = float("inf")
        best_params = dict(proposal.initial_guess)
        evals = 0
        for rg in np.linspace(rg_lo, rg_hi, 12):
            for rs in np.linspace(rs_lo, rs_hi, 8):
                for cs in np.linspace(cs_lo, cs_hi, 8):
                    evals += 1
                    m = self._eval_power_stage(float(rg), float(rs), float(cs), v_drive_v=5.0, clamped=True)
                    ov_pen = 50.0 * max(0.0, m["sw_overshoot_pct"] - 14.5) ** 2
                    mil_pen = 80.0 * max(0.0, m["v_gs_ls_bounce_v"] - 0.90) ** 2
                    snub_pen = 40.0 * max(0.0, m["p_snub_per_resistor_w"] - 0.375) ** 2
                    emi_pen = 10.0 * max(0.0, 10.0 - m["cemi_worst_margin_db"]) ** 2
                    obj = m["p_loss_w"] + ov_pen + mil_pen + snub_pen + emi_pen
                    if obj < best_obj:
                        best_obj = obj
                        best_params = {
                            "rg_hs_ohm": round(float(rg), 2),
                            "r_snub_ohm": round(float(rs), 2),
                            "c_snub_pf": round(float(cs), 1),
                        }

        return OptimizationResult(
            topology_id=proposal.topology_id,
            best_params=best_params,
            objective_value=round(best_obj, 4),
            evaluations_used=evals,
            converged=True,
            snapped_components={
                "R_SNUB_DUAL": f"2x {best_params['r_snub_ohm']*2:.1f} Ohm 0805 0.5W pulse-rated (parallel)",
                "C_SNUB": f"{best_params['c_snub_pf']:.0f} pF / 100V C0G 0603",
            },
        )

    def verify_physics(self, candidate: OptimizationResult, ir: HardwareIR) -> VerificationVerdict:
        m = self._eval_power_stage(
            candidate.best_params["rg_hs_ohm"],
            candidate.best_params["r_snub_ohm"],
            candidate.best_params["c_snub_pf"],
            v_drive_v=5.0,
            clamped=True,
        )
        violations: list[str] = []
        if m["sw_overshoot_pct"] > 15.0:
            violations.append(f"Switch-node overshoot {m['sw_overshoot_pct']:.2f}% > 15.0% gate.")
        if m["v_gs_peak_v"] > 5.6:
            violations.append(f"GaN gate peak V_GS={m['v_gs_peak_v']:.3f} V > 5.60 V safety gate.")
        if m["v_gs_ls_bounce_v"] > 1.2:
            violations.append(f"LS gate Miller bounce {m['v_gs_ls_bounce_v']:.3f} V > 1.20 V shoot-through gate.")
        if m["p_snub_per_resistor_w"] > 0.375:
            violations.append(f"Snubber resistor dissipation {m['p_snub_per_resistor_w']:.3f} W > 0.375 W (75% of 0.5W).")
        if m["cemi_worst_margin_db"] < 6.0:
            violations.append(f"CISPR 32 Class B conducted EMI margin {m['cemi_worst_margin_db']:.2f} dB < +6.0 dB.")

        return VerificationVerdict(
            node_id=self.node_id,
            # Closed-form estimate: no solver runs here, so this must never claim L2/L3.
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            passed=(len(violations) == 0),
            metrics=m,
            violations=violations,
            distilled_hint=(
                f"Power stage ({self.fsw_khz:.0f}kHz): eta={m['efficiency_pct']}%, V_SW={m['v_sw_peak_v']}V "
                f"(+{m['sw_overshoot_pct']}%), Miller={m['v_gs_ls_bounce_v']}V, CISPR32=+{m['cemi_worst_margin_db']}dB "
                "(closed-form estimate; not solver-verified)."
            ),
        )
