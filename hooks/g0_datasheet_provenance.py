"""G0 Primary-Source Datasheet & Footprint Forensic Lock.

Hard-vetoes layout generation unless every physical component passes primary-source checks:
1. Official datasheet PDF SHA-256 hash, document ID, and page reference attached
2. Dual-modal (table + mechanical drawing) verification & Pin-1 polarity confirmation
3. BGA full grid minus depopulation matches exact pin_count (kills fabricated sparse BGAs)
4. Asymmetric QFN/HotRod side pin counts match exact pin_count (kills symmetric QFN fakes)
5. Exposed pad (EPAD) thermal via presence on power/RF packages
6. Factory OTP pin-mode verification (prevents open-drain/rail short circuits)
7. Real orderable MPN (blocks wildcards/family-only placeholders) & zero '?' refdes
8. Printed PCB structures (antennas/fiducials/test pads) strictly exclude_from_bom=True
9. Optional 4-way SCH == BOM == POS == PCB parity audit
"""

from __future__ import annotations

import re
from typing import Iterable

from pydantic import BaseModel, Field

from schemas.hardware_ir import ComponentSpec, HardwareIR
from schemas.verification import VerificationStatus

INVALID_MPN_PATTERNS = (
    re.compile(r"\*"),
    re.compile(r"^\s*$"),
    re.compile(r"^(TBD|TODO|GENERIC|UNKNOWN|DUMMY|N/?A)$", re.IGNORECASE),
)

SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")


class ForensicViolation(BaseModel):
    refdes: str
    rule_id: str
    severity: str = "P0_BLOCK"
    message: str


class ForensicAuditReport(BaseModel):
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    components_audited: int
    violations: list[ForensicViolation] = Field(default_factory=list)


def _is_valid_mpn(mpn: str) -> bool:
    for pat in INVALID_MPN_PATTERNS:
        if pat.search(mpn.strip()):
            return False
    return len(mpn.strip()) >= 4


def _audit_single_component(comp: ComponentSpec) -> list[ForensicViolation]:
    v: list[ForensicViolation] = []

    if "?" in comp.refdes or not comp.refdes.strip():
        v.append(
            ForensicViolation(
                refdes=comp.refdes or "<EMPTY>",
                rule_id="G0-REFDES-UNANNOTATED",
                message=f"Unannotated or invalid refdes '{comp.refdes}' is forbidden.",
            )
        )

    # Rule 5 (Physical Authenticity): printed PCB structures must NEVER enter BOM as SMD parts
    if comp.is_printed_structure:
        if not comp.exclude_from_bom:
            v.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-PRINTED-IN-BOM",
                    message=f"Printed PCB structure '{comp.refdes}' must set exclude_from_bom=True.",
                )
            )
        if comp.em_role != "Layout":
            v.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-PRINTED-WRONG-ROLE",
                    message=f"Printed PCB structure '{comp.refdes}' must be assigned em_role='Layout', not '{comp.em_role}'.",
                )
            )
        return v

    # Real orderable MPN check
    if not _is_valid_mpn(comp.mpn):
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-MPN-FABRICATED",
                message=f"MPN '{comp.mpn}' appears placeholder/wildcard/family-only; exact orderable MPN required.",
            )
        )

    # Datasheet PDF provenance lock
    if not comp.datasheet_doc_id or not comp.datasheet_pdf_sha256 or not SHA256_RE.match(comp.datasheet_pdf_sha256):
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-DATASHEET-HASH-MISSING",
                message=f"Missing official datasheet doc_id or valid 64-hex SHA-256 hash for '{comp.refdes}' ({comp.mpn}).",
            )
        )
    if not comp.datasheet_page_refs:
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-DATASHEET-PAGE-MISSING",
                message=f"Missing datasheet page references for land-pattern / pinout audit on '{comp.refdes}'.",
            )
        )
    if not comp.dual_modal_verified or not comp.pin1_polarity_verified:
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-DUAL-MODAL-UNVERIFIED",
                message=f"Dual-modal pinout/land-pattern or Pin-1 polarity not verified for '{comp.refdes}'.",
            )
        )
    if not comp.otp_verified:
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-OTP-UNVERIFIED",
                message=f"Factory OTP default pin modes not verified against TRM/datasheet for '{comp.refdes}'.",
            )
        )

    # Package-specific forensic geometry checks (battle scars from BGA/HotRod audits)
    if comp.package_family == "BGA":
        if comp.bga_grid_shape is None:
            v.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-BGA-GRID-MISSING",
                    message=f"BGA '{comp.refdes}' must declare exact bga_grid_shape (rows, cols) and depopulation count.",
                )
            )
        else:
            expected_balls = comp.bga_grid_shape[0] * comp.bga_grid_shape[1] - comp.bga_depopulation_count
            if expected_balls != comp.pin_count:
                v.append(
                    ForensicViolation(
                        refdes=comp.refdes,
                        rule_id="G0-BGA-BALL-MISMATCH",
                        message=(
                            f"BGA '{comp.refdes}' pin_count={comp.pin_count} != "
                            f"{comp.bga_grid_shape[0]}x{comp.bga_grid_shape[1]} - {comp.bga_depopulation_count} ({expected_balls})."
                        ),
                    )
                )

    if comp.package_family == "HotRod_QFN":
        if comp.asymmetric_side_pin_counts is None:
            v.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-HOTROD-SIDES-MISSING",
                    message=f"HotRod QFN '{comp.refdes}' must declare exact asymmetric_side_pin_counts (e.g. 8/5/8/5).",
                )
            )
        elif sum(comp.asymmetric_side_pin_counts) != comp.pin_count:
            v.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-HOTROD-PIN-MISMATCH",
                    message=(
                        f"HotRod QFN '{comp.refdes}' side sum {sum(comp.asymmetric_side_pin_counts)} "
                        f"!= pin_count {comp.pin_count}."
                    ),
                )
            )

    if comp.epad_size_mm is not None and comp.epad_thermal_via_count <= 0:
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-EPAD-NO-THERMAL-VIAS",
                message=f"Package '{comp.refdes}' has exposed pad {comp.epad_size_mm} mm but 0 thermal vias.",
            )
        )

    # Supply-chain & anti-hallucination lifecycle checks (v0.3)
    if comp.lifecycle_status in ("OBSOLETE", "UNVERIFIED"):
        v.append(
            ForensicViolation(
                refdes=comp.refdes,
                rule_id="G0-MPN-LIFECYCLE-BLOCKED",
                message=(
                    f"Component '{comp.refdes}' ({comp.mpn}) has lifecycle_status='{comp.lifecycle_status}'; "
                    "verify active distributor catalog availability before tape-out."
                ),
            )
        )

    return v


