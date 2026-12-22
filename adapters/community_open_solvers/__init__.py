"""Community open-source solver extension slots (zero commercial EDA dependencies)."""

from adapters.community_open_solvers.interfaces import (
    ElmerFEMMagneticsAdapter,
    KiCadODBRoundTripAdapter,
    NgspicePowerEMIAdapter,
    OpenEMSFdtdAdapter,
    OpenFOAMThermalAdapter,
    PalaceFemAdapter,
)

__all__ = [
    "ElmerFEMMagneticsAdapter",
    "KiCadODBRoundTripAdapter",
    "NgspicePowerEMIAdapter",
    "OpenEMSFdtdAdapter",
    "OpenFOAMThermalAdapter",
    "PalaceFemAdapter",
]
