"""Regression tests: a PASS must be backed by evidence, and no state may be lost silently."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from adapters.base import SimulationRequest
from adapters.generic_mcp_byos.mcp_bridge import ExternalSIPIMCPAdapter
from gate_helpers import passing_evidence
from harness import mvcc_merkle_dag as mvcc
from harness.blackboard import FrozenZoneViolationError, TypedPhysicalBlackboard
from harness.constitution import ConstitutionalArbiter
from harness.ipd_scheduler import GateAttestation, IPDGate, IPDScheduler
from harness.lcg_layers import LCGLayerStack
from harness.mvcc_merkle_dag import MergeConflictError, MerkleNodeSubscription, MVCCWorkspace, SpatialHaloMerkleCache
from harness.smt_contracts import AssumeGuaranteeContractEngine, DesignVariable, FeasibilityStatus, FormalContract
from harness.tov_node_base import VerificationVerdict
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from nodes.magnetics_3d import Magnetics3DNode
from nodes.power_electronics import PowerElectronicsNode
from nodes.thermal_cfd import ThermalCFDNode
from schemas.constitution import ConstitutionPolicy
from schemas.hardware_ir import (
    BoundingBox3D,
    EMRFPort,
    FeedbackSenseCheck,
    FidelityLevel,
    HardwareIR,
    IsolationMoat,
    MagneticAssembly,
    PCBGeometry,
    PlaneZone,
    SurfacePermission,
    ThermalProperty,
    TraceSegment,
    Via,
)
from schemas.state_manifest import GateTrafficLight
from schemas.verification import VerificationStatus


def _box(box_id: str, x: float = 0.0, permission: SurfacePermission = SurfacePermission.B_SURFACE_NEGOTIABLE) -> BoundingBox3D:
    return BoundingBox3D(
        box_id=box_id, owner_lane=f"lane_{box_id}", permission=permission,
        x_min_mm=x, y_min_mm=0, z_min_mm=0, x_max_mm=x + 1, y_max_mm=1, z_max_mm=1,
    )


def _trace(net: str = "RF") -> TraceSegment:
    return TraceSegment(net_name=net, layer="F.Cu", x1_mm=0, y1_mm=0, x2_mm=5, y2_mm=0, width_mm=0.2)


def _via() -> Via:
    return Via(net_name="RF", x_mm=0, y_mm=0, drill_mm=0.2, pad_mm=0.4, antipad_clearance_mm=0.3)


def _plane() -> PlaneZone:
    return PlaneZone(zone_id="g", net_name="GND", layer="In1.Cu", x_min_mm=-1, y_min_mm=-1, x_max_mm=9, y_max_mm=9)


def _magnetic() -> MagneticAssembly:
    return MagneticAssembly(refdes="T1", core_geometry="EQ22", ae_mm2=78.5, primary_turns=21, secondary_turns=6, target_lm_uh=120)


def _rf_board_ir() -> HardwareIR:
    return HardwareIR(project_id="p", boards={"MAIN": PCBGeometry(traces=[_trace()], vias=[_via()], planes=[_plane()])})


class TestVerdictHonesty(unittest.TestCase):
    def test_closed_form_nodes_report_l1(self) -> None:
        ir = HardwareIR(project_id="p", magnetics=[_magnetic()])
        for node in (Magnetics3DNode(), PowerElectronicsNode(), ThermalCFDNode()):
            verdict = node.run_single_cycle(ir, topology_step=1)[2]
            self.assertEqual(verdict.fidelity, FidelityLevel.L1_CALIBRATED_SCHEMATIC, node.node_id)

    def test_passing_l3_verdict_needs_artifacts(self) -> None:
        with self.assertRaises(ValidationError):
            VerificationVerdict(node_id="n", fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF, passed=True)
        VerificationVerdict(node_id="n", fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF, passed=True, artifact_paths=["a.s2p"])

    def test_thermal_node_rejects_design_hotter_than_its_inputs(self) -> None:
        ir = HardwareIR(project_id="p", thermal_props=[ThermalProperty(refdes_or_zone="U1", tdp_w=500)])
        self.assertFalse(ThermalCFDNode().run_single_cycle(ir, topology_step=1)[2].passed)


class TestGates(unittest.TestCase):
    def setUp(self) -> None:
        self.sched = IPDScheduler(TypedPhysicalBlackboard(HardwareIR(project_id="p")), enabled_lanes=["dfm_bom"])

    def test_bare_true_and_wrong_report_are_rejected(self) -> None:
        for evidence in (True, passing_evidence("stubs_released")):
            with self.assertRaises(TypeError):
                self.sched.record_gate_check(IPDGate.G0_FACT_AND_FAB, "fab_capability_lock", evidence)
        with self.assertRaises(ValidationError):
            GateAttestation(attested_by=" ", evidence_ref="x")

    def test_empty_design_cannot_leave_g0(self) -> None:
        report = run_g0_datasheet_forensic_lock(self.sched.bb.ir)
        self.assertFalse(self.sched.record_gate_check(IPDGate.G0_FACT_AND_FAB, "datasheet_forensic_lock", report))
        with self.assertRaises(RuntimeError):
            self.sched.advance_gate(IPDGate.TR0_STUB_RELEASE)

    def test_rollback_cannot_move_forward(self) -> None:
        with self.assertRaises(ValueError):
            self.sched.rollback_to(IPDGate.TR4_YIELD_AND_DCP, "x")
        self.assertEqual(self.sched.current_gate, IPDGate.G0_FACT_AND_FAB)

    def test_dirty_disabled_lane_does_not_stall_tr2(self) -> None:
        self.sched.current_gate = IPDGate.TR2_SPECULATIVE_OPT
        self.sched.bb.dirty_lanes = {"industrial_design"}
        self.assertEqual(self.sched.next_runnable_lanes(), ["dfm_bom"])


class TestNoVacuousPass(unittest.TestCase):
    def test_empty_board_is_incomplete(self) -> None:
        report = run_post_layout_pathology_scan(PCBGeometry())
        self.assertFalse(report.passed)
        self.assertEqual(report.status, VerificationStatus.INCOMPLETE)

    def test_unmeasured_rule_is_a_violation(self) -> None:
        policy = ConstitutionPolicy.model_validate(
            {"articles": [{"id": "A", "name": "n", "title": "t", "priority": 1,
                           "hard_rules": [{"rule_id": "R", "metric": "eirp_dbm", "operator": "<=", "limit": 20}]}]}
        )
        arbiter = ConstitutionalArbiter(policy)
        self.assertEqual(len(arbiter.audit_metrics({})), 1)
        self.assertEqual(len(arbiter.audit_metrics({"eirp_dBm": 10})), 1)
        self.assertEqual(arbiter.audit_metrics({"eirp_dbm": 10}), [])

    def test_constitution_typos_are_rejected(self) -> None:
        article = {"id": "A", "name": "n", "title": "t", "priority": 1}
        with self.assertRaises(ValidationError):
            ConstitutionPolicy.model_validate({"articles": [{**article, "vetoPower": True}]})
        with self.assertRaises(ValidationError):
            ConstitutionPolicy.model_validate(
                {"articles": [article], "arbitration_policies": [
                    {"conflict_type": "c", "parties": [], "winning_article": "TYPO", "resolution_strategy": "DENY", "description": ""}]}
            )

    def _sipi(self, reply) -> VerificationStatus:
        request = SimulationRequest(
            request_id="r", fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF, analysis_type="3d_ac_pdn", full_odb_path="b.tgz"
        )
        return ExternalSIPIMCPAdapter(mcp_invoker=reply).run_simulation(request).status

    def test_sipi_adapter_checks_physics_and_survives_transport_errors(self) -> None:
        good = {"success": True, "metrics": {"max_impedance_ohm": 0.01}, "max_singular_value": 0.99,
                "max_reciprocity_error": 0.0, "mesh_delta_s": 0.01}

        def _down(*_args):
            raise TimeoutError("down")

        self.assertEqual(self._sipi(lambda *_: good), VerificationStatus.PASS)
        self.assertEqual(self._sipi(lambda *_: {**good, "max_singular_value": 5.0}), VerificationStatus.FAIL)
        self.assertEqual(self._sipi(lambda *_: {**good, "mesh_delta_s": None}), VerificationStatus.INCOMPLETE)
        self.assertEqual(self._sipi(_down), VerificationStatus.FAIL)

    def test_incomplete_monotone_map_is_not_proof_of_unsat(self) -> None:
        engine = AssumeGuaranteeContractEngine(
            [DesignVariable(name="x", lower=0, upper=10), DesignVariable(name="y", lower=0, upper=10)],
            [FormalContract(contract_id="c", owner_lane="l", bound_kind="BUDGET_ARITHMETIC", description="",
                            predicate=lambda e: e["x"] + e["y"] >= 15, monotone_directions={"x": "non_decreasing"})],
        )
        self.assertNotEqual(engine.check_feasibility().status, FeasibilityStatus.UNSAT)


class TestFrozenZones(unittest.TestCase):
    def test_frozen_box_cannot_be_overwritten(self) -> None:
        bb = TypedPhysicalBlackboard(HardwareIR(project_id="p", spatial_boxes=[_box("z", permission=SurfacePermission.FROZEN_GOLDEN_ZONE)]))
        with self.assertRaises(FrozenZoneViolationError):
            bb.register_spatial_box(_box("z", x=99), "rogue")

    def test_unknown_net_and_silent_refreeze_are_rejected(self) -> None:
        bb = TypedPhysicalBlackboard(_rf_board_ir())
        with self.assertRaises(ValueError):
            bb.freeze_golden_zone("z", "MAIN", ["RF_TYPO"], "a")
        bb.freeze_golden_zone("z", "MAIN", ["RF"], "a")
        bb.ir.boards["MAIN"].traces[0].width_mm = 0.5
        with self.assertRaises(FrozenZoneViolationError):
            bb.freeze_golden_zone("z", "MAIN", ["RF"], "a")

    def test_lock_covers_antipad_and_ground_reference_only_under_the_net(self) -> None:
        def _antipad(board):
            board.vias[0].antipad_clearance_mm = 0.0

        def _drop_ground(board):
            board.planes.clear()

        def _grow_elsewhere(board):
            board.planes[0].x_max_mm = 40

        for mutate, trips in ((_antipad, True), (_drop_ground, True), (_grow_elsewhere, False)):
            bb = TypedPhysicalBlackboard(_rf_board_ir())
            bb.freeze_golden_zone("z", "MAIN", ["RF"], "a")
            mutate(bb.ir.boards["MAIN"])
            self.assertEqual(bool(bb.audit_frozen_zones(raise_on_violation=False)), trips, mutate.__name__)


class TestMerge(unittest.TestCase):
    def test_every_list_field_has_a_merge_key(self) -> None:
        for model, keys in ((HardwareIR, mvcc._IR_LIST_KEYS), (PCBGeometry, mvcc._BOARD_LIST_KEYS)):
            instance = model(project_id="p") if model is HardwareIR else model()
            lists = {n for n in model.model_fields if isinstance(getattr(instance, n), list)}
            self.assertEqual(lists, set(keys), model.__name__)

    def test_source_side_fields_survive_a_two_sided_merge(self) -> None:
        ws = MVCCWorkspace(HardwareIR(project_id="p", boards={"MAIN": PCBGeometry()}))
        src = ws.fork_branch("f").ir
        src.magnetics.append(_magnetic())
        src.boards["MAIN"].isolation_moats.append(IsolationMoat(moat_id="m", x_min_mm=0, y_min_mm=0, x_max_mm=7, y_max_mm=9))
        src.boards["MAIN"].feedback_sense_checks.append(FeedbackSenseCheck(regulator_ref="U1", feedback_net="FB"))
        ws.get_branch("main").ir.boards["MAIN"].traces.append(_trace())
        ws.merge_branch("f")
        merged = ws.get_branch("main").ir
        board = merged.boards["MAIN"]
        self.assertEqual([len(x) for x in (merged.magnetics, board.isolation_moats, board.feedback_sense_checks, board.traces)], [1] * 4)

    def test_dirty_flags_and_pending_decision_survive(self) -> None:
        ws = MVCCWorkspace(HardwareIR(project_id="p", spatial_boxes=[_box("a"), _box("b", x=5)]))
        src = ws.fork_branch("f").blackboard
        src.update_b_surface_box("a", _box("a", x=4.5), "act")
        src.raise_dcp_decision("needs a human", [], "act")
        ws.merge_branch("f")
        main = ws.get_branch("main").blackboard
        self.assertEqual((set(main.dirty_boxes), main.dirty_lanes, main.pending_dcp_prompt), ({"b"}, {"lane_b"}, "needs a human"))

        fix = ws.fork_branch("fix").blackboard
        fix.clear_dirty_box("b", "act")
        ws.merge_branch("fix")
        self.assertEqual((main.dirty_boxes, main.dirty_lanes), ({}, set()))

    def test_green_is_revoked_when_the_merged_design_was_never_verified(self) -> None:
        ws = MVCCWorkspace(HardwareIR(project_id="p", boards={"MAIN": PCBGeometry()}))
        src, main = ws.fork_branch("f"), ws.get_branch("main")
        for branch, lane in ((src, "rf"), (main, "pi")):
            branch.ir.boards["MAIN"].traces.append(_trace(lane))
            branch.blackboard.update_lane_status(lane, GateTrafficLight.GREEN)
        ws.merge_branch("f")
        self.assertEqual({lm.status for lm in main.blackboard.lane_manifests.values()}, {GateTrafficLight.YELLOW})

    def test_fast_forward_keeps_green(self) -> None:
        ws = MVCCWorkspace(HardwareIR(project_id="p", boards={"MAIN": PCBGeometry()}))
        src = ws.fork_branch("f")
        src.ir.boards["MAIN"].traces.append(_trace())
        src.blackboard.update_lane_status("rf", GateTrafficLight.GREEN)
        ws.merge_branch("f")
        self.assertEqual(ws.get_branch("main").blackboard.lane_manifests["rf"].status, GateTrafficLight.GREEN)

    def test_conflicting_decisions_raise(self) -> None:
        ws = MVCCWorkspace(HardwareIR(project_id="p"))
        ws.fork_branch("f").blackboard.raise_dcp_decision("A?", [], "x")
        ws.get_branch("main").blackboard.raise_dcp_decision("B?", [], "x")
        with self.assertRaises(MergeConflictError):
            ws.merge_branch("f")


class TestCacheKey(unittest.TestCase):
    def test_every_field_is_classified(self) -> None:
        ir_groups = (mvcc.IR_FIELDS_HASHED_AS_GEOMETRY, mvcc.IR_FIELDS_HASHED_AS_INPUTS, mvcc.IR_FIELDS_NOT_HASHED)
        board_groups = (mvcc.BOARD_FIELDS_HASHED, mvcc.BOARD_FIELDS_NOT_HASHED)
        for model, groups in ((HardwareIR, ir_groups), (PCBGeometry, board_groups)):
            self.assertEqual(sorted(f for g in groups for f in g), sorted(model.model_fields), model.__name__)

    def test_solver_inputs_change_the_key(self) -> None:
        def _ir() -> HardwareIR:
            ir = _rf_board_ir()
            ir.magnetics.append(_magnetic())
            ir.em_rf_ports.append(EMRFPort(port_id="p", net_name="RF", freq_min_ghz=2, freq_max_ghz=3, structure_kind="sub6_lumped_matching"))
            return ir

        def _key(ir: HardwareIR, **kw) -> str:
            sub = MerkleNodeSubscription(node_id="n", board_id="MAIN", target_nets=["RF"], **kw)
            return SpatialHaloMerkleCache.compute_digest(ir, LCGLayerStack(), sub)[0]

        base = _key(_ir())
        self.assertEqual(base, _key(_ir()))
        self.assertNotEqual(base, _key(_ir(), solver_input_digest="x"))
        mutations = {
            "antipad": lambda ir: setattr(ir.boards["MAIN"].vias[0], "antipad_clearance_mm", 0.0),
            "magnetics": lambda ir: setattr(ir.magnetics[0], "ae_mm2", 10.0),
            "port impedance": lambda ir: setattr(ir.em_rf_ports[0], "z0_ohm", 75.0),
            "moat": lambda ir: ir.boards["MAIN"].isolation_moats.append(
                IsolationMoat(moat_id="m", x_min_mm=0, y_min_mm=0, x_max_mm=1, y_max_mm=1)),
        }
        for name, mutate in mutations.items():
            ir = _ir()
            mutate(ir)
            self.assertNotEqual(base, _key(ir), name)


if __name__ == "__main__":
    unittest.main()
