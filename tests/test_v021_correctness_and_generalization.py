"""Regression tests for PhyHarness v0.2.1 correctness, generalization & vendor-neutrality.

Codifies all 12 independent-review counterexamples into deterministic unit tests
(unittest & pytest compatible).
"""

from __future__ import annotations

import unittest
from pathlib import Path

from adapters.base import SimulationRequest, SimulationResult
from adapters.ref_python_skrf import RefPythonRFAdapter
from gate_helpers import passing_evidence
from harness.backtracking_router import BacktrackingRouter, FailureContext
from harness.blackboard import TypedPhysicalBlackboard
from harness.ipd_scheduler import IPDGate, IPDScheduler
from harness.lcg_layers import LCGLayerStack
from harness.mvcc_merkle_dag import (
    MVCCWorkspace,
    MergeConflictError,
    MerkleNodeSubscription,
    SpatialHaloMerkleCache,
)
from harness.smt_contracts import (
    AssumeGuaranteeContractEngine,
    DesignVariable,
    FeasibilityStatus,
    FormalContract,
)
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.g0_fab_capability_lock import run_g0_fab_capability_lock
from hooks.g5_fab_release_dfm_parity import run_g5_fab_release_dfm_parity
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from hooks.pre_solver_hygiene import run_post_solver_sanity_check
from nodes.erc_semantic import run_semantic_erc_audit
from nodes.wired_sipi import evaluate_burst_ir_pvt_corners
from profiles import load_profile
from schemas.hardware_ir import (
    ComponentSpec,
    EMRFPort,
    ElectricalPin,
    FidelityLevel,
    HardwareIR,
    NetRole,
    PCBGeometry,
    PlaneZone,
    TraceSegment,
)
from schemas.risk_compromise_ledger import RiskCompromiseLedger
from schemas.state_manifest import GateTrafficLight
from schemas.verification import VerificationStatus

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestV021CorrectnessAndGeneralization(unittest.TestCase):
    def test_p0_1_solver_capability_negotiation_rejects_unsupported_l3_dc_ir(self) -> None:
        solver = RefPythonRFAdapter()
        res = solver.run_simulation(
            SimulationRequest(
                request_id="ir_mismatch",
                fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
                analysis_type="3d_dc_ir",
            )
        )
        self.assertFalse(res.success)
        self.assertEqual(res.status, VerificationStatus.BLOCKED)
        self.assertEqual(res.metrics, {})
        self.assertIn("Capability mismatch", res.error_message or "")

        # Also rejects unsupported analysis_type even at supported fidelity L1
        res2 = solver.run_simulation(
            SimulationRequest(
                request_id="ir_l1",
                fidelity=FidelityLevel.L1_CALIBRATED_SCHEMATIC,
                analysis_type="3d_dc_ir",
            )
        )
        self.assertFalse(res2.success)
        self.assertEqual(res2.status, VerificationStatus.BLOCKED)

    def test_p0_2_anti_vacuous_pass_and_anti_nan_guards(self) -> None:
        empty_ir = HardwareIR(project_id="empty_check")
        g0 = run_g0_datasheet_forensic_lock(empty_ir)
        self.assertFalse(g0.passed)
        self.assertEqual(g0.status, VerificationStatus.INCOMPLETE)

        g5 = run_g5_fab_release_dfm_parity("MAIN")
        self.assertFalse(g5.passed)
        self.assertEqual(g5.status, VerificationStatus.INCOMPLETE)
        self.assertEqual(g5.checks_evaluated, 0)

        pvt = evaluate_burst_ir_pvt_corners(
            rail_name="V", v_nom_v=1.0, r_cu_25c_ohm=0.01, burst_current_a=1.0, temps_c=()
        )
        self.assertFalse(pvt.passed)
        self.assertEqual(pvt.status, VerificationStatus.INCOMPLETE)

        # Missing passivity/reciprocity -> INCOMPLETE
        z_missing = SimulationResult(
            request_id="sp", adapter_name="stub", fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF, success=True, mesh_delta_s=0.01
        )
        rep_missing = run_post_solver_sanity_check(z_missing, require_mesh_convergence=True)
        self.assertFalse(rep_missing.passed)
        self.assertEqual(rep_missing.status, VerificationStatus.INCOMPLETE)

        # NaN metrics -> INVALID
        z_nan = SimulationResult(
            request_id="sp",
            adapter_name="stub",
            fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
            success=True,
            mesh_delta_s=float("nan"),
            max_singular_value=float("nan"),
            max_reciprocity_error=float("nan"),
        )
        rep_nan = run_post_solver_sanity_check(z_nan, require_mesh_convergence=True)
        self.assertFalse(rep_nan.passed)
        self.assertEqual(rep_nan.status, VerificationStatus.INVALID)

        # RiskCompromiseLedger refuses PASS when PM / BOM / Frozen checks are unverified
        with self.assertRaises(ValueError):
            RiskCompromiseLedger(
                project_id="demo",
                revision="1",
                profile_name="pro_wireless_device",
                signoff_status="PASS",
                independent_critics_passed=["critic_1"],
                closest_fab_margins=[
                    dict(
                        feature_name="width",
                        actual_value="0.15",
                        fab_limit="0.10",
                        fab_tier="standard_quickturn",
                        margin_note="ok",
                    )
                ],
            )

    def test_p0_3_smt_three_state_unknown_and_strict_high_dim_sample_cap(self) -> None:
        # Narrow feasible black-box interval [0.100, 0.101] MUST NEVER falsely claim UNSAT!
        x = DesignVariable(name="x", lower=0.0, upper=1.0)
        c = FormalContract(
            contract_id="window",
            owner_lane="thermal",
            bound_kind="SPEC_REQUIREMENT",
            description="narrow feasible interval",
            predicate=lambda e: 0.100 <= e["x"] <= 0.101,
        )
        rep = AssumeGuaranteeContractEngine([x], [c]).check_feasibility()
        self.assertEqual(rep.status, FeasibilityStatus.UNKNOWN)
        self.assertIsNone(rep.satisfiable)
        self.assertEqual(rep.minimal_unsat_core, [])
        self.assertEqual(rep.pareto_dcp_menu, [])

        # 12D sample budget strictly capped at <= max_sample_points (never 2^12 = 4096!)
        vs = [DesignVariable(name=f"x{i}", lower=0.0, upper=1.0) for i in range(12)]
        eng = AssumeGuaranteeContractEngine(vs, [], max_sample_points=1000)
        _, actual_pts = eng._build_bounded_sample_env()
        self.assertLessEqual(actual_pts, 1000)

    def test_p0_4_full_board_sipi_merkle_cache_invalidates_on_component_move(self) -> None:
        ir = HardwareIR(project_id="cache_test")
        ir.boards["MAIN"] = PCBGeometry()
        ir.components = [
            ComponentSpec(refdes="C1", mpn="GRM155R61A106M", pin_count=2, footprint_name="0402", position_mm=(2.0, 2.0))
        ]
        cache = SpatialHaloMerkleCache()
        sub = MerkleNodeSubscription(node_id="pdn", board_id="MAIN", full_board_sipi=True)
        layers = LCGLayerStack()

        first = cache.evaluate_or_skip(ir, layers, sub, lambda: {"x": ir.components[0].position_mm[0]})
        ir.components[0].position_mm = (22.0, 2.0)
        second = cache.evaluate_or_skip(ir, layers, sub, lambda: {"x": ir.components[0].position_mm[0]})

        self.assertNotEqual(first.merkle_digest, second.merkle_digest)
        self.assertFalse(second.cache_hit)
        self.assertEqual(second.result_payload, {"x": 22.0})

    def test_p0_5_mvcc_concurrent_width_conflict_and_rollback_invalidates_gates(self) -> None:
        line = TraceSegment(
            net_name="DATA", layer="F.Cu", x1_mm=0.0, y1_mm=0.5, x2_mm=1.0, y2_mm=0.5, width_mm=0.10, is_high_speed=True
        )
        ws = MVCCWorkspace(HardwareIR(project_id="merge", boards={"MAIN": PCBGeometry(traces=[line])}))
        br = ws.fork_branch("B")
        ws.get_branch("main").ir.boards["MAIN"].traces[0].width_mm = 0.15
        br.ir.boards["MAIN"].traces[0].width_mm = 0.20

        with self.assertRaises(MergeConflictError):
            ws.merge_branch("B")

        # Scheduler rollback invalidates downstream evidence & lane sign-offs
        profile = load_profile("ultra_multiphysics")
        ir = HardwareIR(project_id="rb_test", profile_name="ultra_multiphysics")
        bb = TypedPhysicalBlackboard(ir)
        sched = IPDScheduler(bb, enabled_lanes=profile["enabled_lanes"])
        for gate, checks in [
            (IPDGate.TR0_STUB_RELEASE, ["datasheet_forensic_lock", "fab_capability_lock"]),
            (IPDGate.TR1_ARCH_LOCK, ["stubs_released"]),
            (IPDGate.TR2_SPECULATIVE_OPT, ["semantic_erc_passed"]),
        ]:
            for chk in checks:
                sched.record_gate_check(sched.current_gate, chk, passing_evidence(chk))
            sched.advance_gate(gate)

        # All 8 ultra_multiphysics lanes (including thermal, acoustics, optics_photonics) MUST be runnable!
        runnable = sched.next_runnable_lanes()
        self.assertEqual(set(runnable), set(profile["enabled_lanes"]))
        for lid in runnable:
            bb.update_lane_status(lid, GateTrafficLight.GREEN)
        sched.advance_gate(IPDGate.TR3_COEXISTENCE_GATE)
        sched.record_gate_check(sched.current_gate, "coexistence_passed", passing_evidence("coexistence_passed"))
        sched.advance_gate(IPDGate.TR4_YIELD_AND_DCP)

        sched.rollback_to(IPDGate.TR0_STUB_RELEASE, "design ECO")
        ok, _ = sched.can_advance(IPDGate.TR1_ARCH_LOCK)
        self.assertFalse(ok)

    def test_exact_analytical_split_plane_catches_no_plane_and_0p1mm_gap(self) -> None:
        line = TraceSegment(
            net_name="DATA", layer="F.Cu", x1_mm=0.0, y1_mm=0.5, x2_mm=1.0, y2_mm=0.5, width_mm=0.1, is_high_speed=True
        )
        rep_no_plane = run_post_layout_pathology_scan(PCBGeometry(traces=[line], planes=[]))
        self.assertFalse(rep_no_plane.passed)
        self.assertTrue(any(f.code == "SPLIT_PLANE_CROSS" for f in rep_no_plane.findings))

        gnd1 = PlaneZone(zone_id="1", net_name="GND", layer="In1.Cu", x_min_mm=0.0, x_max_mm=0.08, y_min_mm=0.0, y_max_mm=1.0)
        gnd2 = PlaneZone(zone_id="2", net_name="GND", layer="In1.Cu", x_min_mm=0.18, x_max_mm=1.0, y_min_mm=0.0, y_max_mm=1.0)
        rep_gap = run_post_layout_pathology_scan(PCBGeometry(traces=[line], planes=[gnd1, gnd2]))
        self.assertFalse(rep_gap.passed)
        self.assertTrue(any(f.code == "SPLIT_PLANE_CROSS" for f in rep_gap.findings))

    def test_multiboard_isolation_for_erc_and_fab_capability_lock(self) -> None:
        pins = [
            ElectricalPin(board_id="BOARD_A", refdes="U1", pin_number="1", pin_name="TX", net_name="TX", direction="OUT"),
            ElectricalPin(board_id="BOARD_B", refdes="U1", pin_number="1", pin_name="TX", net_name="TX", direction="OUT"),
        ]
        erc = run_semantic_erc_audit(HardwareIR(project_id="dual_board", electrical_pins=pins))
        self.assertTrue(erc.passed)
        self.assertEqual(erc.findings, [])

        # Board A is 64 GHz ImAg, Board B is low-speed ENIG -> Board A's 64 GHz port MUST NOT fail Board B!
        ir = HardwareIR(
            project_id="dual_fab",
            boards={
                "BOARD_A": PCBGeometry(board_id="BOARD_A", surface_finish="ImAg"),
                "BOARD_B": PCBGeometry(board_id="BOARD_B", surface_finish="ENIG"),
            },
            em_rf_ports=[
                EMRFPort(
                    board_id="BOARD_A",
                    port_id="P1",
                    net_name="RF_TX1",
                    freq_min_ghz=60.0,
                    freq_max_ghz=64.0,
                    structure_kind="mmwave_distributed_feed",
                )
            ],
        )
        fab = run_g0_fab_capability_lock(ir, locked_tier="precision_rf_hybrid")
        self.assertTrue(fab.passed)

    def test_domain_aware_backtracking_router_has_zero_rf_bias_on_thermal(self) -> None:
        ctx = FailureContext(
            lane_id="thermal", metric_name="junction_temp_c", measured_value=95.0, target_value=75.0, physical_limit_hit=True
        )
        act = BacktrackingRouter().decide(ctx)
        top_opt = act.dcp_options[0]
        self.assertNotIn("antenna", top_opt.title.lower())
        self.assertNotIn("rf", top_opt.summary.lower())
        self.assertIn("thermal", top_opt.title.lower())
        self.assertIsNone(top_opt.bom_delta_usd)

    def test_net_role_semantic_switching_node_detection_independent_of_name(self) -> None:
        board = PCBGeometry(
            board_id="CUSTOM_PWR",
            traces=[
                TraceSegment(
                    net_name="PHASE_1V0",
                    layer="F.Cu",
                    x1_mm=0.0,
                    y1_mm=0.0,
                    x2_mm=15.0,
                    y2_mm=0.0,
                    width_mm=0.4,
                    net_role=NetRole.SMPS_SWITCH_NODE,
                )
            ],
        )
        rep = run_post_layout_pathology_scan(board)
        self.assertFalse(rep.passed)
        self.assertTrue(any(f.code == "SW_NODE_DETOUR_OR_VIA" and f.net_name == "PHASE_1V0" for f in rep.findings))


if __name__ == "__main__":
    unittest.main()
