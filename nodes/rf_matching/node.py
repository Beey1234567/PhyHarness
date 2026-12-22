"""RF Impedance Matching T-O-V Node (Broadband Parasitic-Aware E24 + Monte Carlo Yield).

Demonstrates the complete PhyHarness T-O-V micro-architecture:
  T: All-quadrant Smith-Chart topology selection (handles both capacitive & inductive
     low-R / high-R detuned antennas at Step 0, escalating to 3-element Pi at Step 1)
  O: Zero-LLM-token multi-scale pattern search across the full operating band (center +
     band edges) with real commercial E24 snapping and 0402 ESR/ESL/SRF parasitics
  V: Ground-truth broadband S-parameter sweep + Post-Solver Passivity/Reciprocity Gate +
     RF Feature Distillation + 500-trial +/-8% Monte Carlo Tolerance Yield Sign-Off
"""

from __future__ import annotations

from typing import Any

import numpy as np

from adapters.base import SimulationRequest, SolverAdapter
from adapters.ref_python_skrf.solver import snap_to_e24
from critics.rf_feature_distiller import distill_rf_s11_features
from harness.tov_node_base import OptimizationResult, TOVNodeBase, TopologyProposal, VerificationVerdict
from hooks.pre_solver_hygiene import run_post_solver_sanity_check
from schemas.hardware_ir import FidelityLevel, HardwareIR


