"""Check one RF trace that runs over a slot in its ground plane.

    python examples/check_board.py               # 2 mm slot: FAIL, exit code 1
    python examples/check_board.py --slot-mm 0   # solid ground: PASS, exit code 0
    python examples/check_board.py --bridge-y 15 # slot bridged 10 mm away from the trace: FAIL
    python examples/check_board.py --bridge-y 5  # slot bridged under the trace: PASS

The coordinates in build_board() are plain millimetres. Replace them with your own.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from hooks.post_layout_pathology import run_post_layout_pathology_scan
from schemas.hardware_ir import PCBGeometry, PlaneZone, StackupLayer, TraceSegment


BRIDGE_WIDTH_MM = 2.0


def build_board(slot_mm: float, bridge_y_mm: float | None = None) -> PCBGeometry:
    """A 20 x 20 mm board: a 14 mm RF trace at y = 5 mm on F.Cu, ground on In1.Cu split by a slot at x = 8 mm.

    bridge_y_mm adds a 2 mm wide copper bridge across the slot, centred at that height.
    """
    bridge = []
    if slot_mm and bridge_y_mm is not None:
        low, high = bridge_y_mm - BRIDGE_WIDTH_MM / 2, bridge_y_mm + BRIDGE_WIDTH_MM / 2
        bridge = [PlaneZone(zone_id="GND_BRIDGE", net_name="GND", layer="In1.Cu", x_min_mm=8, y_min_mm=low, x_max_mm=8 + slot_mm, y_max_mm=high)]
    return PCBGeometry(
        board_id="MY_BOARD",
        board_outline_mm=(20, 20),
        stackup=[
            StackupLayer(name="F.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
            StackupLayer(name="Core", kind="dielectric", thickness_mm=0.20, material="FR4", er=4.25, tan_delta=0.018),
            StackupLayer(name="In1.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
        ],
        planes=[
            PlaneZone(zone_id="GND_L", net_name="GND", layer="In1.Cu", x_min_mm=0, y_min_mm=0, x_max_mm=8, y_max_mm=20),
            PlaneZone(zone_id="GND_R", net_name="GND", layer="In1.Cu", x_min_mm=8 + slot_mm, y_min_mm=0, x_max_mm=20, y_max_mm=20),
            *bridge,
        ],
        traces=[TraceSegment(net_name="RF", layer="F.Cu", x1_mm=2, y1_mm=5, x2_mm=16, y2_mm=5, width_mm=0.35, is_rf=True)],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check an RF trace over a slotted ground plane.")
    parser.add_argument("--slot-mm", type=float, default=2.0, help="ground slot width, 0 to 10 mm (default: 2)")
    parser.add_argument("--bridge-y", type=float, help="add a 2 mm wide ground bridge at this height, 1 to 19 mm (the trace is at 5)")
    args = parser.parse_args(argv)
    if not 0 <= args.slot_mm <= 10:
        parser.error("--slot-mm must be between 0 and 10")
    if args.bridge_y is not None and not 1 <= args.bridge_y <= 19:
        parser.error("--bridge-y must be between 1 and 19")

    report = run_post_layout_pathology_scan(build_board(args.slot_mm, args.bridge_y))
    print(report.status.value)
    for finding in report.findings:
        print(f"[{finding.severity}] {finding.code}: {finding.message}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
