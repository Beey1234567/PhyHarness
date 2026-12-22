"""Unit tests for Post-Layout Pathology Detectors 8 & 9 and G5 Fab-Release DFM Parity Hook.

Reproduces real-world hardware tape-out failure modes discovered during 60 GHz MIMO radar
REV7.2 -> REV7.3 ECO closure and verifies 100% deterministic interception
(unittest & pytest compatible).
"""

from __future__ import annotations

import unittest

from hooks import (
    ConnectorMatingSpec,
    MountingHoleKeepout,
    PadBox,
    RegulatorCoutSpec,
    ThermalEPStencilCheck,
    run_g5_fab_release_dfm_parity,
    run_post_layout_pathology_scan,
)
from schemas.hardware_ir import PCBGeometry, PlaneZone, TraceSegment, Via


class TestFabReleaseDFMParity(unittest.TestCase):
    def test_detector8_sw_node_detour_and_via_caught(self) -> None:
        bad_board = PCBGeometry(
            board_id="REV72A",
            width_mm=44.0,
            height_mm=44.0,
            traces=[
                TraceSegment(net_name="SW_3V3", layer="F.Cu", x1_mm=8.0, y1_mm=36.0, x2_mm=20.0, y2_mm=36.0, width_mm=0.30),
                TraceSegment(net_name="SW_3V3", layer="B.Cu", x1_mm=20.0, y1_mm=36.0, x2_mm=20.0, y2_mm=24.0, width_mm=0.30),
            ],
            vias=[Via(net_name="SW_3V3", x_mm=20.0, y_mm=36.0, drill_mm=0.15, pad_mm=0.30)],
        )
        rep = run_post_layout_pathology_scan(bad_board)
        self.assertFalse(rep.passed)
        self.assertTrue(
            any(f.code == "SW_NODE_DETOUR_OR_VIA" and f.net_name == "SW_3V3" for f in rep.findings)
        )

        good_board = PCBGeometry(
            board_id="REV73A",
            width_mm=44.0,
            height_mm=44.0,
            traces=[
                TraceSegment(net_name="SW_3V3", layer="F.Cu", x1_mm=8.1, y1_mm=36.05, x2_mm=6.6, y2_mm=38.6, width_mm=0.45),
            ],
            vias=[],
        )
        rep_ok = run_post_layout_pathology_scan(good_board)
        self.assertTrue(rep_ok.passed)
        self.assertFalse(any(f.code == "SW_NODE_DETOUR_OR_VIA" for f in rep_ok.findings))

    def test_detector9_digital_crosses_rf_projection_caught(self) -> None:
        bad_board = PCBGeometry(
            board_id="REV72A",
            width_mm=44.0,
            height_mm=44.0,
            planes=[PlaneZone(zone_id="GND_L2", net_name="GND", layer="In1.Cu", x_min_mm=0.0, y_min_mm=0.0, x_max_mm=44.0, y_max_mm=44.0)],
            traces=[
                TraceSegment(net_name="RF_TX1", layer="F.Cu", x1_mm=22.0, y1_mm=5.0, x2_mm=22.0, y2_mm=18.0, width_mm=0.288, is_rf=True),
                TraceSegment(net_name="HMI_SPI_MOSI", layer="B.Cu", x1_mm=15.0, y1_mm=12.0, x2_mm=30.0, y2_mm=12.0, width_mm=0.12),
            ],
            vias=[Via(net_name="GND", x_mm=21.2, y_mm=6.0 + 1.5 * k, drill_mm=0.15, pad_mm=0.30) for k in range(8)],
        )
        rep = run_post_layout_pathology_scan(bad_board)
        self.assertFalse(rep.passed)
        self.assertTrue(
            any(f.code == "DIGITAL_CROSSES_RF_PROJECTION" and f.net_name == "HMI_SPI_MOSI" for f in rep.findings)
        )

    def test_g5_fab_release_dfm_parity_catches_all_6_failure_modes(self) -> None:
        rep_bad = run_g5_fab_release_dfm_parity(
            "REV72_BAD",
            bom_refs={"U1", "R1", "C1"},
            pos_refs={"U1", "R1", "C1", "R8"},  # DNP R8 leaked into POS!
            pads=[
                PadBox(refdes="R10", pad_number="1", layer="F.Cu", x_min_mm=10.0, y_min_mm=10.0, x_max_mm=11.0, y_max_mm=11.0),
                PadBox(refdes="J3", pad_number="1", layer="THT", x_min_mm=36.5, y_min_mm=31.4, x_max_mm=37.9, y_max_mm=32.6, is_masked_smd=False, is_tht=True),
            ],
            vias=[Via(net_name="SIG", x_mm=10.5, y_mm=10.5, drill_mm=0.15, pad_mm=0.30)],
            ep_stencils=[ThermalEPStencilCheck(refdes="U3", ep_copper_area_mm2=16.0, paste_aperture_area_mm2=16.0)],
            declared_thickness_mm=1.00,
            gerber_job_thickness_mm=1.548,
            regulator_cout_specs=[
                RegulatorCoutSpec(
                    regulator_ref="U6",
                    rail_label="BUCK2_1V0",
                    datasheet_max_uf=100.0,
                    connected_caps_uf={"C12": 22.0, "C31": 100.0, "C33": 100.0},
                )
            ],
            connectors=[
                ConnectorMatingSpec(
                    refdes="J5",
                    side="B.Cu",
                    open_face_x_min_mm=30.55,
                    open_face_y_min_mm=34.35,
                    open_face_x_max_mm=38.45,
                    open_face_y_max_mm=41.95,
                    exit_direction="-Y",  # Facing inward into J3 THT pins!
                    plug_sweep_mm=6.0,
                )
            ],
            mounting_holes=[MountingHoleKeepout(refdes="H4", x_mm=41.0, y_mm=41.0, screw_head_radius_mm=2.5)],
        )
        self.assertFalse(rep_bad.passed)
        codes = {f.code for f in rep_bad.findings}
        self.assertEqual(
            codes,
            {
                "BOM_POS_PARITY",
                "UNAUTHORIZED_VIA_IN_SMD_PAD",
                "EP_PASTE_COVERAGE_OUT_OF_RANGE",
                "STACKUP_GERBER_MISMATCH",
                "REGULATOR_COUT_EXCEEDS_LIMIT",
                "CONNECTOR_MATING_COLLISION",
            },
        )

    def test_g5_fab_release_dfm_parity_passes_clean_rev73(self) -> None:
        rep_ok = run_g5_fab_release_dfm_parity(
            "REV73_CLEAN",
            bom_refs={"U1", "U3", "U6", "R1", "C12"},
            pos_refs={"U1", "U3", "U6", "R1", "C12"},
            pads=[
                PadBox(refdes="U1", pad_number="B4", layer="F.Cu", x_min_mm=20.2, y_min_mm=18.9, x_max_mm=20.6, y_max_mm=19.3, is_authorized_vippo=True),
                PadBox(refdes="J3", pad_number="1", layer="THT", x_min_mm=36.5, y_min_mm=31.4, x_max_mm=37.9, y_max_mm=32.6, is_masked_smd=False, is_tht=True),
            ],
            vias=[Via(net_name="RF_TX1", x_mm=20.4, y_mm=19.1, drill_mm=0.15, pad_mm=0.30)],
            ep_stencils=[
                ThermalEPStencilCheck(refdes="U3", ep_copper_area_mm2=16.0, paste_aperture_area_mm2=9.0),
                ThermalEPStencilCheck(refdes="U6", ep_copper_area_mm2=4.503, paste_aperture_area_mm2=2.484),
            ],
            declared_thickness_mm=1.00,
            gerber_job_thickness_mm=1.00,
            regulator_cout_specs=[
                RegulatorCoutSpec(
                    regulator_ref="U6",
                    rail_label="BUCK2_1V0",
                    datasheet_max_uf=100.0,
                    connected_caps_uf={"C12": 22.0, "C28": 10.0, "C29": 10.0, "C33": 22.0, "C34": 22.0, "C35": 2.2, "C6": 2.2, "C5": 0.1, "C36": 0.1},
                )
            ],
            connectors=[
                ConnectorMatingSpec(
                    refdes="J5",
                    side="B.Cu",
                    open_face_x_min_mm=29.0,
                    open_face_y_min_mm=35.1,
                    open_face_x_max_mm=37.8,
                    open_face_y_max_mm=43.57,
                    exit_direction="+Y",  # Facing outward past bottom board edge!
                    plug_sweep_mm=6.0,
                )
            ],
            mounting_holes=[MountingHoleKeepout(refdes="H4", x_mm=41.0, y_mm=41.0, screw_head_radius_mm=2.5)],
        )
        self.assertTrue(rep_ok.passed)
        self.assertEqual(rep_ok.findings, [])


if __name__ == "__main__":
    unittest.main()
