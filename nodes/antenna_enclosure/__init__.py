"""Planar Antenna / mmWave Array & Enclosure-Loaded EM Convergence Swimlane.

Iron law enforced via IPDScheduler.select_starting_fidelity():
- Planar antennas, MIMO arrays, and radome-loaded structures ALWAYS skip L1 equivalent
  circuits and enter at L2 (2.5D MoM / coarse FEM), escalating to L3 full-3D radome sign-off.
"""

from schemas.hardware_ir import EMRFPort, FidelityLevel


def recommended_antenna_solver_route(port: EMRFPort) -> dict[str, str]:
    if port.structure_kind == "planar_antenna_array":
        return {
            "starting_fidelity": FidelityLevel.L2_MOM_COARSE_EM.value,
            "recommended_engine": "planar_mom_gen2_mdo_or_fem",
            "signoff_fidelity": FidelityLevel.L3_FULL_3D_SIGN_OFF.value,
            "rule": "Skip L1; verify passivity, reciprocity, 20/25 cpw mesh convergence & 3D far-field power balance.",
        }
    return {
        "starting_fidelity": FidelityLevel.L2_MOM_COARSE_EM.value,
        "recommended_engine": "full_3d_fem_or_gpu_fdtd",
        "signoff_fidelity": FidelityLevel.L3_FULL_3D_SIGN_OFF.value,
        "rule": "Use full-board ODB++ + enclosure/battery STEP cutout; enable Huray copper roughness at >=24 GHz.",
    }
