"""Mandatory Risk, Approximation, Compromise & Conditional Sign-Off Ledger.

Revokes any agent's right to freely declare "All checks passed, ready for fab!".
Every release must populate this contract explicitly — including all firmware,
assembly, and factory-calibration conditions required for PASS_WITH_CONDITIONS.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class SignoffStatus(str, Enum):
    PASS = "PASS"
    PASS_WITH_CONDITIONS = "PASS_WITH_CONDITIONS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"


class ModelApproximation(BaseModel):
    """Disclosure of any component or boundary modeled with an approximation."""

    target: str = Field(description="Component refdes, cable, or enclosure region.")
    approximation_used: str
    expected_error_bound: str
    mitigation_or_vna_plan: str


class FabMarginItem(BaseModel):
    """Physical feature closest to the target fab house's manufacturing limit."""

    feature_name: str
    actual_value: str
    fab_limit: str
    fab_tier: Literal["standard_quickturn", "precision_rf_hybrid"]
    margin_note: str


class HighTortuosityNet(BaseModel):
    """Most winding/tortuous net disclosed for human review."""

    net_name: str
    board_id: str
    layer: str
    tortuosity_ratio: float = Field(ge=1.0)
    corner_count: int = Field(ge=0)
    justification: str


class UnverifiedPhysicsDomain(BaseModel):
    """Physical domain intentionally disabled by the active capability profile."""

    domain: Literal["thermal", "acoustics", "optics_photonics", "mechanical_drop", "emc_radiated", "esd"]
    reason: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]


class OperatingConditionContract(BaseModel):
    """Mandatory runtime / firmware / assembly / calibration condition for PASS_WITH_CONDITIONS.

    Captures hard-won lessons where hardware sign-off is valid ONLY when paired with
    explicit firmware register settings, TIM pads, shielded FPCs, or factory calibration.
    """

    condition_id: str
    category: Literal["firmware_register", "duty_cycle_limit", "assembly_material", "factory_calibration", "power_adapter"]
    requirement: str
    verified_evidence: str
    consequence_if_violated: str


class PMAlignmentSignoff(BaseModel):
    """Technical-to-Product-Manager alignment record before TR4/DCP closure."""

    aligned: bool = False
    target_use_case_met: bool = False
    bom_cost_within_budget: bool = False
    supply_chain_verified: bool = False
    pm_notes: str = ""


class RiskCompromiseLedger(BaseModel):
    """Structured confession & conditional sign-off contract required at TR4/DCP."""

    project_id: str
    revision: str
    profile_name: str
    signoff_status: SignoffStatus
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    # Mandatory disclosures (agents cannot hide shortcuts)
    approximations: list[ModelApproximation] = Field(default_factory=list)
    closest_fab_margins: list[FabMarginItem] = Field(default_factory=list)
    highest_tortuosity_nets: list[HighTortuosityNet] = Field(default_factory=list)
    unverified_domains: list[UnverifiedPhysicsDomain] = Field(default_factory=list)
    operating_conditions: list[OperatingConditionContract] = Field(default_factory=list)

    # Mandatory sign-off cross-checks
    independent_critics_passed: list[str] = Field(default_factory=list)
    frozen_zones_verified_zero_diff: bool = False
    four_way_bom_parity_verified: bool = False
    pm_alignment: PMAlignmentSignoff = Field(default_factory=PMAlignmentSignoff)
    vna_back_annotation_baseline: str = ""

    @model_validator(mode="after")
    def _enforce_honesty_invariants(self) -> "RiskCompromiseLedger":
        if self.signoff_status == SignoffStatus.PASS_WITH_CONDITIONS and not self.operating_conditions:
            raise ValueError(
                "PASS_WITH_CONDITIONS requires at least one explicit OperatingConditionContract."
            )
        if self.signoff_status in (SignoffStatus.PASS, SignoffStatus.PASS_WITH_CONDITIONS):
            if not self.closest_fab_margins:
                raise ValueError(
                    "Cannot sign off without disclosing closest_fab_margins against the locked fab capability tier."
                )
            if not self.independent_critics_passed:
                raise ValueError(
                    "Cannot sign off without at least one independent critic/review gate recorded."
                )
            if not self.four_way_bom_parity_verified:
                raise ValueError(
                    "Cannot sign off without four_way_bom_parity_verified=True (SCH == BOM == POS == PCB)."
                )
            if not self.frozen_zones_verified_zero_diff:
                raise ValueError(
                    "Cannot sign off without frozen_zones_verified_zero_diff=True."
                )
            if not self.pm_alignment.aligned:
                raise ValueError(
                    "Cannot sign off without pm_alignment.aligned=True (product-manager sign-off required)."
                )
        return self
