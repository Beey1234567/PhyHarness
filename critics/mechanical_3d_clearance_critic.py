"""3D Mechanical Assembly Collision & Potted-Wall Clearance Critic.

Deterministic pure-geometry critic for multi-board & potted 3D assemblies
(pairs with FreeCAD / build123d STEP exports):
  1. Pairwise 3D bounding-box interference & minimum clearance audit across boards,
     planar magnetics, electrolytic capacitors, and connector bodies.
  2. Enclosure interior wall / potting-shell clearance audit (e.g., >= 2.5 mm soft
     silicone potting clearance to exterior plastic wall).
  3. Non-vacuous status semantics (empty input returns INCOMPLETE, never PASS).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from schemas.hardware_ir import BoundingBox3D, SurfacePermission
from schemas.verification import VerificationStatus


@dataclass
class MechanicalClearanceFinding:
    code: str
    severity: str
    box_a: str
    box_b: str
    message: str
    remediation: str


@dataclass
class Mechanical3DClearanceReport:
    passed: bool
    status: VerificationStatus = VerificationStatus.PASS
    boxes_checked: int = 0
    findings: list[MechanicalClearanceFinding] = field(default_factory=list)


def _signed_gap_mm(a: BoundingBox3D, b: BoundingBox3D) -> float:
    """Exact Chebyshev gap between two axis-aligned boxes (<0 means overlap depth)."""
    dx = max(a.x_min_mm - b.x_max_mm, b.x_min_mm - a.x_max_mm)
    dy = max(a.y_min_mm - b.y_max_mm, b.y_min_mm - a.y_max_mm)
    dz = max(a.z_min_mm - b.z_max_mm, b.z_min_mm - a.z_max_mm)
    return max(dx, dy, dz)


def run_mechanical_3d_clearance_critic(
    spatial_boxes: list[BoundingBox3D],
    *,
    enclosure_cavity_box_id: str | None = None,
    min_assembly_clearance_mm: float = 0.5,
    min_wall_clearance_mm: float = 2.5,
    allowed_contact_pairs: set[tuple[str, str]] | None = None,
) -> Mechanical3DClearanceReport:
    """Audit 3D mechanical clearances across internal assemblies and enclosure cavity walls."""
    if not spatial_boxes:
        return Mechanical3DClearanceReport(
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            boxes_checked=0,
            findings=[
                MechanicalClearanceFinding(
                    code="MECH-3D-EMPTY",
                    severity="BLOCKER",
                    box_a="NONE",
                    box_b="NONE",
                    message="No 3D bounding boxes supplied; cannot vacuously pass 3D mechanical clearance sign-off.",
                    remediation="Populate HardwareIR.spatial_boxes from KiCad/FreeCAD/build123d STEP geometry.",
                )
            ],
        )

    allowed = allowed_contact_pairs or set()
    cavity_box: BoundingBox3D | None = None
    internal_boxes: list[BoundingBox3D] = []

    for box in spatial_boxes:
        if enclosure_cavity_box_id is not None and box.box_id == enclosure_cavity_box_id:
            cavity_box = box
        elif enclosure_cavity_box_id is None and box.permission == SurfacePermission.A_SURFACE_READONLY:
            # First A-surface readonly shell acts as outer cavity envelope if not explicitly named
            if cavity_box is None:
                cavity_box = box
            else:
                internal_boxes.append(box)
        else:
            internal_boxes.append(box)

    if not internal_boxes:
        return Mechanical3DClearanceReport(
            passed=False,
            status=VerificationStatus.INCOMPLETE,
            boxes_checked=len(spatial_boxes),
            findings=[
                MechanicalClearanceFinding(
                    code="MECH-3D-NO-INTERNAL-BODIES",
                    severity="BLOCKER",
                    box_a=cavity_box.box_id if cavity_box else "NONE",
                    box_b="NONE",
                    message="No internal assembly boxes present to audit against clearances.",
                    remediation="Register mainboard, daughterboard, magnetic core, and bulk capacitor 3D boxes.",
                )
            ],
        )

    findings: list[MechanicalClearanceFinding] = []

    # 1. Pairwise collision & clearance audit among internal assemblies
    n = len(internal_boxes)
    for i in range(n):
        for j in range(i + 1, n):
            a = internal_boxes[i]
            b = internal_boxes[j]
            if (a.box_id, b.box_id) in allowed or (b.box_id, a.box_id) in allowed:
                continue
            gap = _signed_gap_mm(a, b)
            if gap < 0.0:
                findings.append(
                    MechanicalClearanceFinding(
                        code="MECH-3D-COLLISION",
                        severity="BLOCKER",
                        box_a=a.box_id,
                        box_b=b.box_id,
                        message=(
                            f"3D solid interference between '{a.box_id}' ({a.owner_lane}) and "
                            f"'{b.box_id}' ({b.owner_lane}): penetration={abs(gap):.2f} mm."
                        ),
                        remediation="Reposition colliding board/component or resize enclosure cavity before tape-out.",
                    )
                )
            elif gap < min_assembly_clearance_mm:
                findings.append(
                    MechanicalClearanceFinding(
                        code="MECH-3D-CLEARANCE-VIOLATION",
                        severity="ERROR",
                        box_a=a.box_id,
                        box_b=b.box_id,
                        message=(
                            f"3D clearance between '{a.box_id}' and '{b.box_id}' is {gap:.2f} mm "
                            f"< minimum {min_assembly_clearance_mm:.2f} mm."
                        ),
                        remediation="Increase mechanical separation to accommodate assembly tolerance and potting flow.",
                    )
                )

    # 2. Enclosure interior wall / potting-layer clearance audit
    if cavity_box is not None:
        for b in internal_boxes:
            margins = {
                "X_MIN": b.x_min_mm - cavity_box.x_min_mm,
                "X_MAX": cavity_box.x_max_mm - b.x_max_mm,
                "Y_MIN": b.y_min_mm - cavity_box.y_min_mm,
                "Y_MAX": cavity_box.y_max_mm - b.y_max_mm,
                "Z_MIN": b.z_min_mm - cavity_box.z_min_mm,
                "Z_MAX": cavity_box.z_max_mm - b.z_max_mm,
            }
            worst_face = min(margins, key=margins.get)  # type: ignore[arg-type]
            worst_val = margins[worst_face]
            if worst_val < 0.0:
                findings.append(
                    MechanicalClearanceFinding(
                        code="MECH-3D-WALL-PENETRATION",
                        severity="BLOCKER",
                        box_a=b.box_id,
                        box_b=cavity_box.box_id,
                        message=(
                            f"Internal assembly '{b.box_id}' protrudes outside enclosure cavity '{cavity_box.box_id}' "
                            f"on face {worst_face} by {abs(worst_val):.2f} mm."
                        ),
                        remediation="Expand enclosure dimensions or shrink/re-orient internal assembly.",
                    )
                )
            elif worst_val < min_wall_clearance_mm:
                findings.append(
                    MechanicalClearanceFinding(
                        code="MECH-3D-POTTING-WALL-MARGIN",
                        severity="ERROR",
                        box_a=b.box_id,
                        box_b=cavity_box.box_id,
                        message=(
                            f"Wall clearance for '{b.box_id}' to '{cavity_box.box_id}' ({worst_face}) is "
                            f"{worst_val:.2f} mm < required {min_wall_clearance_mm:.2f} mm potting/insulation margin."
                        ),
                        remediation=(
                            f"Maintain >= {min_wall_clearance_mm:.1f} mm potting/wall clearance to prevent voids, "
                            "thermal hotspots, and dielectric breakdown."
                        ),
                    )
                )

    passed = len(findings) == 0
    return Mechanical3DClearanceReport(
        passed=passed,
        status=VerificationStatus.PASS if passed else VerificationStatus.FAIL,
        boxes_checked=len(spatial_boxes),
        findings=findings,
    )
