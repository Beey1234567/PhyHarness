"""PhyHarness v0.2 — Physics-Hardened Layered Contract Graph (LCG) Self-Test Demo.

Run locally in < 1 second with ZERO commercial EDA licenses:
    python examples/run_lcg_demo.py

Demonstrates all 6 integrated pillars:
  [1/6] OpenUSD Non-Destructive Layer Precedence (L0 Sacred Lock, L1 Bounds vs L2 Opinions, L3 VNA Hot-Swap)
  [2/6] Sub-Millisecond Assume-Guarantee Formal Deadlock Catch (Ohmic IR-Drop + Chu-Harrington MUS & Pareto Menu)
  [3/6] Git-Style MVCC Branching & 3D Coupling-Halo Content-Addressed Merkle Cache (Zero False Cache Hits)
  [4/6] G0 Primary-Source Forensic Lock & Post-Layout Geometric Pathology Scanner
  [5/6] 60 GHz Skip-L1 Funnel Routing & 2.44 GHz Broadband Parasitic-Aware E24 Matching + 500-Trial MC Yield
  [6/6] Remote Control-Plane StateManifest & Mandatory PASS_WITH_CONDITIONS Risk Ledger
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.ref_python_skrf import RefPythonRFAdapter
from harness.ipd_scheduler import IPDScheduler
from harness.lcg_layers import FieldBound, LCGLayerStack, SacredLayerViolationError
from harness.mvcc_merkle_dag import MerkleNodeSubscription, MVCCWorkspace, SpatialHaloMerkleCache
from harness.smt_contracts import (
    AssumeGuaranteeContractEngine,
    DesignVariable,
    FormalContract,
    build_ohmic_ir_drop_necessary_contract,
    chu_harrington_efficiency_ceiling,
)
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from nodes.rf_matching import RFMatchingNode
from schemas.hardware_ir import (
    ComponentSpec,
    EMRFPort,
    HardwareIR,
    PCBGeometry,
    PlaneZone,
    StackupLayer,
    TraceSegment,
    Via,
)
from schemas.risk_compromise_ledger import (
    FabMarginItem,
    ModelApproximation,
    OperatingConditionContract,
    RiskCompromiseLedger,
    SignoffStatus,
    UnverifiedPhysicsDomain,
)
from schemas.state_manifest import GateTrafficLight


def main() -> int:
    print("=" * 78)
    print(" PhyHarness v0.2 | Physics-Hardened Layered Contract Graph (LCG) Self-Test")
    print("=" * 78)

    # ------------------------------------------------------------------
    # [1/6] OpenUSD Non-Destructive Layer Precedence & VNA Sim-to-Real
    # ------------------------------------------------------------------
    print("\n[1/6] Testing G0 Sacred Locks & OpenUSD Non-Destructive Opinion Layers...")
    layers = LCGLayerStack()
    layers.lock_l0_sacred(
        {
            "sacred.id_a_surface.step_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "sacred.fab.min_trace_mm": 0.089,
        }
    )
    layers.set_l1_architecture(
        stub_defaults={"substrate.dk": 4.25, "antenna.z_clearance_mm": 1.2, "led.resistor_ohm": 1000.0},
        bounds=[
            FieldBound(key_path="substrate.dk", min_value=2.0, max_value=6.0, owner_article_id="ART-02"),
            FieldBound(key_path="antenna.z_clearance_mm", min_value=0.5, max_value=4.0, owner_article_id="ART-04"),
        ],
    )

    try:
        layers.write_l2_opinion("antenna_lane", {"sacred.id_a_surface.step_sha256": "TAMPERED"}, author="Antenna_Agent")
        raise AssertionError("Expected SacredLayerViolationError!")
    except SacredLayerViolationError as exc:
        print(f"  -> Blocked unauthorized A-surface tampering: {exc}")

    # L2 legitimately refines L1 stub default (unlike buggy L1>L2 dict shadowing!)
    layers.write_l2_opinion("rf_lane", {"rf.cpwg_gap_mm": 0.14}, author="RF_Agent")
    invalidated = layers.attach_l3_calibration("L3_VNA_Lot1_Cal", {"substrate.dk": 4.46})
    dk_cal, src_cal = layers.resolve_with_provenance("substrate.dk")
    layers.detach_l3_calibration("L3_VNA_Lot1_Cal")
    dk_nom, src_nom = layers.resolve_with_provenance("substrate.dk")
    assert dk_cal == 4.46 and dk_nom == 4.25
    print(f"  -> Hot-swap VNA Calibration: Dk={dk_cal} via {src_cal} (invalidated={sorted(invalidated)}) | Detached restore: Dk={dk_nom} ({src_nom})")

    # ------------------------------------------------------------------
    # [2/6] Sub-Millisecond Assume-Guarantee Formal Deadlock Pre-Check
    # ------------------------------------------------------------------
    print("\n[2/6] Running Sub-Millisecond Assume-Guarantee Formal Pre-Check (Pre-3D-EM)...")

    # 2A: Ohmic DC-IR burst lower-bound catch (REV7 0.10mm trace 1.4A burst collapse!)
    ir_engine = AssumeGuaranteeContractEngine(
        variables=[DesignVariable(name="power_trace_width_mm", lower=0.10, upper=5.00, unit="mm", grid_points=50)],
        contracts=[
            build_ohmic_ir_drop_necessary_contract(
                v_pmic_min_v=0.985,
                i_burst_a=1.40,
                trace_length_mm=18.0,
                copper_thickness_um=35.0,
                max_temp_c=85.0,
                v_soc_min_v=0.950,
            ),
            FormalContract(
                contract_id="C_ROUTING_CHANNEL_CAP",
                owner_lane="pcb_layout",
                article_id="ART-04",
                priority=50,
                bound_kind="GEOMETRIC_PACKING",
                description="Narrow escape channel caps power trace width <= 0.15 mm",
                relaxation_hint="Switch 1.0 V RF rail from narrow trace to full In2.Cu low-impedance polygon pour.",
                linear_coeffs={"power_trace_width_mm": 1.0},
                linear_rhs=0.15,
                predicate=lambda env: env["power_trace_width_mm"] <= 0.15,
            ),
        ],
    )
    ir_rep = ir_engine.check_feasibility()
    assert not ir_rep.satisfiable
    print(f"  -> [Catch-A: 1.4A Burst IR-Drop] UNSAT caught in {ir_rep.solve_time_ms:.3f} ms [{ir_rep.backend_used}] | MUS={ir_rep.minimal_unsat_core}")

    # 2B: Compact Antenna Z-Clearance x Chu-Harrington Ceiling x BOM Cap x Range Spec
    ant_engine = AssumeGuaranteeContractEngine(
        variables=[
            DesignVariable(name="z_clearance_mm", lower=0.8, upper=2.5, unit="mm", grid_points=18),
            DesignVariable(name="rf_bom_usd", lower=0.15, upper=1.00, unit="USD", grid_points=18),
        ],
        contracts=[
            FormalContract(
                contract_id="C_BOM_BUDGET_CAP",
                owner_lane="dfm_bom",
                article_id="ART-05",
                priority=35,
                bound_kind="BUDGET_ARITHMETIC",
                description="Incremental RF matching/tuner BOM <= $0.30",
                relaxation_hint="Raise RF matching BOM budget to $0.85 (+$0.55) to permit active aperture tuner IC.",
                linear_coeffs={"rf_bom_usd": 1.0},
                linear_rhs=0.30,
                predicate=lambda e: e["rf_bom_usd"] <= 0.30,
            ),
            FormalContract(
                contract_id="C_ID_CLEARANCE_LOCK",
                owner_lane="industrial_design",
                article_id="ART-04",
                priority=50,
                bound_kind="GEOMETRIC_PACKING",
                description="B-surface antenna Z-clearance <= 1.20 mm",
                relaxation_hint="Expand interior B-surface Z-clearance from 1.20 mm to >= 2.20 mm (+1.00 mm, $0 BOM delta).",
                linear_coeffs={"z_clearance_mm": 1.0},
                linear_rhs=1.20,
                predicate=lambda e: e["z_clearance_mm"] <= 1.20,
            ),
            FormalContract(
                contract_id="C_LINK_RANGE_SPEC",
                owner_lane="product_spec",
                article_id="ART-03",
                priority=70,
                bound_kind="SPEC_REQUIREMENT",
                description="Target wireless range >= 15.0 m requires antenna efficiency >= 38%",
                relaxation_hint="Relax range target from 15.0 m to 12.2 m (efficiency floor 25.9%) under ultra-thin 1.2 mm profile.",
                monotone_directions={"z_clearance_mm": "non_decreasing", "rf_bom_usd": "non_decreasing"},
                predicate=lambda e: chu_harrington_efficiency_ceiling(
                    freq_ghz=2.44,
                    box_len_mm=16.5,
                    box_wid_mm=6.5,
                    z_clearance_mm=e["z_clearance_mm"],
                    active_tuning_boost=(1.65 if e["rf_bom_usd"] >= 0.85 else 1.0),
                )
                >= 0.38,
            ),
            FormalContract(
                contract_id="C_UNRELATED_USB_WIDTH",
                owner_lane="wired_sipi",
                article_id="ART-01",
                priority=85,
                bound_kind="GEOMETRIC_PACKING",
                description="Non-conflicting constraint (must be pruned out of Minimal Unsat Core!)",
                predicate=lambda e: e["z_clearance_mm"] >= 0.8,
            ),
        ],
    )
    ant_rep = ant_engine.check_feasibility()
    assert not ant_rep.satisfiable and len(ant_rep.minimal_unsat_core) == 3 and "C_UNRELATED_USB_WIDTH" not in ant_rep.minimal_unsat_core
    print(f"  -> [Catch-B: Antenna/ID/BOM] UNSAT caught in {ant_rep.solve_time_ms:.3f} ms [{ant_rep.backend_used}]")
    for line in ant_rep.unsat_core_details:
        print(f"     * MUS: {line}")
    for opt in ant_rep.pareto_dcp_menu:
        rec = " [RECOMMENDED FIRST BY CONSTITUTION]" if opt.recommended else ""
        print(f"     Option {opt.option_id}: {opt.title}{rec} -> {opt.summary}")

    # ------------------------------------------------------------------
    # [3/6] Git-Style MVCC Branching & 3D Coupling-Halo Merkle Cache
    # ------------------------------------------------------------------
    print("\n[3/6] Testing Git-Style MVCC Branching & 3D Coupling-Halo Merkle Cache...")
    clean_board = PCBGeometry(
        board_id="MAIN_REV1",
        board_outline_mm=(30.0, 24.0),
        surface_finish="ENIG",
        stackup=[
            StackupLayer(name="F.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
            StackupLayer(name="Core", kind="dielectric", thickness_mm=0.20, material="FR4", er=4.25, tan_delta=0.018),
            StackupLayer(name="In1.Cu", kind="copper", thickness_mm=0.035, material="Copper"),
        ],
        planes=[PlaneZone(zone_id="GND1", net_name="GND", layer="In1.Cu", x_min_mm=0.5, y_min_mm=0.5, x_max_mm=29.5, y_max_mm=23.5)],
        traces=[
            TraceSegment(net_name="RF_FEED_2G4", layer="F.Cu", x1_mm=18.0, y1_mm=15.0, x2_mm=26.0, y2_mm=15.0, width_mm=0.36, is_rf=True, mitered_or_curved=True),
        ],
        vias=[
            Via(net_name="GND", x_mm=19.0, y_mm=14.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=21.0, y_mm=14.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=23.0, y_mm=14.2, drill_mm=0.25, pad_mm=0.50),
            Via(net_name="GND", x_mm=25.0, y_mm=14.2, drill_mm=0.25, pad_mm=0.50),
        ],
    )
    base_ir = HardwareIR(
        project_id="Desktop_mmWave_Health_Assistant",
        revision="rev0.2-lcg",
        components=[
            ComponentSpec(
                refdes="U1", mpn="NRF52840-QIAA-R", board_id="MAIN_REV1", footprint_name="AQFN-73",
                package_family="QFN", pin_count=73, epad_size_mm=(4.6, 4.6), epad_thermal_via_count=9,
                pin1_polarity_verified=True, datasheet_doc_id="nRF52840_PS_v1.8",
                datasheet_pdf_sha256="a" * 64, datasheet_page_refs=[612], dual_modal_verified=True, otp_verified=True,
            )
        ],
        boards={"MAIN_REV1": clean_board},
    )

    ws = MVCCWorkspace(base_ir, layers)
    opt_a = ws.fork_branch("branch/dcp-option-a-clearance", from_branch="main")
    opt_a.layers.write_l2_opinion("id_dcp_a", {"antenna.z_clearance_mm": 1.95}, author="Human_DCP")
    ws.commit("branch/dcp-option-a-clearance", author="Human_DCP", message="Approve Option A: B-surface clearance 1.95 mm")

    cache = SpatialHaloMerkleCache()
    rf_sub = MerkleNodeSubscription(
        node_id="em_3d_rf_2g4",
        board_id="MAIN_REV1",
        target_nets=["RF_FEED_2G4"],
        halo_radius_mm=4.0,
    )
    run1 = cache.evaluate_or_skip(opt_a.ir, opt_a.layers, rf_sub, lambda: {"s11_3d_db": -18.4})
    # Unrelated fast-lane edit outside 4.0 mm RF coupling halo (LED resistor + corner GPIO at x=1..3, y=1..2)
    opt_a.layers.write_l2_opinion("bom_lane", {"led.resistor_ohm": 2200.0}, author="DFM_Agent")
    opt_a.ir.boards["MAIN_REV1"].traces.append(
        TraceSegment(net_name="LED_STATUS", layer="F.Cu", x1_mm=1.0, y1_mm=1.0, x2_mm=3.0, y2_mm=1.0, width_mm=0.15)
    )
    run2 = cache.evaluate_or_skip(opt_a.ir, opt_a.layers, rf_sub, lambda: {"s11_3d_db": -18.4})

    # Near-field copper intrusion 1.2 mm away from RF_FEED_2G4 (WITHOUT touching RF_FEED_2G4 JSON!)
    opt_a.ir.boards["MAIN_REV1"].traces.append(
        TraceSegment(net_name="NOISY_PWM", layer="F.Cu", x1_mm=19.0, y1_mm=16.2, x2_mm=24.0, y2_mm=16.2, width_mm=0.25)
    )
    run3 = cache.evaluate_or_skip(opt_a.ir, opt_a.layers, rf_sub, lambda: {"s11_3d_db": -14.1})
    assert (not run1.cache_hit) and run2.cache_hit and (not run3.cache_hit)
    print(f"  -> Run 1 (Initial): Merkle={run1.merkle_digest}, CacheHit={run1.cache_hit}")
    print(f"  -> Run 2 (Unrelated LED edit outside halo): Merkle={run2.merkle_digest}, CacheHit={run2.cache_hit} (0s skipped!)")
    print(f"  -> Run 3 (Copper intrusion inside 4mm RF halo): Merkle={run3.merkle_digest}, CacheHit={run3.cache_hit} (Near-field coupling caught!)")

    # Remove the intruding trace and freeze golden RF zone
    opt_a.ir.boards["MAIN_REV1"].traces.pop()
    opt_a.blackboard.freeze_golden_zone("RF_2G4_LOCK", "MAIN_REV1", ["RF_FEED_2G4"], actor="RF_Agent")

    # ------------------------------------------------------------------
    # [4/6] G0 Forensic Audit & Post-Layout Geometric Pathology Hook
    # ------------------------------------------------------------------
    print("\n[4/6] Running G0 Forensic Audit & Post-Layout Geometry Pathology Hook...")
    forensic = run_g0_datasheet_forensic_lock(opt_a.ir)
    assert forensic.passed
    buggy_board = PCBGeometry(
        board_id="LLM_RAW_DRAFT",
        planes=[
            PlaneZone(zone_id="G_L", net_name="GND", layer="In1.Cu", x_min_mm=0.0, y_min_mm=0.0, x_max_mm=8.0, y_max_mm=20.0),
            PlaneZone(zone_id="G_R", net_name="GND", layer="In1.Cu", x_min_mm=10.0, y_min_mm=0.0, x_max_mm=20.0, y_max_mm=20.0),
        ],
        traces=[
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=2.0, y1_mm=5.0, x2_mm=2.8, y2_mm=5.0, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=2.8, y1_mm=5.0, x2_mm=2.8, y2_mm=5.7, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=2.8, y1_mm=5.7, x2_mm=3.6, y2_mm=5.7, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=3.6, y1_mm=5.7, x2_mm=3.6, y2_mm=6.4, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=3.6, y1_mm=6.4, x2_mm=12.0, y2_mm=6.4, width_mm=0.35, is_rf=True),
            TraceSegment(net_name="RF_BAD", layer="F.Cu", x1_mm=12.0, y1_mm=6.4, x2_mm=12.0, y2_mm=10.0, width_mm=0.35, is_rf=True),
        ],
        vias=[Via(net_name="RF_BAD", x_mm=12.0, y_mm=10.0, drill_mm=0.25, pad_mm=0.50)],
    )
    path_rep = run_post_layout_pathology_scan(buggy_board)
    assert not path_rep.passed
    for f in path_rep.findings:
        print(f"  -> Intercepted [{f.code}]: {f.message}")

    # ------------------------------------------------------------------
    # [5/6] 60 GHz Skip-L1 Funnel & 2.44 GHz Broadband E24 + MC Yield
    # ------------------------------------------------------------------
    print("\n[5/6] Testing Frequency-Aware Funnel Routing & Broadband E24 Monte Carlo Matching...")
    mmwave_port = EMRFPort(
        port_id="P_60G_ARRAY",
        net_name="RF_TX1",
        freq_min_ghz=60.0,
        freq_max_ghz=64.0,
        structure_kind="planar_antenna_array",
    )
    start_tier = IPDScheduler.select_starting_fidelity(mmwave_port)
    assert start_tier.value == "L2"
    print(f"  -> 60 GHz Phased-Array Starting Fidelity: {start_tier.value} (L1 skipped automatically!)")

    solver = RefPythonRFAdapter()
    rf_node = RFMatchingNode(
        solver=solver,
        target_freq_ghz=2.44,
        band_ghz=(2.40, 2.4835),
        s11_target_db=-15.0,
        load_model={"kind": "constant_complex", "r_ohm": 21.0, "x_ohm": -34.0},
        include_0402_parasitics=True,
        mc_tolerance_pct=0.08,
        mc_trials=500,
        min_yield_pct=95.0,
    )
    prop, opt, verd = rf_node.run_single_cycle(opt_a.ir)
    assert verd.passed, f"RF matching failed: {verd.violations}"
    print(
        f"  -> T-O-V Matching ({prop.topology_id}): Matched S11={verd.metrics['s11_at_target_db']:.2f} dB "
        f"(Worst In-Band={verd.metrics['worst_inband_s11_db']:.2f} dB) | "
        f"Snapped E24 BOM={opt.snapped_components} | +/-8% MC Yield={verd.metrics['mc_yield_pct']:.1f}% "
        f"({opt.evaluations_used} zero-LLM-token evals, max_sv={verd.metrics['max_singular_value']:.4f})"
    )

    # ------------------------------------------------------------------
    # [6/6] Sign-Off Manifest & Honest Risk/Condition Ledger
    # ------------------------------------------------------------------
    opt_a.blackboard.update_lane_status(
        "rf_matching",
        GateTrafficLight.GREEN,
        active_fidelity="L1",
        headline_metric=f"S11={verd.metrics['s11_at_target_db']:.2f}dB, Yield={verd.metrics['mc_yield_pct']:.1f}%",
    )
    ledger = RiskCompromiseLedger(
        project_id=opt_a.ir.project_id,
        revision=opt_a.ir.revision,
        profile_name="pro_wireless_device",
        signoff_status=SignoffStatus.BLOCKED,
        approximations=[
            ModelApproximation(
                target="Enclosure_ABS_Wall",
                approximation_used="Constant Dk=2.85 across 2.40-2.4835 GHz",
                expected_error_bound="+/- 15 MHz resonance drift",
                mitigation_or_vna_plan="Attach L3 VNA calibration overlay on first-article spin.",
            )
        ],
        closest_fab_margins=[
            FabMarginItem(
                feature_name="RF CPWG Gap",
                actual_value="0.14 mm",
                fab_limit="0.089 mm (3.5 mil)",
                fab_tier="standard_quickturn",
                margin_note="+57% above quick-turn fab floor.",
            )
        ],
        unverified_domains=[
            UnverifiedPhysicsDomain(domain="optics_photonics", reason="Not applicable", risk_level="LOW")
        ],
        operating_conditions=[
            OperatingConditionContract(
                condition_id="COND-DCP-A",
                category="assembly_material",
                requirement="Maintain B-surface interior antenna Z-clearance >= 1.95 mm per DCP Option A.",
                verified_evidence="Assume-Guarantee contract SAT + Monte Carlo yield >= 95%.",
                consequence_if_violated="Re-enters Chu-Harrington proximity efficiency deadlock (< 30%).",
            )
        ],
        # Nothing below was run in this self-test, so the ledger stays BLOCKED instead of claiming it.
        independent_critics_passed=[],
        frozen_zones_verified_zero_diff=(opt_a.blackboard.audit_frozen_zones(raise_on_violation=False) == {}),
        four_way_bom_parity_verified=False,
    )
    opt_a.blackboard.signoff_ledger = ledger
    ws.merge_branch("branch/dcp-option-a-clearance", target_branch="main", author="CTO_Approver")
    manifest = ws.get_branch("main").blackboard.export_state_manifest(current_gate="TR4_DCP")
    assert manifest.overall_light == GateTrafficLight.GREEN
    assert manifest.frozen_zones_count == 1
    assert manifest.signoff_status == "BLOCKED"

    print(f"\n[6/6] Remote StateManifest: {json.dumps(manifest.model_dump(), ensure_ascii=False)}")
    print("=" * 78)
    print(" ALL PHYHARNESS v0.2 LCG SELF-TESTS PASSED.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
