"""Community Open-Source Solver Adapter Interfaces (100% Vendor-Neutral Open Stack).

Provides standardized `SolverAdapter` contracts for open-source multi-physics backends:
  - openEMS (GPL-3.0)       : 3D FDTD planar/enclosure EM & S-parameter extraction
  - Palace (Apache-2.0)     : 3D FEM full-wave EM & electrostatic capacitance extraction
  - ElmerFEM / FEMM (GPL)   : 2D/3D eddy-current magnetics, core loss & winding proximity
  - ngspice / Xyce (BSD/GPL): Circuit transient, S-parameter convolution & CISPR 32 EMI FFT
  - OpenFOAM (GPL-3.0)      : 3D conjugate heat transfer (chtMultiRegionFoam) + DO radiation CFD
  - KiCad CLI (GPL-3.0)     : Schematic/PCB ERC, DRC, BOM/CPL parity & ODB++/IPC-2581 export
"""

from __future__ import annotations

import shutil
from adapters.base import (
    AdapterHealth,
    SimulationRequest,
    SimulationResult,
    SolverAdapter,
    SolverCapabilities,
)
from schemas.hardware_ir import FidelityLevel


class OpenEMSFdtdAdapter(SolverAdapter):
    """Community plugin slot for openEMS FDTD 3D electromagnetic solver."""

    adapter_name = "community_openems_fdtd"
    supported_fidelities = {FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"mom_planar_antenna", "3d_fem_radome", "pe_smps_em", "pe_conducted_emi"},
            supports_passivity_report=True,
            supports_reciprocity_report=True,
            supports_mesh_convergence=True,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("openEMS") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="GPL-3.0",
            notes="Community openEMS FDTD + CSXCAD adapter slot (0 Hz DC + broadband S-parameters).",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind local python-openEMS + CSXCAD execution to run L2/L3 FDTD solves.")


class PalaceFemAdapter(SolverAdapter):
    """Community plugin slot for Palace open-source 3D FEM electromagnetic solver."""

    adapter_name = "community_palace_fem"
    supported_fidelities = {FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"3d_fem_radome", "pe_smps_em", "pe_conducted_emi", "3d_electrostatic"},
            supports_passivity_report=True,
            supports_reciprocity_report=True,
            supports_mesh_convergence=True,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("palace") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="Apache-2.0",
            notes="Community Palace MPI FEM + Gmsh mesh pipeline adapter slot.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind Palace JSON config + Gmsh execution to run 3D FEM solves.")


class ElmerFEMMagneticsAdapter(SolverAdapter):
    """Open-source 2D/3D eddy-current magnetics & electrostatics adapter slot (ElmerFEM / FEMM)."""

    adapter_name = "community_elmerfem_magnetics"
    supported_fidelities = {FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"magnetics_2d_proximity", "magnetics_3d_eddy", "electrostatic_cps"},
            supports_passivity_report=False,
            supports_reciprocity_report=False,
            supports_mesh_convergence=True,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("ElmerSolver") is not None or shutil.which("femm") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="GPL-2.0",
            notes="Open-source ElmerFEM / FEMM slot for planar transformer L_m/L_lk/B_peak/R_ac/C_ps.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind ElmerSolver (sif + Gmsh) or pyFEMM execution for 2D/3D magnetics.")


class NgspicePowerEMIAdapter(SolverAdapter):
    """Open-source circuit transient, S-parameter convolution & CISPR 32 EMI adapter slot (ngspice / Xyce)."""

    adapter_name = "community_ngspice_power_emi"
    supported_fidelities = {FidelityLevel.L1_CALIBRATED_SCHEMATIC, FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"pe_transient_cosim", "pe_closedloop_loadstep", "pe_conducted_emi", "pe_cascaded_system"},
            supports_passivity_report=False,
            supports_reciprocity_report=False,
            supports_mesh_convergence=False,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("ngspice") is not None or shutil.which("Xyce") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="BSD-3-Clause / GPL-3.0",
            notes="Open-source ngspice / Xyce slot for switching transients, closed-loop step, and dual-LISN FFT.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind ngspice/Xyce netlist execution + CISPR 32 Class B FFT post-processor.")


class OpenFOAMThermalAdapter(SolverAdapter):
    """Open-source 3D conjugate heat transfer + discrete-ordinates radiation CFD slot (OpenFOAM)."""

    adapter_name = "community_openfoam_thermal_cfd"
    supported_fidelities = {FidelityLevel.L2_MOM_COARSE_EM, FidelityLevel.L3_FULL_3D_SIGN_OFF}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"thermal_3d_cfd", "electro_thermal_coupled"},
            supports_passivity_report=False,
            supports_reciprocity_report=False,
            supports_mesh_convergence=True,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("chtMultiRegionFoam") is not None or shutil.which("foamRun") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="GPL-3.0",
            notes="Open-source OpenFOAM chtMultiRegionFoam + fvDOM radiation CFD slot for potted enclosures.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind OpenFOAM chtMultiRegionFoam case builder & residual monitor.")


class KiCadODBRoundTripAdapter(SolverAdapter):
    """Open-source KiCad CLI production ERC/DRC/ODB++ export adapter slot."""

    adapter_name = "community_kicad_odb_cli"
    supported_fidelities = {FidelityLevel.L1_CALIBRATED_SCHEMATIC, FidelityLevel.L2_MOM_COARSE_EM}

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            adapter_name=self.adapter_name,
            supported_fidelities=set(self.supported_fidelities),
            supported_analyses={"kicad_erc_drc_parity", "kicad_odb_export"},
            supports_passivity_report=False,
            supports_reciprocity_report=False,
            supports_mesh_convergence=False,
        )

    def health_check(self, public_sanitized: bool = True) -> AdapterHealth:
        found = shutil.which("kicad-cli") is not None
        return AdapterHealth(
            adapter_name=self.adapter_name,
            ready=found,
            version="slot-v0.3",
            license_mode="GPL-3.0",
            notes="Open-source KiCad CLI slot for 0-ERC/0-DRC/0-Parity enforcement and ODB++/IPC-2581 fab export.",
        )

    def run_simulation(self, request: SimulationRequest) -> SimulationResult:
        raise NotImplementedError("Bind kicad-cli sch erc / pcb drc / pcb export odb commands.")
