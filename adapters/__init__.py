"""Solver-agnostic adapter package for PhyHarness."""

from adapters.base import (
    AdapterHealth,
    SimulationRequest,
    SimulationResult,
    SolverAdapter,
    SolverCapabilities,
)

__all__ = [
    "AdapterHealth",
    "SimulationRequest",
    "SimulationResult",
    "SolverAdapter",
    "SolverCapabilities",
]
