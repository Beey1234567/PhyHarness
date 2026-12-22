"""Pure-Python Reference RF S-Parameter & Matching Solver (Zero Commercial License Required).

Works out-of-the-box with pure NumPy using exact 2-port ABCD cascade matrices, and
automatically detects optional `scikit-rf` when installed. Enables cloning PhyHarness
and running the full Blackboard + Pathology + T-O-V + 4-Tier Backtracking closed loop
in under 10 seconds locally or in GitHub Actions CI.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from adapters.base import AdapterHealth, SimulationRequest, SimulationResult, SolverAdapter
from schemas.hardware_ir import FidelityLevel
from schemas.verification import VerificationStatus

try:  # Optional acceleration / Touchstone interop
    import skrf  # type: ignore

    HAS_SKRF = True
except Exception:  # pragma: no cover
    skrf = None
    HAS_SKRF = False


# Standard commercial E24 preferred values (1.0 .. 9.1, plus 10.0 decade rollover)
E24_MANTISSAS = np.array(
    [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1]
)
_E24_WITH_ROLLOVER = np.append(E24_MANTISSAS, 10.0)


def snap_to_e24(value: float) -> float:
    """Snap a continuous component value (pF or nH) to the nearest real E24 commercial value."""
    if value <= 0 or not math.isfinite(value):
        raise ValueError("Component value must be finite and positive.")
    exp = math.floor(math.log10(value))
    mantissa = value / (10.0**exp)
    idx = int(np.argmin(np.abs(_E24_WITH_ROLLOVER - mantissa)))
    return float(round(_E24_WITH_ROLLOVER[idx] * (10.0**exp), 6))


def _abcd_series(z: np.ndarray) -> np.ndarray:
    n = len(z)
    m = np.zeros((n, 2, 2), dtype=np.complex128)
    m[:, 0, 0] = 1.0
    m[:, 0, 1] = z
    m[:, 1, 1] = 1.0
    return m


def _abcd_shunt(y: np.ndarray) -> np.ndarray:
    n = len(y)
    m = np.zeros((n, 2, 2), dtype=np.complex128)
    m[:, 0, 0] = 1.0
    m[:, 1, 0] = y
    m[:, 1, 1] = 1.0
    return m


def _abcd_tline(freq_hz: np.ndarray, z_line: float, length_mm: float, er_eff: float = 2.6, alpha_db_per_cm: float = 0.15) -> np.ndarray:
    c0 = 2.99792458e8
    beta = 2.0 * np.pi * freq_hz * np.sqrt(er_eff) / c0
    alpha = (alpha_db_per_cm * 100.0) / 8.685889638  # Np/m
    gamma = alpha + 1j * beta
    length_m = length_mm * 1e-3
    gl = gamma * length_m
    cosh_gl = np.cosh(gl)
    sinh_gl = np.sinh(gl)
    m = np.zeros((len(freq_hz), 2, 2), dtype=np.complex128)
    m[:, 0, 0] = cosh_gl
    m[:, 0, 1] = z_line * sinh_gl
    m[:, 1, 0] = sinh_gl / z_line
    m[:, 1, 1] = cosh_gl
    return m


def _abcd_to_s(abcd: np.ndarray, z0: float = 50.0) -> np.ndarray:
    a = abcd[:, 0, 0]
    b = abcd[:, 0, 1]
    c = abcd[:, 1, 0]
    d = abcd[:, 1, 1]
    denom = a + b / z0 + c * z0 + d
    s = np.zeros_like(abcd)
    s[:, 0, 0] = (a + b / z0 - c * z0 - d) / denom
    s[:, 0, 1] = 2.0 * (a * d - b * c) / denom
    s[:, 1, 0] = 2.0 / denom
    s[:, 1, 1] = (-a + b / z0 - c * z0 + d) / denom
    return s


def detuned_enclosure_antenna_z(
    freq_ghz: np.ndarray,
    f_res_ghz: float = 2.18,
    r_rad_ohm: float = 28.0,
    q_loaded: float = 9.5,
    parasitic_c_pf: float = 0.65,
) -> np.ndarray:
    """Physically grounded RLC + enclosure capacitive loading model for a detuned PCB antenna.

    Default models a 2.44 GHz BLE antenna shifted down to ~2.18 GHz by plastic enclosure + battery proximity.
    """
    f_hz = freq_ghz * 1e9
    f0_hz = f_res_ghz * 1e9
    w = np.maximum(2.0 * np.pi * f_hz, 2.0 * np.pi * 1.0)
    w0 = 2.0 * np.pi * f0_hz
    l_ant = q_loaded * r_rad_ohm / w0
    c_ant = 1.0 / (w0 * w0 * l_ant)
    z_rlc = r_rad_ohm + 1j * (w * l_ant - 1.0 / (w * c_ant))
    y_total = 1.0 / z_rlc + 1j * w * (parasitic_c_pf * 1e-12)
    return 1.0 / y_total


class RefPythonRFAdapter(SolverAdapter):
    """Reference zero-license Python S-parameter & matching-network solver."""

    adapter_name = "ref_python_skrf"
    supported_fidelities = {
        FidelityLevel.L1_CALIBRATED_SCHEMATIC,
        FidelityLevel.L2_MOM_COARSE_EM,
    }
    supported_analyses = {"rf_matching_sp", "rf_2port_sp"}
    supported_dimensions = {"2D_circuit"}
    supported_input_formats = {"hardware_ir", "lumped_abcd"}

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        backend = f"scikit-rf {skrf.__version__}" if HAS_SKRF else f"pure-numpy {np.__version__}"
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=True,
            version=backend,
            license_mode="MIT-open-reference",
            endpoint_or_path="in-process:python",
            notes="Zero-compilation reference solver for CI & rapid harness verification.",
        )

    @staticmethod
    def _element_abcd(elem: dict[str, Any], freq_hz: np.ndarray) -> np.ndarray:
        # Clamp 0 Hz DC point to 1 Hz to avoid division-by-zero singularity while preserving causal DC limits
        w = np.maximum(2.0 * np.pi * freq_hz, 2.0 * np.pi * 1.0)
        kind = elem["kind"]
        q_factor = max(float(elem.get("q_factor", 65.0)), 5.0)
        c_par_f = float(elem.get("c_par_pf", 0.0)) * 1e-12
        esl_h = float(elem.get("esl_nh", 0.0)) * 1e-9
        if kind in ("series_L", "shunt_L"):
            l_h = float(elem["value_nh"]) * 1e-9
            r_s = w * l_h / q_factor
            z_rl = r_s + 1j * w * l_h
            z_ind = (1.0 / ((1.0 / z_rl) + 1j * w * c_par_f)) if c_par_f > 0 else z_rl
            return _abcd_series(z_ind) if kind == "series_L" else _abcd_shunt(1.0 / z_ind)
        if kind in ("series_C", "shunt_C"):
            c_f = max(float(elem["value_pf"]), 0.02) * 1e-12
            if "esr_ohm" in elem and float(elem["esr_ohm"]) > 0.0:
                esr = np.full_like(w, float(elem["esr_ohm"]), dtype=float)
            else:
                # Per-frequency ESR (100% independent of requested sweep span!)
                esr = 1.0 / (w * c_f * q_factor)
            z_cap = esr + 1j * (w * esl_h - 1.0 / (w * c_f))
            return _abcd_series(z_cap) if kind == "series_C" else _abcd_shunt(1.0 / z_cap)
        if kind == "tline":
            return _abcd_tline(
                freq_hz,
                z_line=float(elem.get("z0_ohm", 50.0)),
                length_mm=float(elem.get("length_mm", 5.0)),
                er_eff=float(elem.get("er_eff", 2.6)),
                alpha_db_per_cm=float(elem.get("alpha_db_per_cm", 0.15)),
            )
        raise ValueError(f"Unsupported matching element kind: {kind}")

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        cap_err = self.validate_request(request)
        if cap_err is not None:
            return SimulationResult(
                request_id=request.request_id,
                adapter_name=self.adapter_name,
                fidelity=request.fidelity,
                analysis_type=request.analysis_type,
                success=False,
                status=VerificationStatus.BLOCKED,
                error_message=cap_err,
            )

        freqs_ghz = np.array(
            request.freq_ghz if request.freq_ghz else np.linspace(2.0, 2.8, 161),
            dtype=float,
        )
        freq_hz = freqs_ghz * 1e9
        z0 = float(request.parameters.get("z0_ohm", 50.0))
        target_f_ghz = float(request.parameters.get("target_freq_ghz", 2.44))
        elements: list[dict[str, Any]] = request.parameters.get("elements", [])

        # Build cascaded 2-port ABCD matrix
        abcd = np.zeros((len(freq_hz), 2, 2), dtype=np.complex128)
        abcd[:, 0, 0] = 1.0
        abcd[:, 1, 1] = 1.0
        for elem in elements:
            abcd = np.matmul(abcd, self._element_abcd(elem, freq_hz))

        s_2p = _abcd_to_s(abcd, z0=z0)

        # Compute passivity & reciprocity on the 2-port matching network itself
        max_sv = float(max(np.linalg.svd(s_2p[k], compute_uv=False)[0] for k in range(len(freq_hz))))
        max_rec = float(np.max(np.abs(s_2p[:, 0, 1] - s_2p[:, 1, 0])))

        # Terminate port 2 with realistic complex load impedance Z_L(f)
        load_cfg = request.parameters.get("load_model", {})
        if load_cfg.get("kind") == "detuned_enclosure_antenna":
            z_load = detuned_enclosure_antenna_z(
                freqs_ghz,
                f_res_ghz=float(load_cfg.get("f_res_ghz", 2.18)),
                r_rad_ohm=float(load_cfg.get("r_rad_ohm", 28.0)),
                q_loaded=float(load_cfg.get("q_loaded", 9.5)),
                parasitic_c_pf=float(load_cfg.get("parasitic_c_pf", 0.65)),
            )
        else:
            r_l = float(load_cfg.get("r_ohm", 50.0))
            x_l = float(load_cfg.get("x_ohm", 0.0))
            z_load = np.full(len(freq_hz), complex(r_l, x_l), dtype=np.complex128)

        gamma_load = (z_load - z0) / (z_load + z0)
        gamma_in = s_2p[:, 0, 0] + (s_2p[:, 0, 1] * s_2p[:, 1, 0] * gamma_load) / (
            1.0 - s_2p[:, 1, 1] * gamma_load
        )
        s11_db = 20.0 * np.log10(np.maximum(np.abs(gamma_in), 1e-12))

        target_idx = int(np.argmin(np.abs(freqs_ghz - target_f_ghz)))
        min_idx = int(np.argmin(s11_db))
        bw_mask = s11_db <= -10.0
        bw_10db_mhz = float((freqs_ghz[bw_mask][-1] - freqs_ghz[bw_mask][0]) * 1e3) if np.any(bw_mask) else 0.0

        # True transducer power gain G_T = P_delivered_to_ZL / P_available_from_Z0
        # For passive 2-port terminated in gamma_load:
        # G_T = |S21|^2 * (1 - |gamma_load|^2) / |1 - S22 * gamma_load|^2
        s21_t = s_2p[target_idx, 1, 0]
        s22_t = s_2p[target_idx, 1, 1]
        gl_t = gamma_load[target_idx]
        gt_linear = (abs(s21_t) ** 2) * max(0.0, 1.0 - abs(gl_t) ** 2) / max(abs(1.0 - s22_t * gl_t) ** 2, 1e-15)
        transducer_loss_db = float(-10.0 * np.log10(max(gt_linear, 1e-15)))
        mismatch_factor = max(1e-15, 1.0 - abs(gamma_in[target_idx]) ** 2)
        dissipative_loss_db = max(0.0, float(-10.0 * np.log10(max(gt_linear / mismatch_factor, 1e-15))))

        res = SimulationResult(
            request_id=request.request_id,
            adapter_name=self.adapter_name,
            fidelity=request.fidelity,
            analysis_type=request.analysis_type,
            success=True,
            status=VerificationStatus.PASS,
            freq_ghz=[round(float(f), 6) for f in freqs_ghz],
            s11_complex=[(float(g.real), float(g.imag)) for g in gamma_in],
            s21_complex=[(float(s.real), float(s.imag)) for s in s_2p[:, 1, 0]],
            metrics={
                "s11_at_target_db": round(float(s11_db[target_idx]), 3),
                "min_s11_db": round(float(s11_db[min_idx]), 3),
                "resonant_freq_ghz": round(float(freqs_ghz[min_idx]), 4),
                "freq_offset_mhz": round(float((freqs_ghz[min_idx] - target_f_ghz) * 1e3), 2),
                "bw_10db_mhz": round(bw_10db_mhz, 2),
                "transducer_loss_db": round(transducer_loss_db, 3),
                "dissipative_loss_db": round(dissipative_loss_db, 3),
                "s21_50ohm_db": round(float(-20.0 * np.log10(max(abs(s21_t), 1e-12))), 3),
            },
            max_singular_value=round(max_sv, 6),
            max_reciprocity_error=round(max_rec, 9),
        )
        return self.validate_result(request, res)