class RFMatchingNode(TOVNodeBase):
    """T-O-V RF impedance matching node backed by any SolverAdapter."""

    node_id = "rf_matching"
    domain = "rf"

    def __init__(
        self,
        solver: SolverAdapter,
        target_freq_ghz: float = 2.44,
        band_ghz: tuple[float, float] | None = None,
        s11_target_db: float = -15.0,
        load_model: dict[str, Any] | None = None,
        include_0402_parasitics: bool = True,
        mc_tolerance_pct: float = 0.08,
        mc_trials: int = 500,
        min_yield_pct: float = 95.0,
    ) -> None:
        self.solver = solver
        self.target_freq_ghz = target_freq_ghz
        self.band_ghz = band_ghz or (round(target_freq_ghz - 0.04, 4), round(target_freq_ghz + 0.04, 4))
        self.s11_target_db = s11_target_db
        self.load_model = load_model or {"kind": "detuned_enclosure_antenna"}
        self.include_0402_parasitics = include_0402_parasitics
        self.mc_tolerance_pct = mc_tolerance_pct
        self.mc_trials = mc_trials
        self.min_yield_pct = min_yield_pct

    def _probe_raw_load_impedance(self, z0: float = 50.0) -> complex:
        """Query unwrapped complex load impedance Z_L(f0) through a zero-element pass-through."""
        req = SimulationRequest(
            request_id="probe_raw_load",
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            analysis_type="rf_matching_sp",
            freq_ghz=[self.target_freq_ghz],
            parameters={
                "target_freq_ghz": self.target_freq_ghz,
                "elements": [],
                "load_model": self.load_model,
            },
        )
        res = self.solver.run_simulation(req)
        gr, gi = res.s11_complex[0]
        g = complex(gr, gi)
        return z0 * (1.0 + g) / (1.0 - g if abs(1.0 - g) > 1e-9 else 1e-9)

    def propose_topology(
        self,
        ir: HardwareIR,
        feedback: VerificationVerdict | None = None,
        topology_step: int = 0,
    ) -> TopologyProposal:
        """T-stage: Smith-Chart all-quadrant discrete topology selection."""
        z_l = self._probe_raw_load_impedance()
        z0 = 50.0
        r_eff = max(z_l.real, 0.5)
        q_transform = float(np.sqrt(max(max(z0 / r_eff, r_eff / z0) - 1.0, 0.0))) + abs(z_l.imag) / r_eff
        if topology_step >= 1 or q_transform > 4.5:
            if z_l.real >= 50.0 or z_l.imag >= 0.0:
                return TopologyProposal(
                    topology_id="PI_SHUNT_C_SERIES_L_SHUNT_C",
                    description="3-element low-pass Pi matching network (Shunt-C1 + Series-L1 + Shunt-C2) for broadband/high-Q loads.",
                    parameter_bounds={"C1_pf": (0.2, 10.0), "L1_nh": (0.5, 15.0), "C2_pf": (0.2, 12.0)},
                    initial_guess={"C1_pf": 0.68, "L1_nh": 3.3, "C2_pf": 1.5},
                    discrete_series="E24",
                    fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
                )
            return TopologyProposal(
                topology_id="PI_SHUNT_C_SERIES_L_SHUNT_L",
                description="3-element Pi matching network (Shunt-C + Series-L + Shunt-L) for strongly capacitive low-Z loads.",
                parameter_bounds={"C1_pf": (0.2, 8.2), "L1_nh": (0.5, 15.0), "L2_nh": (0.8, 22.0)},
                initial_guess={"C1_pf": 1.2, "L1_nh": 3.3, "L2_nh": 5.6},
                discrete_series="E24",
                fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            )
        # Exact Smith-Chart analytical initial seeds (then polished by O-stage for 0402 parasitics & E24!)
        w0 = 2.0 * np.pi * self.target_freq_ghz * 1e9
        if z_l.real < z0:
            r_l = max(z_l.real, 0.5)
            qm = float(np.sqrt(max(z0 / r_l - 1.0, 0.01)))
            if z_l.imag <= 0.0:
                l_init = float(np.clip(((qm * r_l - z_l.imag) / w0) * 1e9, 0.4, 22.0))
                c_init = float(np.clip(((qm / z0) / w0) * 1e12, 0.2, 15.0))
                return TopologyProposal(
                    topology_id="L_SHUNT_C_SRC_SERIES_L_LOAD",
                    description="Step-up low-pass L-section (Shunt-C at 50Ω source + Series-L cancelling capacitive low-R load).",
                    parameter_bounds={"C1_pf": (0.2, 15.0), "L1_nh": (0.4, 22.0)},
                    initial_guess={"C1_pf": round(c_init, 3), "L1_nh": round(l_init, 3)},
                    discrete_series="E24",
                    fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
                )
            c_init = float(np.clip((1.0 / (w0 * max(qm * r_l + z_l.imag, 1.0))) * 1e12, 0.2, 18.0))
            l_init = float(np.clip((z0 / (w0 * qm)) * 1e9, 0.4, 22.0))
            return TopologyProposal(
                topology_id="L_SHUNT_L_SRC_SERIES_C_LOAD",
                description="Step-up high-pass L-section (Shunt-L at 50Ω source + Series-C cancelling inductive low-R load).",
                parameter_bounds={"L1_nh": (0.4, 22.0), "C1_pf": (0.2, 18.0)},
                initial_guess={"L1_nh": round(l_init, 3), "C1_pf": round(c_init, 3)},
                discrete_series="E24",
                fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            )

        # High-resistance / low-conductance load (Re(Z_L) >= 50 Ohm -> G_L <= Y_0)
        y_l = 1.0 / z_l
        g_l = max(y_l.real, 1e-4)
        y0 = 1.0 / z0
        qm = float(np.sqrt(max(y0 / g_l - 1.0, 0.01)))
        if z_l.imag >= 0.0:
            c_init = float(np.clip(((qm * g_l - y_l.imag) / w0) * 1e12, 0.2, 12.0))
            l_init = float(np.clip(((qm * z0) / w0) * 1e9, 0.4, 22.0))
            return TopologyProposal(
                topology_id="L_SERIES_L_SRC_SHUNT_C_LOAD",
                description="Step-down low-pass L-section (Series-L at source + Shunt-C across inductive/resistive high-R load).",
                parameter_bounds={"L1_nh": (0.4, 22.0), "C1_pf": (0.2, 12.0)},
                initial_guess={"L1_nh": round(l_init, 3), "C1_pf": round(c_init, 3)},
                discrete_series="E24",
                fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            )
        l_init = float(np.clip((1.0 / (w0 * max(qm * g_l + y_l.imag, 1e-4))) * 1e9, 0.4, 22.0))
        c_init = float(np.clip((1.0 / (w0 * max(qm * z0, 1.0))) * 1e12, 0.2, 12.0))
        return TopologyProposal(
            topology_id="L_SERIES_C_SRC_SHUNT_L_LOAD",
            description="Step-down high-pass L-section (Series-C at source + Shunt-L across capacitive high-R load).",
            parameter_bounds={"C1_pf": (0.2, 12.0), "L1_nh": (0.4, 22.0)},
            initial_guess={"C1_pf": round(c_init, 3), "L1_nh": round(l_init, 3)},
            discrete_series="E24",
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
        )

    def _ind(self, kind: str, val_nh: float) -> dict[str, Any]:
        d: dict[str, Any] = {"kind": kind, "value_nh": val_nh, "q_factor": 45.0 if self.include_0402_parasitics else 65.0}
        if self.include_0402_parasitics:
            d["c_par_pf"] = 0.05
        return d

    def _cap(self, kind: str, val_pf: float) -> dict[str, Any]:
        d: dict[str, Any] = {"kind": kind, "value_pf": val_pf, "q_factor": 120.0}
        if self.include_0402_parasitics:
            d["esl_nh"] = 0.30
            d["esr_ohm"] = 0.10
        return d

    def _elements_from_params(self, topology_id: str, params: dict[str, float]) -> list[dict[str, Any]]:
        if topology_id == "L_SHUNT_C_SRC_SERIES_L_LOAD":
            return [self._cap("shunt_C", params["C1_pf"]), self._ind("series_L", params["L1_nh"])]
        if topology_id == "L_SHUNT_L_SRC_SERIES_C_LOAD":
            return [self._ind("shunt_L", params["L1_nh"]), self._cap("series_C", params["C1_pf"])]
        if topology_id in ("L_SERIES_L_SRC_SHUNT_C_LOAD", "L_SERIES_L_SHUNT_C"):
            return [self._ind("series_L", params["L1_nh"]), self._cap("shunt_C", params["C1_pf"])]
        if topology_id == "L_SERIES_C_SRC_SHUNT_L_LOAD":
            return [self._cap("series_C", params["C1_pf"]), self._ind("shunt_L", params["L1_nh"])]
        if topology_id == "PI_SHUNT_C_SERIES_L_SHUNT_C":
            return [
                self._cap("shunt_C", params["C1_pf"]),
                self._ind("series_L", params["L1_nh"]),
                self._cap("shunt_C", params["C2_pf"]),
            ]
        return [
            self._cap("shunt_C", params["C1_pf"]),
            self._ind("series_L", params["L1_nh"]),
            self._ind("shunt_L", params["L2_nh"]),
        ]

    def _eval_band_objective(
        self,
        topology_id: str,
        params: dict[str, float],
        req_id: str,
        load_override: dict[str, Any] | None = None,
    ) -> tuple[float, float, float]:
        """Evaluate (objective_score, center_s11_db, worst_inband_s11_db) across [f_low, f_center, f_high]."""
        f_lo, f_hi = self.band_ghz
        pts = sorted({round(f_lo, 5), round(self.target_freq_ghz, 5), round(f_hi, 5)})
        req = SimulationRequest(
            request_id=req_id,
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            analysis_type="rf_matching_sp",
            freq_ghz=pts,
            parameters={
                "target_freq_ghz": self.target_freq_ghz,
                "elements": self._elements_from_params(topology_id, params),
                "load_model": load_override or self.load_model,
            },
        )
        res = self.solver.run_simulation(req)
        s11_dbs = [20.0 * np.log10(max(np.hypot(r, im), 1e-12)) for r, im in res.s11_complex]
        center_db = float(res.metrics["s11_at_target_db"])
        worst_band_db = float(max(s11_dbs))
        # Weighted broadband objective: deep center match + guaranteed band-edge margin
        score = 0.65 * center_db + 0.35 * worst_band_db
        return score, center_db, worst_band_db

    def optimize_parameters(
        self,
        proposal: TopologyProposal,
        ir: HardwareIR,
    ) -> OptimizationResult:
        """O-stage: Broadband multi-scale pattern search + commercial E24 snapping (0 LLM tokens)."""
        keys = list(proposal.initial_guess.keys())
        current = dict(proposal.initial_guess)
        best_score, _, _ = self._eval_band_objective(proposal.topology_id, current, "opt_init")
        evals = 1

        for step_frac in (0.35, 0.16, 0.07, 0.025, 0.008):
            for _ in range(3):
                improved = False
                for k in keys:
                    lo, hi = proposal.parameter_bounds[k]
                    delta = max(0.02, min((hi - lo) * step_frac, max(0.04, current[k] * step_frac * 2.5)))
                    for direction in (-1.0, 1.0):
                        cand = dict(current)
                        cand[k] = float(np.clip(current[k] + direction * delta, lo, hi))
                        score, _, _ = self._eval_band_objective(proposal.topology_id, cand, f"opt_{evals}")
                        evals += 1
                        if score < best_score:
                            best_score = score
                            current = cand
                            improved = True
                if not improved:
                    break

        # Neighborhood E24 discrete grid refinement around continuous optimum
        e24_Pool_per_key: dict[str, list[float]] = {}
        for k, v in current.items():
            lo, hi = proposal.parameter_bounds[k]
            cands = sorted({snap_to_e24(float(np.clip(v * mult, lo, hi))) for mult in (0.82, 0.91, 1.0, 1.10, 1.22)})
            e24_Pool_per_key[k] = cands

        best_snapped = {k: snap_to_e24(v) for k, v in current.items()}
        best_snap_score, best_center_db, _ = self._eval_band_objective(proposal.topology_id, best_snapped, "opt_e24_0")
        evals += 1

        # Coordinate polish over discrete E24 neighbors
        for _ in range(2):
            for k in keys:
                for cand_v in e24_Pool_per_key[k]:
                    trial = dict(best_snapped)
                    trial[k] = cand_v
                    sc, c_db, _ = self._eval_band_objective(proposal.topology_id, trial, f"opt_e24_{evals}")
                    evals += 1
                    if sc < best_snap_score:
                        best_snap_score = sc
                        best_center_db = c_db
                        best_snapped = trial

        part_labels = {
            k: f"{v:g} {'nH' if 'nh' in k.lower() else 'pF'} (E24 0402 High-Q)"
            for k, v in best_snapped.items()
        }
        return OptimizationResult(
            topology_id=proposal.topology_id,
            best_params=best_snapped,
            objective_value=round(best_center_db, 3),
            evaluations_used=evals,
            converged=best_center_db <= self.s11_target_db,
            snapped_components=part_labels,
        )

    def run_monte_carlo_yield(
        self,
        topology_id: str,
        nominal_params: dict[str, float],
        pass_threshold_db: float = -10.0,
        seed: int = 2026,
    ) -> float:
        """Evaluate +/-8% 2nd-tier passive batch spread + substrate/enclosure drift across full band."""
        if self.mc_trials <= 0:
            return 100.0
        rng = np.random.default_rng(seed)
        sigma = self.mc_tolerance_pct / 2.0  # 2-sigma = +/-tolerance_pct
        passes = 0
        for i in range(self.mc_trials):
            perturbed = {
                k: max(0.05, float(v * rng.normal(1.0, sigma)))
                for k, v in nominal_params.items()
            }
            load_mc = dict(self.load_model)
            if load_mc.get("kind") == "detuned_enclosure_antenna":
                base_f = float(load_mc.get("f_res_ghz", 2.18))
                # +/-2% substrate Dk batch tolerance -> +/-1% resonant frequency 2-sigma (sigma = 0.005)
                load_mc["f_res_ghz"] = base_f * float(rng.normal(1.0, 0.005))
            elif "r_ohm" in load_mc:
                jitter = float(rng.normal(1.0, 0.04))
                load_mc["r_ohm"] = float(load_mc["r_ohm"]) * jitter
                load_mc["x_ohm"] = float(load_mc.get("x_ohm", 0.0)) * jitter

            _, _, worst_band_db = self._eval_band_objective(
                topology_id, perturbed, f"mc_{i}", load_override=load_mc
            )
            if worst_band_db <= pass_threshold_db:
                passes += 1
        return round(100.0 * passes / self.mc_trials, 1)

    def verify_physics(
        self,
        candidate: OptimizationResult,
        ir: HardwareIR,
    ) -> VerificationVerdict:
        freqs = list(np.linspace(self.target_freq_ghz - 0.44, self.target_freq_ghz + 0.36, 161))
        req = SimulationRequest(
            request_id=f"verify_{candidate.topology_id}",
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            analysis_type="rf_matching_sp",
            freq_ghz=freqs,
            parameters={
                "target_freq_ghz": self.target_freq_ghz,
                "elements": self._elements_from_params(candidate.topology_id, candidate.best_params),
                "load_model": self.load_model,
            },
        )
        res = self.solver.run_simulation(req)
        sanity = run_post_solver_sanity_check(res, is_passive_network=True, is_reciprocal_network=True)
        features = distill_rf_s11_features(res, target_freq_ghz=self.target_freq_ghz)

        _, _, worst_inband_db = self._eval_band_objective(
            candidate.topology_id, candidate.best_params, "verify_band_edges"
        )
        mc_yield_pct = self.run_monte_carlo_yield(candidate.topology_id, candidate.best_params)

        violations = list(sanity.violations)
        if features.s11_at_target_db > self.s11_target_db:
            violations.append(
                f"S11 @ {self.target_freq_ghz:.3f} GHz = {features.s11_at_target_db:.2f} dB > target {self.s11_target_db:.2f} dB."
            )
        if worst_inband_db > -10.0:
            violations.append(
                f"Worst in-band S11 ({self.band_ghz[0]:.3f}-{self.band_ghz[1]:.3f} GHz) = {worst_inband_db:.2f} dB > -10.0 dB."
            )
        if mc_yield_pct < self.min_yield_pct:
            violations.append(
                f"Monte Carlo +/-{self.mc_tolerance_pct * 100:.0f}% yield = {mc_yield_pct:.1f}% < target {self.min_yield_pct:.1f}%."
            )

        return VerificationVerdict(
            node_id=self.node_id,
            fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
            passed=(len(violations) == 0),
            metrics={
                "s11_at_target_db": features.s11_at_target_db,
                "worst_inband_s11_db": round(worst_inband_db, 3),
                "min_s11_db": features.min_s11_db,
                "resonant_freq_ghz": features.resonant_freq_ghz,
                "freq_offset_mhz": features.freq_offset_mhz,
                "bw_10db_mhz": features.bw_10db_mhz,
                "mc_yield_pct": mc_yield_pct,
                "max_singular_value": res.max_singular_value or 0.0,
            },
            violations=violations,
            distilled_hint=features.topology_gradient_hint,
            raw_summary={
                "topology_id": candidate.topology_id,
                "snapped_components": candidate.snapped_components,
                "features": features.model_dump(),
            },
        )
