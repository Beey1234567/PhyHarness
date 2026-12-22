"""Comprehensive test suite for PhyHarness v0.1 (unittest & pytest compatible)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from adapters.base import SimulationRequest, SimulationResult
from adapters.generic_mcp_byos import ExternalEMMCPAdapter, ExternalSIPIMCPAdapter
from adapters.ref_python_skrf import RefPythonRFAdapter, snap_to_e24
from critics.rf_feature_distiller import distill_rf_s11_features
from critics.visual_redteam_critic import build_visual_redteam_packet
from harness.backtracking_router import BacktrackLevel, BacktrackingRouter, FailureContext
from harness.blackboard import (
    FrozenZoneViolationError,
    SurfacePermissionError,
    TypedPhysicalBlackboard,
)
from harness.constitution import ConstitutionalArbiter
from harness.ipd_scheduler import IPDScheduler
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.g0_fab_capability_lock import run_g0_fab_capability_lock
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from hooks.pre_solver_hygiene import (
    run_cross_tool_semantic_audit,
    run_post_solver_sanity_check,
    run_pre_solver_hygiene_check,
)
from nodes.erc_semantic import run_semantic_erc_audit
from nodes.rf_matching import RFMatchingNode
from nodes.wired_sipi import evaluate_burst_ir_pvt_corners
from schemas.constitution import ConflictProposal
from schemas.hardware_ir import (
    BoundingBox3D,
    ComponentSpec,
    ElectricalPin,
    EMRFPort,
    FidelityLevel,
    HardwareIR,
    PCBGeometry,
    PlaneZone,
    StackupLayer,
    SurfacePermission,
    TraceSegment,
    Via,
)
from schemas.risk_compromise_ledger import RiskCompromiseLedger, SignoffStatus
REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_buggy_rf_board() -> PCBGeometry:
    """Minimal unit-test fixture triggering staircase, 90-deg bend, split-plane & missing return via."""
    return PCBGeometry(
        board_id="TEST_RF_BOARD",
        board_outline_mm=(26.0, 20.0),
        surface_finish="ENIG",
        min_trace_width_mm=0.12,
        min_clearance_mm=0.12,
        min_drill_mm=0.20,
        stackup=[
            StackupLayer(name="F.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
            StackupLayer(name="Core1", kind="dielectric", thickness_mm=0.20, material="FR4", er=4.4, tan_delta=0.02),
            StackupLayer(name="In1.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
        ],
        planes=[
            PlaneZone(zone_id="GND_LEFT", net_name="GND", layer="In1.Cu", x_min_mm=0.5, y_min_mm=0.5, x_max_mm=11.0, y_max_mm=19.5),
            PlaneZone(zone_id="GND_RIGHT", net_name="GND", layer="In1.Cu", x_min_mm=13.0, y_min_mm=0.5, x_max_mm=25.5, y_max_mm=19.5),
        ],
        traces=[
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=4.0, y1_mm=10.0, x2_mm=5.0, y2_mm=10.0, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=5.0, y1_mm=10.0, x2_mm=5.0, y2_mm=10.8, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=5.0, y1_mm=10.8, x2_mm=6.0, y2_mm=10.8, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=6.0, y1_mm=10.8, x2_mm=6.0, y2_mm=11.6, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=6.0, y1_mm=11.6, x2_mm=7.0, y2_mm=11.6, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=7.0, y1_mm=11.6, x2_mm=15.0, y2_mm=11.6, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=15.0, y1_mm=11.6, x2_mm=15.0, y2_mm=15.0, width_mm=0.35, is_rf=True, mitered_or_curved=False),
        ],
        vias=[
            Via(net_name="RF_FEED", x_mm=15.0, y_mm=15.0, drill_mm=0.25, pad_mm=0.50, start_layer="F.Cu", end_layer="B.Cu"),
        ],
    )


def _make_clean_rf_board() -> PCBGeometry:
    """Minimal clean octilinear RF unit-test fixture over solid reference GND."""
    return PCBGeometry(
        board_id="TEST_RF_BOARD",
        board_outline_mm=(26.0, 20.0),
        surface_finish="ENIG",
        min_trace_width_mm=0.12,
        min_clearance_mm=0.12,
        min_drill_mm=0.20,
        stackup=[
            StackupLayer(name="F.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
            StackupLayer(name="Core1", kind="dielectric", thickness_mm=0.20, material="FR4", er=4.4, tan_delta=0.02),
            StackupLayer(name="In1.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
        ],
        planes=[
            PlaneZone(zone_id="GND_SOLID", net_name="GND", layer="In1.Cu", x_min_mm=0.5, y_min_mm=0.5, x_max_mm=25.5, y_max_mm=19.5),
        ],
        traces=[
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=4.0, y1_mm=10.0, x2_mm=13.0, y2_mm=10.0, width_mm=0.35, is_rf=True, mitered_or_curved=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=13.0, y1_mm=10.0, x2_mm=15.0, y2_mm=12.0, width_mm=0.35, is_rf=True, mitered_or_curved=True),
            TraceSegment(net_name="RF_FEED", layer="F.Cu", x1_mm=15.0, y1_mm=12.0, x2_mm=15.0, y2_mm=15.0, width_mm=0.35, is_rf=True, mitered_or_curved=True),
        ],
        vias=[
            Via(net_name="RF_FEED", x_mm=15.0, y_mm=15.0, drill_mm=0.25, pad_mm=0.50, start_layer="F.Cu", end_layer="B.Cu"),
            Via(net_name="GND", x_mm=15.6, y_mm=15.0, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=5.5, y_mm=9.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=7.5, y_mm=9.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=9.5, y_mm=9.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=11.5, y_mm=9.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=13.5, y_mm=9.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=15.6, y_mm=12.5, drill_mm=0.25, pad_mm=0.50),
        ],
    )


class TestPhyHarnessCore(unittest.TestCase):
    def test_blackboard_a_surface_readonly_and_dirty_flag(self) -> None:
        ir = HardwareIR(
            project_id="TestSpatial",
            spatial_boxes=[
                BoundingBox3D(
                    box_id="A_SHELL",
                    owner_lane="industrial_design",
                    permission=SurfacePermission.A_SURFACE_READONLY,
                    x_min_mm=0, y_min_mm=0, z_min_mm=10, x_max_mm=40, y_max_mm=40, z_max_mm=12,
                ),
                BoundingBox3D(
                    box_id="B_ANT",
                    owner_lane="antenna_enclosure",
                    permission=SurfacePermission.B_SURFACE_NEGOTIABLE,
                    x_min_mm=20, y_min_mm=20, z_min_mm=0, x_max_mm=38, y_max_mm=38, z_max_mm=5,
                ),
                BoundingBox3D(
                    box_id="B_BATT",
                    owner_lane="wired_sipi",
                    permission=SurfacePermission.B_SURFACE_NEGOTIABLE,
                    x_min_mm=2, y_min_mm=2, z_min_mm=0, x_max_mm=18, y_max_mm=25, z_max_mm=5,
                ),
                BoundingBox3D(
                    box_id="B_FAR_USB",
                    owner_lane="dfm_bom",
                    permission=SurfacePermission.B_SURFACE_NEGOTIABLE,
                    x_min_mm=2, y_min_mm=30, z_min_mm=0, x_max_mm=8, y_max_mm=38, z_max_mm=5,
                ),
            ],
        )
        bb = TypedPhysicalBlackboard(ir)

        # Cannot overwrite A-surface read-only shell
        with self.assertRaises(SurfacePermissionError):
            bb.update_b_surface_box("A_SHELL", ir.spatial_boxes[0], actor="antenna_enclosure")

        # Cannot expand B-surface to pierce A-surface shell
        piercing = ir.spatial_boxes[1].model_copy(update={"z_max_mm": 11.0})
        with self.assertRaises(SurfacePermissionError):
            bb.update_b_surface_box("B_ANT", piercing, actor="antenna_enclosure")

        # Expanding B_ANT into B_BATT marks ONLY B_BATT dirty, leaving B_FAR_USB untouched!
        expanded = ir.spatial_boxes[1].model_copy(update={"x_min_mm": 17.5})
        impacted = bb.update_b_surface_box("B_ANT", expanded, actor="antenna_enclosure", margin_mm=0.25)
        self.assertEqual(impacted, ["B_BATT"])
        self.assertIn("wired_sipi", bb.dirty_lanes)
        self.assertNotIn("dfm_bom", bb.dirty_lanes)

    def test_frozen_golden_zone_hash_lock(self) -> None:
        ir = HardwareIR(project_id="TestFreeze", boards={"TEST_RF_BOARD": _make_clean_rf_board()})
        bb = TypedPhysicalBlackboard(ir)
        snap = bb.freeze_golden_zone("RF_GOLD", "TEST_RF_BOARD", ["RF_FEED"], actor="rf_matching")
        self.assertEqual(snap.segment_count, 3)
        self.assertEqual(bb.audit_frozen_zones(), {})

        # Non-RF trace ECO is allowed with zero violation
        ir.boards["TEST_RF_BOARD"].traces.append(
            TraceSegment(net_name="GPIO_LED", layer="B.Cu", x1_mm=1.0, y1_mm=1.0, x2_mm=4.0, y2_mm=1.0, width_mm=0.15)
        )
        self.assertEqual(bb.audit_frozen_zones(), {})

        # Perturbing locked RF trace by 0.05 mm triggers FrozenZoneViolationError!
        ir.boards["TEST_RF_BOARD"].traces[0].x2_mm += 0.05
        with self.assertRaises(FrozenZoneViolationError):
            bb.audit_frozen_zones(raise_on_violation=True)

    def test_constitutional_arbiter_and_radome_conflict(self) -> None:
        arbiter = ConstitutionalArbiter.from_yaml(
            REPO_ROOT / "showcases" / "01_mmwave_health_radar" / "constitution.yaml"
        )
        decision = arbiter.arbitrate(
            ConflictProposal(
                conflict_id="C-001",
                conflict_type="RADOME_AIRGAP_VS_ANTENNA_DETUNING",
                proposing_lane="industrial_design",
                opposing_lane="antenna_enclosure",
                proposed_parameter="radome_air_gap_mm",
                proposed_value=0.8,
                baseline_value=2.42,
                impact_summary="Compress radome air-gap for thinner enclosure.",
            )
        )
        self.assertEqual(decision.winning_article_id, "ART-02")
        self.assertEqual(decision.ruling, "CONDITIONAL_COMPENSATION")
        self.assertTrue(len(decision.operating_conditions_added) >= 1)

        # Metric audit catches EIRP veto violation
        viols = arbiter.audit_metrics({"eirp_dbm": 22.5, "rf_rail_burst_vmin_v": 0.565}, allow_missing=True)
        self.assertEqual(len(viols), 2)
        self.assertTrue(any("[VETO]" in v for v in viols))

    def test_ipd_scheduler_skips_l1_for_antennas(self) -> None:
        ant_port = EMRFPort(
            port_id="ANT_60G",
            net_name="RF_TX1",
            freq_min_ghz=60.0,
            freq_max_ghz=64.0,
            structure_kind="planar_antenna_array",
        )
        sub6_port = EMRFPort(
            port_id="BLE_2G4",
            net_name="RF_2G4",
            freq_min_ghz=2.4,
            freq_max_ghz=2.48,
            structure_kind="sub6_lumped_matching",
        )
        self.assertEqual(IPDScheduler.select_starting_fidelity(ant_port), FidelityLevel.L2_MOM_COARSE_EM)
        self.assertEqual(IPDScheduler.select_starting_fidelity(sub6_port), FidelityLevel.L1_CALIBRATED_SCHEMATIC)

    def test_4_tier_backtracking_escalation(self) -> None:
        router = BacktrackingRouter(max_l0_evals=30, max_l1_topologies=2, max_l2_renegotiations=1)
        a0 = router.decide(FailureContext(lane_id="rf_matching", metric_name="s11", measured_value=-6.0, target_value=-15.0, l0_evals_used=5))
        a1 = router.decide(FailureContext(lane_id="rf_matching", metric_name="s11", measured_value=-8.0, target_value=-15.0, l0_evals_used=30, l1_topologies_tried=0))
        a2 = router.decide(FailureContext(lane_id="rf_matching", metric_name="s11", measured_value=-9.0, target_value=-15.0, l0_evals_used=30, l1_topologies_tried=2, l2_renegotiations_tried=0))
        a3 = router.decide(FailureContext(lane_id="rf_matching", metric_name="s11", measured_value=-9.0, target_value=-15.0, l0_evals_used=30, l1_topologies_tried=2, l2_renegotiations_tried=1))
        self.assertEqual(a0.level, BacktrackLevel.LEVEL_0_PARAM_OPT)
        self.assertEqual(a1.level, BacktrackLevel.LEVEL_1_TOPOLOGY_UPGRADE)
        self.assertEqual(a2.level, BacktrackLevel.LEVEL_2_CROSS_LANE_RENEGOTIATE)
        self.assertEqual(a3.level, BacktrackLevel.LEVEL_3_HUMAN_DCP_PARETO)
        self.assertEqual([o.option_id for o in a3.dcp_options], ["A", "B", "C"])


class TestDeterministicHooks(unittest.TestCase):
    def test_g0_forensic_lock_catches_fake_bga_hotrod_mpn_and_printed_bom(self) -> None:
        good_sha = "b" * 64
        ir = HardwareIR(
            project_id="ForensicTest",
            components=[
                # Fake sparse 25-ball BGA claiming 13x13 grid with 0 depopulation
                ComponentSpec(
                    refdes="U1", mpn="IWR6843ABGABL", footprint_name="FAKE_BGA_25",
                    package_family="BGA", pin_count=25, bga_grid_shape=(13, 13), bga_depopulation_count=0,
                    datasheet_doc_id="SWRS219F", datasheet_pdf_sha256=good_sha, datasheet_page_refs=[80],
                    dual_modal_verified=True, pin1_polarity_verified=True, otp_verified=True,
                ),
                # HotRod QFN missing asymmetric side counts & fabricated wildcard MPN
                ComponentSpec(
                    refdes="U6?", mpn="T520A*", footprint_name="SYMM_QFN26",
                    package_family="HotRod_QFN", pin_count=26, epad_size_mm=(2.2, 0.6), epad_thermal_via_count=0,
                    datasheet_doc_id="SNVU663A", datasheet_pdf_sha256=good_sha, datasheet_page_refs=[10],
                    dual_modal_verified=True, pin1_polarity_verified=True, otp_verified=False,
                ),
                # Printed microstrip antenna accidentally left in BOM & Circuit Role
                ComponentSpec(
                    refdes="ANT1", mpn="PATCH_60G", footprint_name="PATCH_ARRAY",
                    package_family="PRINTED_PCB", pin_count=7, is_printed_structure=True,
                    exclude_from_bom=False, em_role="Circuit",
                ),
            ],
        )
        rep = run_g0_datasheet_forensic_lock(ir)
        self.assertFalse(rep.passed)
        codes = {v.rule_id for v in rep.violations}
        self.assertIn("G0-BGA-BALL-MISMATCH", codes)
        self.assertIn("G0-REFDES-UNANNOTATED", codes)
        self.assertIn("G0-MPN-FABRICATED", codes)
        self.assertIn("G0-HOTROD-SIDES-MISSING", codes)
        self.assertIn("G0-EPAD-NO-THERMAL-VIAS", codes)
        self.assertIn("G0-OTP-UNVERIFIED", codes)
        self.assertIn("G0-PRINTED-IN-BOM", codes)
        self.assertIn("G0-PRINTED-WRONG-ROLE", codes)

    def test_fab_capability_lock_escalates_hybrid_rogers_from_quickturn(self) -> None:
        ir = HardwareIR(
            project_id="FabTest",
            em_rf_ports=[
                EMRFPort(port_id="P1", net_name="RF_60G", freq_min_ghz=60.0, freq_max_ghz=64.0, structure_kind="mmwave_distributed_feed")
            ],
            boards={
                "MAIN": PCBGeometry(
                    board_id="MAIN",
                    surface_finish="ENIG",
                    stackup=[StackupLayer(name="L1-L2", kind="dielectric", thickness_mm=0.127, material="Rogers RO4835LoPro")],
                )
            },
        )
        rep = run_g0_fab_capability_lock(ir, locked_tier="standard_quickturn")
        self.assertFalse(rep.passed)
        self.assertTrue(rep.escalation_required)
        self.assertEqual(rep.recommended_tier, "precision_rf_hybrid")
        self.assertTrue(any("ImAg" in v for v in rep.violations))

    def test_post_layout_pathology_scanner_catches_all_diseases(self) -> None:
        buggy = _make_buggy_rf_board()
        rep = run_post_layout_pathology_scan(buggy)
        self.assertFalse(rep.passed)
        codes = {f.code for f in rep.findings}
        self.assertIn("STAIRCASE_ROUTING", codes)
        self.assertIn("RF_90DEG_BEND", codes)
        self.assertIn("SPLIT_PLANE_CROSS", codes)
        self.assertIn("MISSING_RETURN_VIA", codes)

        clean = _make_clean_rf_board()
        clean_rep = run_post_layout_pathology_scan(clean)
        self.assertTrue(clean_rep.passed, f"Unexpected findings on clean board: {clean_rep.findings}")

    def test_solver_hygiene_cross_tool_and_post_sanity(self) -> None:
        ir = HardwareIR(
            project_id="CrossTool",
            components=[
                ComponentSpec(
                    refdes="GHOST1", mpn="REAL_IC_01", footprint_name="QFN16",
                    pin_count=16, em_role="Circuit", has_circuit_model=False,
                )
            ],
        )
        role_rep = run_cross_tool_semantic_audit(ir)
        self.assertFalse(role_rep.passed)

        pre_rep = run_pre_solver_hygiene_check(
            fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
            analysis_type="3d_dc_ir",
            max_freq_ghz=64.0,
            cells_per_wavelength=12.0,
            surface_roughness_enabled=False,
            port_deembedding_enabled=True,
            uses_full_board_odb=False,
            dc_ir_power_pin_only=False,
        )
        self.assertFalse(pre_rep.passed)
        self.assertGreaterEqual(len(pre_rep.violations), 4)

        bad_res = SimulationResult(
            request_id="r1", adapter_name="test", fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
            success=True, max_singular_value=1.08, max_reciprocity_error=1e-3, mesh_delta_s=0.05,
        )
        post_rep = run_post_solver_sanity_check(bad_res, require_mesh_convergence=True)
        self.assertFalse(post_rep.passed)
        self.assertEqual(len(post_rep.violations), 3)

    def test_semantic_erc_catches_voltage_tx_pullup_and_otp(self) -> None:
        ir = HardwareIR(
            project_id="ERCTest",
            electrical_pins=[
                ElectricalPin(refdes="U1", pin_number="1", pin_name="UART_TX", net_name="UART_BAD", direction="OUT", voltage_domain_v=3.3),
                ElectricalPin(refdes="U2", pin_number="2", pin_name="UART_TX", net_name="UART_BAD", direction="OUT", voltage_domain_v=1.8),
                ElectricalPin(refdes="U1", pin_number="3", pin_name="I2C_SDA", net_name="I2C_BUS", direction="BIDIR", voltage_domain_v=3.3, requires_pullup=True),
                ElectricalPin(refdes="U6", pin_number="15", pin_name="EN2", net_name="VDD_3V3", direction="IN", otp_default_mode="OPEN_DRAIN_DO_NOT_TIE_TO_RAIL"),
                ElectricalPin(refdes="U6", pin_number="1", pin_name="VOUT", net_name="VDD_3V3", direction="POWER_OUT", voltage_domain_v=3.3),
            ],
        )
        rep = run_semantic_erc_audit(ir)
        self.assertFalse(rep.passed)
        codes = {f.rule_id for f in rep.findings}
        self.assertIn("ERC-VOLTAGE-MISMATCH", codes)
        self.assertIn("ERC-MULTI-OUTPUT-CONTENTION", codes)
        self.assertIn("ERC-MISSING-PULLUP", codes)
        self.assertIn("ERC-OTP-RAIL-CONFLICT", codes)


class TestEndToEndShowcasesAndContracts(unittest.TestCase):
    def test_showcase_01_signoff_ledger_validates_strictly(self) -> None:
        raw = json.loads((REPO_ROOT / "showcases" / "01_mmwave_health_radar" / "signoff_ledger_sample.json").read_text(encoding="utf-8"))
        ledger = RiskCompromiseLedger.model_validate(raw)
        self.assertEqual(ledger.signoff_status, SignoffStatus.PASS_WITH_CONDITIONS)
        self.assertGreaterEqual(len(ledger.operating_conditions), 4)
        self.assertTrue(ledger.frozen_zones_verified_zero_diff)

        # Honesty invariant: PASS_WITH_CONDITIONS without operating_conditions must fail!
        with self.assertRaises(ValueError):
            RiskCompromiseLedger(
                project_id="Dishonest",
                revision="r0",
                profile_name="pro_wireless_device",
                signoff_status=SignoffStatus.PASS_WITH_CONDITIONS,
            )

    def test_visual_redteam_packet_and_rf_matching_node(self) -> None:
        buggy = _make_buggy_rf_board()
        rep = run_post_layout_pathology_scan(buggy)
        packet = build_visual_redteam_packet(buggy, Path("dummy_redteam.png"), rep)
        self.assertTrue(packet.history_stripped)

        ir = HardwareIR(project_id="RFMatchUnit", boards={"TEST_RF_BOARD": _make_clean_rf_board()})
        rf_node = RFMatchingNode(solver=RefPythonRFAdapter(), target_freq_ghz=2.44, s11_target_db=-15.0)
        _prop, _opt, verdict = rf_node.run_single_cycle(ir, topology_step=0)
        self.assertTrue(verdict.passed)
        self.assertLessEqual(verdict.metrics["s11_at_target_db"], -15.0)

    def test_generic_byos_bridge_hygiene_enforcement(self) -> None:
        rf_bridge = ExternalEMMCPAdapter()
        self.assertFalse(rf_bridge.health_check(public_sanitized=True).ready)
        sipi_bridge = ExternalSIPIMCPAdapter()
        # Missing full_odb_path must be blocked by Pre-Solver Hygiene before even calling MCP
        res = sipi_bridge.run_simulation(
            SimulationRequest(
                request_id="dc_ir_cutout_attempt",
                fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
                analysis_type="3d_dc_ir",
                full_odb_path=None,
            )
        )
        self.assertFalse(res.success)
        self.assertIn("Pre-Solver Hygiene", res.error_message or "")

    def test_e24_snapping_and_distiller_and_pvt(self) -> None:
        self.assertEqual(snap_to_e24(3.18), 3.3)
        solver = RefPythonRFAdapter()
        res = solver.run_simulation(
            SimulationRequest(
                request_id="distill_test",
                fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
                analysis_type="rf_matching_sp",
                parameters={"target_freq_ghz": 2.44, "load_model": {"kind": "detuned_enclosure_antenna"}},
            )
        )
        feat = distill_rf_s11_features(res, target_freq_ghz=2.44)
        self.assertLess(feat.freq_offset_mhz, -100.0)
        self.assertTrue(len(feat.topology_gradient_hint) > 20)

        pvt_fail = evaluate_burst_ir_pvt_corners(
            rail_name="VDD_1V0_THIN_TRACE", v_nom_v=1.00, r_cu_25c_ohm=0.31, burst_current_a=1.4
        )
        self.assertFalse(pvt_fail.passed)
        pvt_pass = evaluate_burst_ir_pvt_corners(
            rail_name="VDD_1V0_POUR_ECO", v_nom_v=1.03, r_cu_25c_ohm=0.020, burst_current_a=1.4
        )
        self.assertTrue(pvt_pass.passed)


if __name__ == "__main__":
    unittest.main()
