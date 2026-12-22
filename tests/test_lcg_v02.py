"""Unit, edge-case & adversarial regression tests for PhyHarness v0.2 LCG primitives."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from adapters.base import SimulationRequest
from adapters.ref_python_skrf import RefPythonRFAdapter, snap_to_e24
from harness.blackboard import FrozenZoneViolationError
from harness.lcg_layers import (
    CalibrationScopeViolationError,
    ContractBoundViolationError,
    FieldBound,
    LCGLayerStack,
    SacredLayerViolationError,
)
from harness.mvcc_merkle_dag import (
    MergeConflictError,
    MerkleNodeSubscription,
    MVCCWorkspace,
    SpatialHaloMerkleCache,
)
from harness.smt_contracts import (
    AssumeGuaranteeContractEngine,
    DesignVariable,
    FormalContract,
    build_ohmic_ir_drop_necessary_contract,
    chu_harrington_efficiency_ceiling,
)
from nodes.rf_matching import RFMatchingNode
from schemas.hardware_ir import (
    BoundingBox3D,
    ComponentSpec,
    FidelityLevel,
    HardwareIR,
    PCBGeometry,
    PlaneZone,
    StackupLayer,
    SurfacePermission,
    TraceSegment,
    Via,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestLCGLayerStack(unittest.TestCase):
    def test_l0_sacred_immutability_and_l2_overrides_l1_stub_within_bounds(self) -> None:
        stack = LCGLayerStack()
        stack.lock_l0_sacred({"sacred.a_surface.hash": "abc123", "sacred.fab.min_w_mm": 0.089})
        stack.set_l1_architecture(
            stub_defaults={"substrate.dk": 4.25, "rf.line_w_mm": 0.30},
            bounds=[FieldBound(key_path="rf.line_w_mm", min_value=0.089, max_value=1.0, owner_article_id="ART-02")],
        )

        with self.assertRaises(SacredLayerViolationError):
            stack.lock_l0_sacred({"sacred.a_surface.hash": "tampered"})
        with self.assertRaises(SacredLayerViolationError):
            stack.set_l1_architecture(stub_defaults={"sacred.new_lock": 1})
        with self.assertRaises(SacredLayerViolationError):
            stack.write_l2_opinion("rf", {"sacred.a_surface.hash": "evil"}, author="RF_Agent")

        stack.write_l2_opinion("rf", {"rf.line_w_mm": 0.36}, author="RF_Agent")
        val, src = stack.resolve_with_provenance("rf.line_w_mm")
        self.assertEqual(val, 0.36)
        self.assertIn("L2_DOMAIN_OPINIONS", src)

        with self.assertRaises(ContractBoundViolationError):
            stack.write_l2_opinion("rf", {"rf.line_w_mm": 0.05}, author="RF_Agent")

    def test_field_bound_rejects_nan_inf_bool_and_atomic_l1_rollback(self) -> None:
        b = FieldBound(key_path="v", min_value=0.0, max_value=5.0, allowed_values=[1, 2, 3])
        for bad in [float("nan"), float("inf"), float("-inf"), True, False, "not_a_number"]:
            with self.assertRaises(ContractBoundViolationError, msg=f"Failed to reject {bad!r}"):
                b.validate_value(bad)

        stack = LCGLayerStack()
        stack.set_l1_architecture(stub_defaults={"x": 10.0})
        # Attempting to install a conflicting L1 bound (x <= 5.0) must fail AND not poison subsequent compose()!
        with self.assertRaises(ContractBoundViolationError):
            stack.set_l1_architecture(bounds=[FieldBound(key_path="x", max_value=5.0)])
        self.assertEqual(stack.compose()["x"], 10.0)

    def test_authoring_order_precedence_and_none_dirty_tracking(self) -> None:
        stack = LCGLayerStack()
        stack.pop_dirty_paths()
        # Even though "z_lane" sorts alphabetically after "a_lane", writing "a_lane" AFTER "z_lane" must win!
        stack.write_l2_opinion("z_lane", {"shared.k": 1}, author="Z")
        stack.write_l2_opinion("a_lane", {"shared.k": 2, "nullable.k": None}, author="A")
        dirty = stack.pop_dirty_paths()
        self.assertIn("nullable.k", dirty)
        val, src = stack.resolve_with_provenance("shared.k")
        self.assertEqual(val, 2)
        self.assertTrue(src.startswith("a_lane"))

    def test_l3_vna_calibration_scope_guard_and_hotswap_restore(self) -> None:
        stack = LCGLayerStack()
        stack.lock_l0_sacred({"sacred.pin1": True})
        stack.set_l1_architecture(stub_defaults={"substrate.dk": 3.48, "bom.target_usd": 25.0})

        with self.assertRaises(CalibrationScopeViolationError):
            stack.attach_l3_calibration("bad_cal", {"bom.target_usd": 999.0})

        changed = stack.attach_l3_calibration("vna_lot1", {"substrate.dk": 3.55})
        self.assertEqual(changed, {"substrate.dk"})
        self.assertEqual(stack.compose()["substrate.dk"], 3.55)

        restored = stack.detach_l3_calibration("vna_lot1")
        self.assertEqual(restored, {"substrate.dk"})
        self.assertEqual(stack.compose()["substrate.dk"], 3.48)


class TestSMTContractsAndMUS(unittest.TestCase):
    def test_sat_witness_and_unsat_minimal_core_prunes_irrelevant_constraints(self) -> None:
        vars_ = [
            DesignVariable(name="x", lower=0.0, upper=10.0, grid_points=21),
            DesignVariable(name="y", lower=0.0, upper=10.0, grid_points=21),
        ]
        c_veto = FormalContract(
            contract_id="C_REG_VETO",
            owner_lane="regulatory",
            article_id="ART-00",
            priority=100,
            veto_power=True,
            bound_kind="CONSERVATION_LAW",
            description="x + y <= 4",
            linear_coeffs={"x": 1.0, "y": 1.0},
            linear_rhs=4.0,
            predicate=lambda e: e["x"] + e["y"] <= 4.0,
        )
        c_low = FormalContract(
            contract_id="C_COST",
            owner_lane="dfm_bom",
            article_id="ART-05",
            priority=35,
            bound_kind="BUDGET_ARITHMETIC",
            description="x >= 3",
            relaxation_hint="Relax BOM constraint on x.",
            linear_coeffs={"x": -1.0},
            linear_rhs=-3.0,
            predicate=lambda e: e["x"] >= 3.0,
        )
        c_mid = FormalContract(
            contract_id="C_ID",
            owner_lane="industrial_design",
            article_id="ART-04",
            priority=50,
            bound_kind="GEOMETRIC_PACKING",
            description="y >= 3",
            relaxation_hint="Relax ID constraint on y.",
            linear_coeffs={"y": -1.0},
            linear_rhs=-3.0,
            predicate=lambda e: e["y"] >= 3.0,
        )
        c_irrelevant = FormalContract(
            contract_id="C_IRRELEVANT",
            owner_lane="wired_sipi",
            article_id="ART-01",
            priority=85,
            bound_kind="GEOMETRIC_PACKING",
            description="x <= 9",
            linear_coeffs={"x": 1.0},
            linear_rhs=9.0,
            predicate=lambda e: e["x"] <= 9.0,
        )
        c_empty_linear = FormalContract(
            contract_id="C_TRIVIAL_CONST",
            owner_lane="wired_sipi",
            article_id="ART-01",
            priority=85,
            bound_kind="CONSERVATION_LAW",
            description="0 <= 1",
            linear_coeffs={},
            linear_rhs=1.0,
            predicate=lambda e: True,
        )

        sat_rep = AssumeGuaranteeContractEngine(vars_, [c_veto, c_low, c_irrelevant, c_empty_linear]).check_feasibility()
        self.assertTrue(sat_rep.satisfiable)
        self.assertIsNotNone(sat_rep.witness_assignment)
        assert sat_rep.witness_assignment is not None
        self.assertTrue(c_veto.predicate(sat_rep.witness_assignment))
        self.assertTrue(c_low.predicate(sat_rep.witness_assignment))

        unsat_rep = AssumeGuaranteeContractEngine(vars_, [c_veto, c_low, c_mid, c_irrelevant, c_empty_linear]).check_feasibility()
        self.assertFalse(unsat_rep.satisfiable)
        self.assertEqual(set(unsat_rep.minimal_unsat_core), {"C_REG_VETO", "C_COST", "C_ID"})
        self.assertIn("C_COST", unsat_rep.pareto_dcp_menu[0].title)
        self.assertTrue(all("C_REG_VETO" not in o.title for o in unsat_rep.pareto_dcp_menu))

    def test_high_dimensional_7d_variables_do_not_oom(self) -> None:
        # 25^7 = 6.1 billion nominal tensor points -> bounded sampler caps at <= 50k points cleanly!
        vars_7d = [DesignVariable(name=f"v{i}", lower=0.0, upper=1.0, grid_points=25) for i in range(7)]
        c1 = FormalContract(
            contract_id="C_NONLIN",
            owner_lane="rf",
            bound_kind="GEOMETRIC_PACKING",
            description="sum <= 3.5",
            predicate=lambda e: sum(e.values()) <= 3.5,
        )
        rep = AssumeGuaranteeContractEngine(vars_7d, [c1], max_sample_points=10_000).check_feasibility()
        self.assertTrue(rep.satisfiable)
        assert rep.witness_assignment is not None
        self.assertTrue(c1.predicate(rep.witness_assignment))

    def test_ohmic_ir_drop_and_chu_harrington_circumsphere_vs_planar_bounds(self) -> None:
        ohmic = build_ohmic_ir_drop_necessary_contract(
            v_pmic_min_v=0.985, i_burst_a=1.4, trace_length_mm=20.0, v_soc_min_v=0.950
        )
        self.assertFalse(ohmic.predicate({"power_trace_width_mm": 0.10}))
        self.assertTrue(ohmic.predicate({"power_trace_width_mm": 4.00}))

        # Pure free-space circumsphere ceiling must be >= 65% for 16.5 x 6.5 x 1.2 mm at 2.44 GHz
        eta_freespace = chu_harrington_efficiency_ceiling(
            freq_ghz=2.44, box_len_mm=16.5, box_wid_mm=6.5, z_clearance_mm=1.2, planar_ground_cavity=False
        )
        eta_cavity_thin = chu_harrington_efficiency_ceiling(
            freq_ghz=2.44, box_len_mm=16.5, box_wid_mm=6.5, z_clearance_mm=1.2, planar_ground_cavity=True
        )
        eta_cavity_thick = chu_harrington_efficiency_ceiling(
            freq_ghz=2.44, box_len_mm=16.5, box_wid_mm=6.5, z_clearance_mm=2.5, planar_ground_cavity=True
        )
        self.assertGreater(eta_freespace, 0.65)
        self.assertLess(eta_cavity_thin, eta_cavity_thick)
        self.assertLessEqual(eta_cavity_thick, eta_freespace)


class TestMVCCAndSpatialHaloMerkle(unittest.TestCase):
    def _make_workspace(self) -> tuple[MVCCWorkspace, MerkleNodeSubscription]:
        board = PCBGeometry(
            board_id="B1",
            board_outline_mm=(30.0, 20.0),
            stackup=[StackupLayer(name="Core", kind="dielectric", thickness_mm=0.2, material="FR4", er=4.25)],
            planes=[PlaneZone(zone_id="G1", net_name="GND", layer="In1.Cu", x_min_mm=0, y_min_mm=0, x_max_mm=30, y_max_mm=20)],
            traces=[
                TraceSegment(net_name="RF1", layer="F.Cu", x1_mm=20.0, y1_mm=10.0, x2_mm=28.0, y2_mm=10.0, width_mm=0.35, is_rf=True),
                TraceSegment(net_name="USB_DP", layer="F.Cu", x1_mm=2.0, y1_mm=18.0, x2_mm=8.0, y2_mm=18.0, width_mm=0.25, is_high_speed=True),
            ],
        )
        ir = HardwareIR(
            project_id="MVCCTest",
            spatial_boxes=[
                BoundingBox3D(
                    box_id="BATT",
                    owner_lane="wired_sipi",
                    permission=SurfacePermission.B_SURFACE_NEGOTIABLE,
                    x_min_mm=1.0, y_min_mm=1.0, z_min_mm=0.0, x_max_mm=10.0, y_max_mm=10.0, z_max_mm=4.0,
                )
            ],
            boards={"B1": board},
        )
        layers = LCGLayerStack()
        layers.set_l1_architecture(stub_defaults={"substrate.dk": 4.25, "led.r_ohm": 1000.0})
        ws = MVCCWorkspace(ir, layers)
        sub = MerkleNodeSubscription(node_id="rf_em", board_id="B1", target_nets=["RF1"], halo_radius_mm=3.5)
        return ws, sub

    def test_concurrent_3way_branch_merge_preserves_both_lanes_and_frozen_locks(self) -> None:
        ws, _ = self._make_workspace()
        br_rf = ws.fork_branch("br_rf", from_branch="main")
        br_mech = ws.fork_branch("br_mech", from_branch="main")

        # Branch 1 (RF) writes rf_lane opinion, freezes USB_LOCK, commits & merges to main
        br_rf.layers.write_l2_opinion("rf_lane", {"rf.match_l_nh": 3.6}, author="RF")
        br_rf.blackboard.freeze_golden_zone("USB_LOCK", "B1", ["USB_DP"], actor="SI")
        ws.commit("br_rf", author="RF", message="Add RF match & freeze USB_LOCK")
        ws.merge_branch("br_rf", "main", author="CTO")

        # Branch 2 (Mech) concurrently writes mech_lane opinion & adds a LED trace, commits & merges to main
        br_mech.layers.write_l2_opinion("mech_lane", {"mech.wall_mm": 1.5}, author="Mech")
        br_mech.ir.boards["B1"].traces.append(
            TraceSegment(net_name="LED1", layer="B.Cu", x1_mm=1.0, y1_mm=1.0, x2_mm=3.0, y2_mm=1.0, width_mm=0.15)
        )
        ws.commit("br_mech", author="Mech", message="Add mechanical wall & LED trace")
        merge_commit = ws.merge_branch("br_mech", "main", author="CTO")

        main_br = ws.get_branch("main")
        composed = main_br.layers.compose()
        self.assertEqual(composed["rf.match_l_nh"], 3.6)
        self.assertEqual(composed["mech.wall_mm"], 1.5)
        self.assertIn("USB_LOCK", main_br.blackboard.frozen_zones)
        self.assertEqual(len(merge_commit.parent_commit_ids), 2)

        # Conflicting write-write on the same key must raise MergeConflictError!
        c1 = ws.fork_branch("c1", "main")
        c2 = ws.fork_branch("c2", "main")
        c1.layers.write_l2_opinion("rf_lane", {"rf.match_l_nh": 4.7}, author="RF1")
        ws.commit("c1", author="RF1", message="4.7nH")
        ws.merge_branch("c1", "main")
        c2.layers.write_l2_opinion("rf_lane", {"rf.match_l_nh": 2.2}, author="RF2")
        ws.commit("c2", author="RF2", message="2.2nH")
        with self.assertRaises(MergeConflictError):
            ws.merge_branch("c2", "main")

        # Repeated uncommitted merges from the same feature branch must succeed cleanly!
        inc = ws.fork_branch("inc_branch", "main")
        inc.layers.write_l2_opinion("inc_lane", {"inc.step": 1}, author="Dev")
        ws.merge_branch("inc_branch", "main")
        inc.layers.write_l2_opinion("inc_lane", {"inc.step": 2}, author="Dev")
        ws.merge_branch("inc_branch", "main")
        self.assertEqual(ws.get_branch("main").layers.compose()["inc.step"], 2)

    def test_mvcc_frozen_zone_violation_blocked(self) -> None:
        ws, _ = self._make_workspace()
        ws.get_branch("main").blackboard.freeze_golden_zone("RF_LOCK", "B1", ["RF1"], actor="RF")
        b_bad = ws.fork_branch("exp/illegal-rf-nudge")
        b_bad.ir.boards["B1"].traces[0].y2_mm += 0.2
        with self.assertRaises(FrozenZoneViolationError):
            ws.commit("exp/illegal-rf-nudge", author="Rogue", message="Nudged frozen RF trace")

    def test_spatial_halo_merkle_covers_via_pads_outline_components_3d_z_and_diagonal_traces(self) -> None:
        ws, sub = self._make_workspace()
        br = ws.get_branch("main")
        cache = SpatialHaloMerkleCache()
        # RF1 is (20..28, 10) width 0.35; halo_radius=3.5 -> rect_2d = [16.325, 6.325, 31.675, 13.675], z=[-3.5, 3.7]

        r1 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 1})
        self.assertFalse(r1.cache_hit)

        # 1. Far-away component + diagonal trace whose AABB overlaps [16.325, 6.325] corner while segment stays outside!
        # Segment from (13.0, 8.0) to (18.0, 3.0): AABB is [13..18, 3..8] which overlaps [16.325.., 6.325..]!
        # Wait: at x=16.325 on line x+y=21, y = 4.675 < 6.325! Closest distance to corner (16.325, 6.325) is (16.325+6.325-21)/sqrt(2) = 1.167 mm > width/2 (0.10 mm)!
        br.ir.components.append(
            ComponentSpec(
                refdes="R_FAR", mpn="RC0402FR-071KL", board_id="B1", footprint_name="R_0402",
                pin_count=2, position_mm=(2.0, 2.0), height_mm=0.35,
            )
        )
        br.ir.boards["B1"].traces.append(
            TraceSegment(net_name="DIAG_OUTSIDE", layer="F.Cu", x1_mm=13.0, y1_mm=8.0, x2_mm=18.0, y2_mm=3.0, width_mm=0.20)
        )
        # Also add a 3D box at X/Y=(22,10) directly above RF1, but Z=[20.0, 25.0] far outside 3D Z halo [-3.5, 3.7]!
        br.ir.spatial_boxes.append(
            BoundingBox3D(
                box_id="HIGH_LID_FAR_Z", owner_lane="industrial_design",
                x_min_mm=20.0, y_min_mm=8.0, z_min_mm=20.0, x_max_mm=26.0, y_max_mm=12.0, z_max_mm=25.0,
            )
        )
        r2 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 2})
        self.assertTrue(r2.cache_hit, "Diagonal outside segment, far-Z box, or far component falsely invalidated cache!")

        # 2. Place a via inside halo, then enlarge ONLY its pad_mm (0.45 -> 1.50 mm) -> MUST invalidate!
        br.ir.boards["B1"].vias.append(Via(net_name="GND", x_mm=22.0, y_mm=12.0, drill_mm=0.25, pad_mm=0.45))
        r3 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 3})
        self.assertFalse(r3.cache_hit)
        br.ir.boards["B1"].vias[-1].pad_mm = 1.50
        r4 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 4})
        self.assertFalse(r4.cache_hit, "Enlarging via pad_mm inside RF halo failed to invalidate Merkle digest!")

        # 3. Place a tall capacitor component inside RF halo -> MUST invalidate!
        br.ir.components.append(
            ComponentSpec(
                refdes="C_TALL", mpn="T520B107M004ATE025", board_id="B1", footprint_name="Kemet_B",
                pin_count=2, position_mm=(22.0, 11.0), height_mm=2.1,
            )
        )
        r5 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 5})
        self.assertFalse(r5.cache_hit, "Placing tall capacitor inside RF halo failed to invalidate Merkle digest!")

        # 3b. Adding an unplaced component (position_mm=None) cannot be proven outside halo -> MUST invalidate!
        br.ir.components.append(
            ComponentSpec(
                refdes="SHIELD_UNPLACED", mpn="EMI_CAN_10x10", board_id="B1", footprint_name="CAN_10x10",
                pin_count=4, position_mm=None,
            )
        )
        r5b = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": "5b"})
        self.assertFalse(r5b.cache_hit, "Adding unplaced component (position_mm=None) failed to invalidate Merkle digest!")

        # 4. Shrink PCB board_outline_mm -> MUST invalidate!
        br.ir.boards["B1"].board_outline_mm = (28.5, 20.0)
        r6 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 6})
        self.assertFalse(r6.cache_hit, "Shrinking board_outline_mm failed to invalidate Merkle digest!")

        # 5. Attach L3 VNA Dk shift -> invalidate; detach -> hit r6 cache!
        br.layers.attach_l3_calibration("vna", {"substrate.dk": 4.42})
        r7 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 7})
        self.assertFalse(r7.cache_hit)
        br.layers.detach_l3_calibration("vna")
        r8 = cache.evaluate_or_skip(br.ir, br.layers, sub, lambda: {"run": 8})
        self.assertTrue(r8.cache_hit)
        self.assertEqual(r8.result_payload["run"], 6)


class TestBroadbandAllQuadrantRFMatchingAndSolver(unittest.TestCase):
    def test_e24_decade_rollover_and_sweep_independent_0hz_safe_solver(self) -> None:
        self.assertEqual(snap_to_e24(9.95), 10.0)
        self.assertEqual(snap_to_e24(0.99), 1.0)

        solver = RefPythonRFAdapter()
        elems = [{"kind": "series_C", "value_pf": 1.2, "q_factor": 80.0}]
        r_narrow = solver.run_simulation(
            SimulationRequest(
                request_id="n", fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC, analysis_type="rf_matching_sp",
                freq_ghz=[2.44], parameters={"target_freq_ghz": 2.44, "elements": elems},
            )
        )
        r_wide_with_dc = solver.run_simulation(
            SimulationRequest(
                request_id="w", fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC, analysis_type="rf_matching_sp",
                freq_ghz=[0.0, 1.0, 2.44, 10.0], parameters={"target_freq_ghz": 2.44, "elements": elems},
            )
        )
        self.assertAlmostEqual(
            r_narrow.metrics["s11_at_target_db"],
            r_wide_with_dc.metrics["s11_at_target_db"],
            places=5,
        )
        self.assertGreaterEqual(r_narrow.metrics["dissipative_loss_db"], 0.0)

        # Also test 0 Hz DC point with detuned_enclosure_antenna load (zero NaNs / divide-by-zero!)
        import math
        import warnings
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            r_ant_dc = solver.run_simulation(
                SimulationRequest(
                    request_id="ant_dc", fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC, analysis_type="rf_matching_sp",
                    freq_ghz=[0.0, 2.44],
                    parameters={"target_freq_ghz": 2.44, "elements": elems, "load_model": {"kind": "detuned_enclosure_antenna"}},
                )
            )
            self.assertEqual(len(caught), 0, f"Unexpected warnings at 0 Hz: {[str(w.message) for w in caught]}")
            self.assertTrue(all(math.isfinite(re) and math.isfinite(im) for re, im in r_ant_dc.s11_complex))

    def test_all_four_quadrants_plus_low_r_inductive_converge_with_mc_yield(self) -> None:
        solver = RefPythonRFAdapter()
        ir = HardwareIR(project_id="AllQuad")
        cases = [
            ("q_low_r_cap", 21.0, -34.0),
            ("q_low_r_ind", 21.0, 34.0),
            ("q_very_low_r_ind", 5.0, 14.0),
            ("q_high_r_ind", 115.0, 65.0),
            ("q_high_r_cap", 115.0, -65.0),
        ]
        for label, r_ohm, x_ohm in cases:
            node = RFMatchingNode(
                solver=solver,
                target_freq_ghz=2.44,
                band_ghz=(2.40, 2.4835),
                s11_target_db=-15.0,
                load_model={"kind": "constant_complex", "r_ohm": r_ohm, "x_ohm": x_ohm},
                mc_trials=250,
                min_yield_pct=95.0,
            )
            _, _, verd = node.run_single_cycle(ir)
            self.assertTrue(verd.passed, f"{label} ({r_ohm}{x_ohm:+}j) failed: {verd.violations} | metrics={verd.metrics}")

    def test_lcg_self_test_example_script_runs_cleanly(self) -> None:
        demo_path = REPO_ROOT / "examples" / "run_lcg_demo.py"
        spec = importlib.util.spec_from_file_location("run_lcg_demo", demo_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.main(), 0)


if __name__ == "__main__":
    unittest.main()
