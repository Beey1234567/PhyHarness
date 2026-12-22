"""RF Physical Feature Distiller.

Compresses raw multi-hundred-point complex S-parameter sweeps into compact physical
observables (resonant frequency shift, loaded Q, capacitive/inductive impedance quadrant,
and actionable matching topology gradient) so expert LLMs never drown in raw Touchstone tables.
"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel

from adapters.base import SimulationResult


class DistilledRFFeatures(BaseModel):
    target_freq_ghz: float
    resonant_freq_ghz: float
    freq_offset_mhz: float
    s11_at_target_db: float
    min_s11_db: float
    bw_10db_mhz: float
    z_at_target_real_ohm: float
    z_at_target_imag_ohm: float
    reactance_regime: str
    estimated_loaded_q: float | None
    topology_gradient_hint: str


def distill_rf_s11_features(
    result: SimulationResult,
    target_freq_ghz: float,
    z0_ohm: float = 50.0,
) -> DistilledRFFeatures:
    """Distill a SimulationResult S11 sweep into physics-grounded matching gradients."""
    freqs = np.array(result.freq_ghz, dtype=float)
    gamma = np.array([complex(r, im) for r, im in result.s11_complex], dtype=np.complex128)
    s11_db = 20.0 * np.log10(np.maximum(np.abs(gamma), 1e-12))

    idx_t = int(np.argmin(np.abs(freqs - target_freq_ghz)))
    idx_min = int(np.argmin(s11_db))

    g_t = gamma[idx_t]
    denom = 1.0 - g_t
    z_t = z0_ohm * (1.0 + g_t) / (denom if abs(denom) > 1e-9 else 1e-9)

    f_res = float(freqs[idx_min])
    df_mhz = (f_res - target_freq_ghz) * 1e3

    bw_mask = s11_db <= -10.0
    bw_10db_mhz = float((freqs[bw_mask][-1] - freqs[bw_mask][0]) * 1e3) if np.any(bw_mask) else 0.0

    # Estimate loaded Q from -3 dB return-loss skirt if well-formed
    half_power_mask = s11_db <= (s11_db[idx_min] + 3.0)
    loaded_q: float | None = None
    if np.count_nonzero(half_power_mask) >= 2:
        bw_3db_ghz = float(freqs[half_power_mask][-1] - freqs[half_power_mask][0])
        if bw_3db_ghz > 1e-6:
            loaded_q = round(f_res / bw_3db_ghz, 2)

    if z_t.imag < -3.0:
        regime = "CAPACITIVE"
        hint = (
            f"Impedance at {target_freq_ghz:.3f} GHz is capacitive (Z={z_t.real:.1f}{z_t.imag:+.1f}j Ω, "
            f"f_res shifted {df_mhz:+.1f} MHz). Add series inductance or shunt inductance to cancel capacitive enclosure loading."
        )
    elif z_t.imag > 3.0:
        regime = "INDUCTIVE"
        hint = (
            f"Impedance at {target_freq_ghz:.3f} GHz is inductive (Z={z_t.real:.1f}{z_t.imag:+.1f}j Ω, "
            f"f_res shifted {df_mhz:+.1f} MHz). Add series capacitance or shunt capacitance to pull resonance down."
        )
    else:
        regime = "NEAR_RESONANT"
        if z_t.real < z0_ohm * 0.75:
            hint = f"Near-resonant but low resistance (R={z_t.real:.1f} Ω < 50 Ω); apply step-up L/Pi impedance transformer."
        elif z_t.real > z0_ohm * 1.35:
            hint = f"Near-resonant but high resistance (R={z_t.real:.1f} Ω > 50 Ω); apply step-down L/Pi impedance transformer."
        else:
            hint = f"Well-centered near 50 Ω (Z={z_t.real:.1f}{z_t.imag:+.1f}j Ω); fine-tune E24 tolerances."

    return DistilledRFFeatures(
        target_freq_ghz=target_freq_ghz,
        resonant_freq_ghz=round(f_res, 4),
        freq_offset_mhz=round(df_mhz, 2),
        s11_at_target_db=round(float(s11_db[idx_t]), 3),
        min_s11_db=round(float(s11_db[idx_min]), 3),
        bw_10db_mhz=round(bw_10db_mhz, 2),
        z_at_target_real_ohm=round(float(z_t.real), 2),
        z_at_target_imag_ohm=round(float(z_t.imag), 2),
        reactance_regime=regime,
        estimated_loaded_q=loaded_q,
        topology_gradient_hint=hint,
    )
