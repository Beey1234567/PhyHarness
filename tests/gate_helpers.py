"""Passing gate evidence for tests that exercise the scheduler rather than the hooks."""

from pydantic import BaseModel

from harness.ipd_scheduler import GateAttestation
from hooks.g0_datasheet_provenance import ForensicAuditReport
from hooks.g0_fab_capability_lock import FabCapabilityReport
from nodes.erc_semantic.node import SemanticERCReport


def passing_evidence(check_name: str) -> BaseModel:
    if check_name == "datasheet_forensic_lock":
        return ForensicAuditReport(passed=True, components_audited=1)
    if check_name == "fab_capability_lock":
        return FabCapabilityReport(passed=True, locked_tier="standard_quickturn")
    if check_name == "semantic_erc_passed":
        return SemanticERCReport(passed=True, nets_audited=1)
    return GateAttestation(attested_by="unit test", evidence_ref="tests/gate_helpers.py")
