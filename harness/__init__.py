"""Core state-machine & Layered Contract Graph (LCG) engine for PhyHarness."""

from harness.backtracking_router import (
    BacktrackAction,
    BacktrackLevel,
    BacktrackingRouter,
    FailureContext,
)
from harness.blackboard import (
    FrozenZoneViolationError,
    SurfacePermissionError,
    TypedPhysicalBlackboard,
)
from harness.constitution import ConstitutionalArbiter
from harness.ipd_scheduler import IPDGate, IPDScheduler, LaneRegistration
from harness.lcg_layers import (
    CalibrationScopeViolationError,
    ContractBoundViolationError,
    FieldBound,
    LayerTier,
    LCGLayerStack,
    OpinionLayer,
    SacredLayerViolationError,
)
from harness.mvcc_merkle_dag import (
    BranchHeadState,
    MergeConflictError,
    MerkleEvalRecord,
    MerkleNodeSubscription,
    MVCCCommit,
    MVCCWorkspace,
    SpatialHaloMerkleCache,
)
from harness.smt_contracts import (
    AssumeGuaranteeContractEngine,
    ContractCheckReport,
    DesignVariable,
    FeasibilityStatus,
    FormalContract,
    HAS_Z3,
    build_enclosure_thermal_radiation_engine,
    build_isolated_converter_derating_engine,
    build_magnetic_saturation_engine,
    build_ohmic_ir_drop_necessary_contract,
    chu_harrington_efficiency_ceiling,
)
from harness.tov_node_base import (
    OptimizationResult,
    TOVNodeBase,
    TopologyProposal,
    VerificationVerdict,
)

__all__ = [
    "AssumeGuaranteeContractEngine",
    "BacktrackAction",
    "BacktrackLevel",
    "BacktrackingRouter",
    "BranchHeadState",
    "CalibrationScopeViolationError",
    "ConstitutionalArbiter",
    "ContractBoundViolationError",
    "ContractCheckReport",
    "DesignVariable",
    "FailureContext",
    "FeasibilityStatus",
    "FieldBound",
    "FormalContract",
    "FrozenZoneViolationError",
    "HAS_Z3",
    "IPDGate",
    "IPDScheduler",
    "LCGLayerStack",
    "LaneRegistration",
    "LayerTier",
    "MVCCCommit",
    "MVCCWorkspace",
    "MergeConflictError",
    "MerkleEvalRecord",
    "MerkleNodeSubscription",
    "OpinionLayer",
    "OptimizationResult",
    "SacredLayerViolationError",
    "SpatialHaloMerkleCache",
    "SurfacePermissionError",
    "TOVNodeBase",
    "TopologyProposal",
    "TypedPhysicalBlackboard",
    "VerificationVerdict",
    "build_enclosure_thermal_radiation_engine",
    "build_isolated_converter_derating_engine",
    "build_magnetic_saturation_engine",
    "build_ohmic_ir_drop_necessary_contract",
    "chu_harrington_efficiency_ceiling",
]
