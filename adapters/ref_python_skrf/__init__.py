"""Pure-Python reference RF solver adapter."""

from adapters.ref_python_skrf.solver import (
    E24_MANTISSAS,
    HAS_SKRF,
    RefPythonRFAdapter,
    detuned_enclosure_antenna_z,
    snap_to_e24,
)

__all__ = [
    "E24_MANTISSAS",
    "HAS_SKRF",
    "RefPythonRFAdapter",
    "detuned_enclosure_antenna_z",
    "snap_to_e24",
]