def run_g0_datasheet_forensic_lock(
    ir: HardwareIR,
    sch_refdes: Iterable[str] | None = None,
    bom_refdes: Iterable[str] | None = None,
    pos_refdes: Iterable[str] | None = None,
    pcb_refdes: Iterable[str] | None = None,
    max_sample_pack_cost_usd: float | None = None,
) -> ForensicAuditReport:
    """Execute deterministic G0 primary-source forensic lock over all components in HardwareIR."""
    if not ir.components:
        return ForensicAuditReport(
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            components_audited=0,
            violations=[
                ForensicViolation(
                    refdes="<BOARD>",
                    rule_id="G0-NO-COMPONENTS",
                    message="HardwareIR contains 0 components; G0 forensic lock cannot vacuously PASS.",
                )
            ],
        )

    violations: list[ForensicViolation] = []
    seen_refdes: set[tuple[str, str]] = set()

    for comp in ir.components:
        key = (comp.board_id, comp.refdes)
        if key in seen_refdes:
            violations.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-DUPLICATE-REFDES",
                    message=f"Duplicate refdes '{comp.refdes}' on board '{comp.board_id}'.",
                )
            )
        seen_refdes.add(key)
        violations.extend(_audit_single_component(comp))
        if (
            max_sample_pack_cost_usd is not None
            and comp.sample_pack_cost_usd is not None
            and comp.sample_pack_cost_usd > max_sample_pack_cost_usd
        ):
            violations.append(
                ForensicViolation(
                    refdes=comp.refdes,
                    rule_id="G0-SAMPLE-PACK-COST-TRAP",
                    severity="P1_COST_BLOCK",
                    message=(
                        f"Component '{comp.refdes}' ({comp.mpn}) prototype sample-pack cost "
                        f"${comp.sample_pack_cost_usd:.2f} exceeds guard ${max_sample_pack_cost_usd:.2f}; "
                        "qualify a lower-MOQ / regional equivalent for EVT bring-up."
                    ),
                )
            )

    # Optional 4-way SCH == BOM == POS == PCB parity audit (excluding printed/DNP parts from BOM/POS)
    if sch_refdes is not None and bom_refdes is not None and pos_refdes is not None and pcb_refdes is not None:
        sets = {
            "SCH": set(sch_refdes),
            "BOM": set(bom_refdes),
            "POS": set(pos_refdes),
            "PCB": set(pcb_refdes),
        }
        ref = sets["BOM"]
        for name, s in sets.items():
            if s != ref:
                missing = sorted(ref - s)
                extra = sorted(s - ref)
                violations.append(
                    ForensicViolation(
                        refdes="SYSTEM",
                        rule_id="G0-FOUR-WAY-PARITY-FAIL",
                        message=f"4-way parity mismatch between BOM and {name}: missing={missing}, extra={extra}.",
                    )
                )

    passed = len(violations) == 0
    return ForensicAuditReport(
        passed=passed,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        components_audited=len(ir.components),
        violations=violations,
    )
