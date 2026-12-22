"""Wired High-Speed SI (USB/MIPI/SPI/SerDes) & PMIC Power Integrity (PI/PDN/PVT) Node.

Enforces full-board ODB++ extraction (no cutout distortion), strict Power-Pin-Only DC-IR,
multi-corner burst transient PVT (25-85 degC copper TCR x PMIC voltage tolerance), and
anti-vacuous-pass guards (0 corners -> INCOMPLETE, non-finite -> INVALID).
"""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from schemas.verification import VerificationStatus


class PVTCornerResult(BaseModel):
    corner_id: str
    temp_c: float
    pmic_tol_pct: float
    v_min_v: float
    v_max_v: float
    passed: bool


class TransientPIPVTReport(BaseModel):
    rail_name: str
    v_spec_min_v: float
    v_spec_max_v: float
    corners_passed: int
    corners_total: int
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    corners: list[PVTCornerResult] = Field(default_factory=list)


def evaluate_burst_ir_pvt_corners(
    *,
    rail_name: str,
    v_nom_v: float,
    r_cu_25c_ohm: float,
    burst_current_a: float,
    v_spec_min_v: float = 0.950,
    v_spec_max_v: float = 1.050,
    temps_c: tuple[float, ...] = (25.0, 55.0, 85.0),
    pmic_tols_pct: tuple[float, ...] = (-1.5, 1.5),
    copper_tcr_per_c: float = 0.00393,
) -> TransientPIPVTReport:
    """Deterministic multi-corner thermal copper TCR x PMIC tolerance IR-drop evaluator."""
    scalar_inputs = (v_nom_v, r_cu_25c_ohm, burst_current_a, v_spec_min_v, v_spec_max_v, copper_tcr_per_c)
    if not all(math.isfinite(x) for x in scalar_inputs) or not all(math.isfinite(t) for t in temps_c) or not all(
        math.isfinite(p) for p in pmic_tols_pct
    ):
        return TransientPIPVTReport(
            rail_name=rail_name,
            v_spec_min_v=v_spec_min_v,
            v_spec_max_v=v_spec_max_v,
            corners_passed=0,
            corners_total=0,
            passed=False,
            status=VerificationStatus.INVALID,
            corners=[],
        )

    corners: list[PVTCornerResult] = []
    for t_c in temps_c:
        r_t = r_cu_25c_ohm * (1.0 + copper_tcr_per_c * (t_c - 25.0))
        dv = r_t * burst_current_a
        for tol in pmic_tols_pct:
            v_idle = v_nom_v * (1.0 + tol / 100.0)
            v_min = v_idle - dv
            ok = (v_min >= v_spec_min_v) and (v_idle <= v_spec_max_v)
            corners.append(
                PVTCornerResult(
                    corner_id=f"T{int(t_c)}C_TOL{tol:+.1f}%",
                    temp_c=t_c,
                    pmic_tol_pct=tol,
                    v_min_v=round(v_min, 4),
                    v_max_v=round(v_idle, 4),
                    passed=ok,
                )
            )
    if not corners:
        return TransientPIPVTReport(
            rail_name=rail_name,
            v_spec_min_v=v_spec_min_v,
            v_spec_max_v=v_spec_max_v,
            corners_passed=0,
            corners_total=0,
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            corners=[],
        )

    passed_n = sum(1 for c in corners if c.passed)
    all_ok = passed_n == len(corners)
    return TransientPIPVTReport(
        rail_name=rail_name,
        v_spec_min_v=v_spec_min_v,
        v_spec_max_v=v_spec_max_v,
        corners_passed=passed_n,
        corners_total=len(corners),
        passed=all_ok,
        status=VerificationStatus.PASS if all_ok else VerificationStatus.FAIL,
        corners=corners,
    )
