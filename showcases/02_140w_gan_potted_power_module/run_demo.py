"""Showcase 02: 140W GaN Potted Dual-Board Isolated Power Module — Zero-License End-to-End Demo.

Demonstrates PhyHarness v0.3.0 multi-physics power-electronics orchestration in pure Python (< 1 s):
  1. Sub-ms SMT/MUS Pre-Checks:
     - Catches 70x40x30 mm (122 cm^2) IEC 62368-1 shell touch-temp deadlock -> resolves at 80x46x34 mm (159.3 cm^2)
     - Catches 100 V secondary SR over-voltage deadlock -> resolves with 200 V SR MOSFET at N=3.5
     - Verifies EQ22 hot-ferrite anti-saturation margin
  2. G0 Active Lifecycle & Sample-Pack Cost Guard + 12-Detector Power Pathology Scan:
     - Intercepts VIA_MISSING_ANTIPAD_SHORT, ISOLATION_MOAT_VIOLATION, and FEEDBACK_POST_FILTER_TRAP
  3. Pre-Solver Hygiene (potting er=3.2 vs datasheet 6.60 mismatch + 0 Hz DC short) & 3D Mechanical Clearance Critic
  4. Coupled 3-Domain T-O-V Multi-Physics Loop:
     - Magnetics3DNode (closed-form L1 estimate): Unshielded C_ps=24.03 pF FAIL -> 4x18 um recessed shield 2.67 pF PASS
     - PowerElectronicsNode (closed-form L1 estimate): vertical hot-loop + dual RC snubber + CISPR 32 PASS
     - ThermalCFDNode (closed-form L1 estimate): Unpotted air FAIL -> potted k=2.6 W/mK + Cu wrap + matte shell PASS
  5. G5.5 round-trip gate logic on reference inputs (no EM solver runs here) + Component Power Derating + RiskCompromiseLedger Validation
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from adapters.community_open_solvers import (
    ElmerFEMMagneticsAdapter,
    KiCadODBRoundTripAdapter,
    NgspicePowerEMIAdapter,
    OpenEMSFdtdAdapter,
    OpenFOAMThermalAdapter,
    PalaceFemAdapter,
)
from critics.mechanical_3d_clearance_critic import run_mechanical_3d_clearance_critic
from harness.blackboard import TypedPhysicalBlackboard
from harness.ipd_scheduler import GateAttestation, IPDGate, IPDScheduler
from harness.smt_contracts import (
    FeasibilityStatus,
    build_enclosure_thermal_radiation_engine,
    build_isolated_converter_derating_engine,
    build_magnetic_saturation_engine,
)
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.g0_fab_capability_lock import run_g0_fab_capability_lock
from hooks.g5_fab_release_dfm_parity import (
    ComponentPowerDeratingCheck,
    ODBEMRoundTripSpec,
    run_g5_fab_release_dfm_parity,
)
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from hooks.pre_solver_hygiene import run_pre_solver_hygiene_check
from nodes.erc_semantic import run_semantic_erc_audit
from nodes.magnetics_3d import Magnetics3DNode
from nodes.power_electronics import PowerElectronicsNode
from nodes.thermal_cfd import ThermalCFDNode
from profiles import load_profile
from schemas.hardware_ir import (
    BoundingBox3D,
    ComponentSpec,
    ElectricalPin,
    EMRFPort,
    FeedbackSenseCheck,
    FidelityLevel,
    HardwareIR,
    IsolationMoat,
    MagneticAssembly,
    NetRole,
    PCBGeometry,
    PlaneZone,
    StackupLayer,
    SurfacePermission,
    ThermalProperty,
    TraceSegment,
    Via,
)
from schemas.risk_compromise_ledger import RiskCompromiseLedger
from schemas.state_manifest import GateTrafficLight


def run_demo() -> dict:
    fake_sha = "b" * 64
    profile = load_profile("power_ai_hardware")

    # ------------------------------------------------------------------
    # 1. Sub-Millisecond Formal SMT/MUS Deadlock Pre-Checks
    # ------------------------------------------------------------------
    # 1a. Sealed 70x40x30 mm (122 cm^2) vs 8.06 W continuous loss -> UNSAT!
    therm_unsat = build_enclosure_thermal_radiation_engine(
        p_loss_min_w=8.06,
        p_loss_max_w=8.50,
        area_cm2_min=110.0,
        area_cm2_max=122.0,
        t_amb_c=25.0,
        t_touch_limit_c=77.0,
        emissivity=0.90,
    ).check_feasibility()
    assert therm_unsat.status == FeasibilityStatus.UNSAT

    # Resolve by adopting 80x46x34 mm (159.3 cm^2) matte high-emissivity enclosure -> SAT!
    therm_sat = build_enclosure_thermal_radiation_engine(
        p_loss_min_w=8.06,
        p_loss_max_w=8.50,
        area_cm2_min=150.0,
        area_cm2_max=162.0,
        t_amb_c=25.0,
        t_touch_limit_c=77.0,
        emissivity=0.92,
    ).check_feasibility()
    assert therm_sat.status == FeasibilityStatus.SAT

    # 1b. Secondary 100 V SR MOSFET vs 380 Vdc regulated PFC bus & 650 V primary GaN -> UNSAT across all N!
    sr_100v_unsat = build_isolated_converter_derating_engine(
        vin_max_v=380.0,
        vout_v=36.0,
        turns_ratio_min=2.5,
        turns_ratio_max=5.0,
        v_pri_rated_v=650.0,
        v_sec_rated_v=100.0,
        v_ring_pri_v=10.0,
        v_ring_sec_v=12.0,
    ).check_feasibility()
    assert sr_100v_unsat.status == FeasibilityStatus.UNSAT

    # Upgrade secondary SR to 200 V MOSFET (ISC151N20NM6ATMA1) -> SAT around N = 3.5!
    sr_200v_sat = build_isolated_converter_derating_engine(
        vin_max_v=380.0,
        vout_v=36.0,
        turns_ratio_min=3.0,
        turns_ratio_max=4.0,
        v_pri_rated_v=650.0,
        v_sec_rated_v=200.0,
        v_ring_pri_v=10.0,
        v_ring_sec_v=12.0,
    ).check_feasibility()
    assert sr_200v_sat.status == FeasibilityStatus.SAT

    # 1c. Magnetic hot-ferrite saturation check (EQ22 Ae=78.5 mm^2, 21T, 120 uH, 3.74 A) -> SAT
    mag_sat = build_magnetic_saturation_engine(
        lm_uh=120.0,
        i_peak_a=3.74,
        n_pri_min=20.0,
        n_pri_max=22.0,
        ae_mm2_min=75.0,
        ae_mm2_max=82.0,
        b_sat_hot_t=0.38,
    ).check_feasibility()
    assert mag_sat.status == FeasibilityStatus.SAT

    # ------------------------------------------------------------------
    # 2. G0 Supply-Chain Forensic Lock & 12-Detector Power Pathology Scan
    # ------------------------------------------------------------------
    buggy_bom_ir = HardwareIR(
        project_id="140W_GaN_Buggy_BOM",
        profile_name="power_ai_hardware",
        components=[
            ComponentSpec(
                refdes="U_SR1",
                mpn="LEGACY_SR_100V_OBS",
                board_id="PRI_MAIN_62x38",
                footprint_name="PG-TDSON-8",
                package_family="QFN",
                pin_count=8,
                pin1_polarity_verified=True,
                datasheet_doc_id="DS_OBS_01",
                datasheet_pdf_sha256=fake_sha,
                datasheet_page_refs=[1, 14],
                dual_modal_verified=True,
                lifecycle_status="OBSOLETE",
                sample_pack_cost_usd=260.0,
            )
        ],
    )
    g0_blocked = run_g0_datasheet_forensic_lock(buggy_bom_ir, max_sample_pack_cost_usd=100.0)
    assert not g0_blocked.passed

    buggy_power_board = PCBGeometry(
        board_id="PRI_MAIN_62x38",
        board_outline_mm=(62.0, 38.0),
        planes=[
            PlaneZone(zone_id="PGND_IN1", net_name="PGND", layer="In1.Cu", x_min_mm=1.0, y_min_mm=1.0, x_max_mm=30.0, y_max_mm=37.0),
        ],
        traces=[
            # Trace intruding into reinforced isolation moat!
            TraceSegment(net_name="PRI_HV_BUS", layer="F.Cu", x1_mm=28.0, y1_mm=18.0, x2_mm=35.0, y2_mm=18.0, width_mm=1.0, is_power=True),
        ],
        vias=[
            # HV bus via piercing PGND plane with NO antipad clearance declared!
            Via(net_name="PRI_HV_BUS", x_mm=15.0, y_mm=15.0, drill_mm=0.30, pad_mm=0.60, start_layer="F.Cu", end_layer="B.Cu", antipad_clearance_mm=None),
        ],
        isolation_moats=[
            IsolationMoat(moat_id="ISO_BARRIER_1", x_min_mm=31.0, y_min_mm=0.0, x_max_mm=39.0, y_max_mm=38.0, required_creepage_mm=6.4),
        ],
        feedback_sense_checks=[
            FeedbackSenseCheck(
                regulator_ref="U_BUCK1",
                feedback_net="VOUT_FB",
                sampled_after_post_filter=True,
                post_filter_resonant_khz=65.0,
                loop_crossover_khz=90.0,
            )
        ],
    )
    buggy_pathology = run_post_layout_pathology_scan(buggy_power_board)
    buggy_codes = sorted({f.code for f in buggy_pathology.findings})
    assert "VIA_MISSING_ANTIPAD_SHORT" in buggy_codes
    assert "ISOLATION_MOAT_VIOLATION" in buggy_codes
    assert "FEEDBACK_POST_FILTER_TRAP" in buggy_codes

    # ------------------------------------------------------------------
    # 3. Clean Dual-Board HardwareIR, Pre-Solver Hygiene & 3D Mechanical Critic
    # ------------------------------------------------------------------
    clean_pri_board = PCBGeometry(
        board_id="PRI_MAIN_62x38",
        board_outline_mm=(62.0, 38.0),
        surface_finish="ENIG",
        min_trace_width_mm=0.15,
        min_clearance_mm=0.15,
        min_drill_mm=0.25,
        stackup=[
            StackupLayer(name="F.Cu", kind="copper", thickness_mm=0.070, material="Copper"),
            StackupLayer(name="Core1", kind="dielectric", thickness_mm=0.45, material="FR4_Tg170", er=4.4, tan_delta=0.018),
            StackupLayer(name="In1.Cu", kind="copper", thickness_mm=0.070, material="Copper"),
        ],
        planes=[
            PlaneZone(zone_id="PGND_IN1", net_name="PGND", layer="In1.Cu", x_min_mm=1.0, y_min_mm=1.0, x_max_mm=30.0, y_max_mm=37.0),
        ],
        traces=[
            TraceSegment(net_name="PRI_HV_BUS", layer="F.Cu", x1_mm=5.0, y1_mm=18.0, x2_mm=29.0, y2_mm=18.0, width_mm=1.2, is_power=True, net_role=NetRole.POWER_RAIL),
        ],
        vias=[
            Via(net_name="PRI_HV_BUS", x_mm=15.0, y_mm=15.0, drill_mm=0.30, pad_mm=0.60, start_layer="F.Cu", end_layer="B.Cu", antipad_clearance_mm=0.45),
        ],
        isolation_moats=[
            IsolationMoat(moat_id="ISO_BARRIER_1", x_min_mm=31.0, y_min_mm=0.0, x_max_mm=39.0, y_max_mm=38.0, required_creepage_mm=6.4),
        ],
        feedback_sense_checks=[
            FeedbackSenseCheck(
                regulator_ref="U_BUCK1",
                feedback_net="VOUT_FB",
                sampled_after_post_filter=False,
                post_filter_resonant_khz=65.0,
                loop_crossover_khz=45.0,
            )
        ],
    )
    clean_pathology = run_post_layout_pathology_scan(clean_pri_board)
    assert clean_pathology.passed

    ir = HardwareIR(
        project_id="140W_GaN_Potted_DualBoard_Power_Module",
        revision="rev3.0-lowrisk",
        profile_name="power_ai_hardware",
        spatial_boxes=[
            BoundingBox3D(
                box_id="ENCLOSURE_CAVITY_80x46x34",
                owner_lane="industrial_design",
                permission=SurfacePermission.A_SURFACE_READONLY,
                x_min_mm=0.0, y_min_mm=0.0, z_min_mm=0.0, x_max_mm=80.0, y_max_mm=46.0, z_max_mm=34.0,
                description="Low-risk 80x46x34 mm matte PC enclosure interior envelope.",
            ),
            BoundingBox3D(
                box_id="PRI_MAINBOARD_62x38",
                owner_lane="power_electronics",
                x_min_mm=4.0, y_min_mm=4.0, z_min_mm=3.5, x_max_mm=66.0, y_max_mm=42.0, z_max_mm=14.0,
            ),
            BoundingBox3D(
                box_id="PLANAR_TX_EQ22",
                owner_lane="magnetics_3d",
                x_min_mm=24.0, y_min_mm=10.0, z_min_mm=15.0, x_max_mm=48.0, y_max_mm=34.0, z_max_mm=28.0,
            ),
            BoundingBox3D(
                box_id="SEC_BUCK_DAUGHTER_38x26",
                owner_lane="power_electronics",
                x_min_mm=68.0, y_min_mm=4.0, z_min_mm=4.0, x_max_mm=76.5, y_max_mm=42.0, z_max_mm=30.0,
            ),
        ],
        components=[
            ComponentSpec(
                refdes="U_SR1",
                mpn="ISC151N20NM6ATMA1",
                manufacturer="Infineon",
                board_id="PRI_MAIN_62x38",
                footprint_name="PG-TDSON-8",
                package_family="QFN",
                pin_count=8,
                pin1_polarity_verified=True,
                datasheet_doc_id="ISC151N20NM6_Rev2.0",
                datasheet_pdf_sha256=fake_sha,
                datasheet_page_refs=[1, 2, 11],
                dual_modal_verified=True,
                lifecycle_status="ACTIVE",
                sample_pack_cost_usd=18.5,
                second_source_mpn="BSC160N20NS3G",
                voltage_rating_v=200.0,
                em_role="Circuit",
                has_circuit_model=True,
            ),
            ComponentSpec(
                refdes="R_SNUB_A",
                mpn="ERJ-P06F3R00V",
                manufacturer="Panasonic",
                board_id="SEC_BUCK_PD_38x26",
                footprint_name="R_0805_Pulse",
                package_family="SMD_PASSIVE",
                pin_count=2,
                pin1_polarity_verified=True,
                datasheet_doc_id="ERJP06_Rev2025",
                datasheet_pdf_sha256=fake_sha,
                datasheet_page_refs=[1, 3],
                dual_modal_verified=True,
                lifecycle_status="ACTIVE",
                sample_pack_cost_usd=4.2,
                power_rating_w=0.5,
                em_role="Circuit",
                has_circuit_model=True,
            ),
        ],
        # Minimal illustrative netlist: just enough pins for the semantic ERC to audit.
        electrical_pins=[
            ElectricalPin(board_id="PRI_MAIN_62x38", refdes="U_SR1", pin_number="1", pin_name="S", net_name="SGND", direction="GND"),
            ElectricalPin(board_id="PRI_MAIN_62x38", refdes="U_SR1", pin_number="4", pin_name="G", net_name="SR_GATE", direction="IN"),
            ElectricalPin(board_id="PRI_MAIN_62x38", refdes="U_SR1", pin_number="5", pin_name="D", net_name="SEC_SW", direction="POWER_IN"),
        ],
        em_rf_ports=[
            EMRFPort(
                board_id="PRI_MAIN_62x38",
                port_id="P_ISO_LOOP",
                net_name="PRI_SW_BUS",
                freq_min_ghz=0.0,
                freq_max_ghz=1.0,
                structure_kind="smps_power_loop",
            )
        ],
        thermal_props=[
            ThermalProperty(
                refdes_or_zone="ENCLOSURE_SYSTEM",
                tdp_w=8.06,
                max_junction_temp_c=125.0,
                enclosure_surface_area_cm2=159.3,
                surface_emissivity=0.92,
                max_touch_temp_c=77.0,
                potting_conductivity_w_mk=2.6,
                potting_er=6.60,
                potting_shore_hardness="Shore 00-50",
            )
        ],
        magnetics=[
            MagneticAssembly(
                refdes="T_PLANAR_EQ22",
                core_geometry="EQ22",
                core_material="MnZn_PC95",
                ae_mm2=78.5,
                air_gap_mm=0.42,
                b_sat_hot_t=0.38,
                primary_turns=21,
                secondary_turns=6,
                interleaving_stack="P1(7T)-S1(3T)-Sh-P2(7T)-S2(3T)-P3(7T)",
                faraday_shield_layers=0,  # Start unshielded so T-O-V demonstrates automatic shield upgrade!
                shield_thickness_um=18.0,
                shield_radial_setback_mm=1.2,
                target_lm_uh=120.0,
                max_llk_uh=2.5,
                max_cps_pf=4.0,
                max_core_loss_w=1.8,
            )
        ],
        boards={"PRI_MAIN_62x38": clean_pri_board},
    )

    # Pre-solver hygiene catches potting er mismatch (3.2 vs 6.60) & DC short before wasting EM compute!
    hygiene_bad = run_pre_solver_hygiene_check(
        fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
        analysis_type="pe_smps_em",
        max_freq_ghz=1.0,
        cells_per_wavelength=20.0,
        surface_roughness_enabled=True,
        port_deembedding_enabled=True,
        has_dc_0hz_point=False,
        potting_declared_er=3.20,
        potting_datasheet_er=6.60,
        dc_isolation_ohm=120.0,
    )
    assert not hygiene_bad.passed
    hygiene_ok = run_pre_solver_hygiene_check(
        fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
        analysis_type="pe_smps_em",
        max_freq_ghz=1.0,
        cells_per_wavelength=20.0,
        surface_roughness_enabled=True,
        port_deembedding_enabled=True,
        has_dc_0hz_point=True,
        potting_declared_er=6.60,
        potting_datasheet_er=6.60,
        dc_isolation_ohm=1.0e8,
    )
    assert hygiene_ok.passed

    mech_report = run_mechanical_3d_clearance_critic(
        ir.spatial_boxes,
        enclosure_cavity_box_id="ENCLOSURE_CAVITY_80x46x34",
        min_assembly_clearance_mm=0.5,
        min_wall_clearance_mm=2.5,
    )
    assert mech_report.passed

    # ------------------------------------------------------------------
    # 4. Coupled 3-Domain T-O-V Multi-Physics Loop
    # ------------------------------------------------------------------
    bb = TypedPhysicalBlackboard(ir)
    sched = IPDScheduler(bb, enabled_lanes=profile["enabled_lanes"])
    sched.record_gate_check(
        IPDGate.G0_FACT_AND_FAB,
        "datasheet_forensic_lock",
        run_g0_datasheet_forensic_lock(ir, max_sample_pack_cost_usd=100.0),
    )
    sched.record_gate_check(
        IPDGate.G0_FACT_AND_FAB, "fab_capability_lock", run_g0_fab_capability_lock(ir, profile["fab_tier"])
    )
    sched.advance_gate(IPDGate.TR0_STUB_RELEASE)
    sched.record_gate_check(
        IPDGate.TR0_STUB_RELEASE,
        "stubs_released",
        GateAttestation(attested_by="demo script", evidence_ref="HardwareIR literal in run_demo.py"),
    )
    sched.advance_gate(IPDGate.TR1_ARCH_LOCK)
    erc = run_semantic_erc_audit(ir)
    sched.record_gate_check(IPDGate.TR1_ARCH_LOCK, "semantic_erc_passed", erc)
    sched.advance_gate(IPDGate.TR2_SPECULATIVE_OPT)

    # 4a. Magnetics3DNode: Step 0 unshielded FAIL (C_ps=24.03 pF) -> Step 1 4x18 um recessed shield PASS (2.67 pF)
    mag_node = Magnetics3DNode(fsw_khz=200.0, i_pri_peak_a=3.74, i_pri_rms_a=1.45)
    _, _, mag_v0 = mag_node.run_single_cycle(ir, topology_step=0)
    assert not mag_v0.passed
    _, _, mag_v1 = mag_node.run_single_cycle(ir, feedback=mag_v0, topology_step=1)
    assert mag_v1.passed

    # 4b. PowerElectronicsNode coupled with converged C_ps = 2.67 pF from Magnetics3DNode!
    pe_node = PowerElectronicsNode(
        vin_v=36.0,
        vout_v=28.0,
        iload_a=5.0,
        fsw_khz=800.0,
        l_hotloop_nh=0.532,
        c_ps_pf=mag_v1.metrics["cps_pf"],
    )
    _, _, pe_v = pe_node.run_single_cycle(ir, topology_step=0)
    assert pe_v.passed

    # 4c. ThermalCFDNode: Step 0 unpotted air FAIL -> Step 1 potted k=2.6 W/mK + Cu wrap + matte shell PASS
    th_node = ThermalCFDNode(total_loss_w=8.06, peak_die_loss_w=2.95, t_amb_c=25.0, t_touch_limit_c=77.0)
    _, _, th_v0 = th_node.run_single_cycle(ir, topology_step=0)
    assert not th_v0.passed
    _, _, th_v1 = th_node.run_single_cycle(ir, feedback=th_v0, topology_step=1)
    assert th_v1.passed

    # ------------------------------------------------------------------
    # 5. G5.5 KiCad ODB++ EM Round-Trip, Power Derating & Ledger Validation
    # ------------------------------------------------------------------
    g5 = run_g5_fab_release_dfm_parity(
        board_id="DUAL_BOARD_140W_GAN",
        odb_em_roundtrip=ODBEMRoundTripSpec(
            eda_erc_errors=0,
            eda_drc_errors=0,
            unconnected_items=0,
            schematic_parity_errors=0,
            max_singular_value=1.000,
            max_reciprocity_error=1.0e-17,
            measured_hotloop_nh=0.532,
            max_hotloop_nh=1.5,
            measured_pri_sec_iso_db=-89.51,
            max_pri_sec_iso_db=-60.0,
            em_solver_name="reference values, no solver run",
        ),
        power_derating_checks=[
            ComponentPowerDeratingCheck(refdes="R_SNUB_A", dissipated_w=0.36, rated_w=0.50, max_derating_ratio=0.75),
            ComponentPowerDeratingCheck(refdes="R_SNUB_B", dissipated_w=0.36, rated_w=0.50, max_derating_ratio=0.75),
        ],
    )
    assert g5.passed

    # Verify open-source solver adapter capabilities inventory (0 commercial dependencies)
    open_adapters = [
        KiCadODBRoundTripAdapter().adapter_name,
        ElmerFEMMagneticsAdapter().adapter_name,
        OpenEMSFdtdAdapter().adapter_name,
        PalaceFemAdapter().adapter_name,
        NgspicePowerEMIAdapter().adapter_name,
        OpenFOAMThermalAdapter().adapter_name,
    ]

    # Validate showcase RiskCompromiseLedger JSON strictly via Pydantic
    ledger_path = Path(__file__).resolve().parent / "signoff_ledger_sample.json"
    ledger = RiskCompromiseLedger.model_validate_json(ledger_path.read_text(encoding="utf-8"))

    # Lane lights come only from what actually ran above; everything else stays PENDING.
    if erc.passed:
        bb.update_lane_status("erc_semantic", GateTrafficLight.GREEN, "L1", f"{erc.nets_audited} nets audited")
    for lane, verdict in (("magnetics_3d", mag_v1), ("power_electronics", pe_v), ("thermal", th_v1)):
        light = GateTrafficLight.GREEN if verdict.passed else GateTrafficLight.RED
        bb.update_lane_status(lane, light, verdict.fidelity.value, verdict.distilled_hint)
    for lane in set(profile["enabled_lanes"]) - set(bb.lane_manifests):
        bb.update_lane_status(lane, GateTrafficLight.PENDING, blocking_reason="not evaluated in this demo")
    manifest = bb.export_state_manifest(current_gate=sched.current_gate.value)

    return {
        "smt_thermal_122cm2_status": therm_unsat.status.value,
        "smt_thermal_159cm2_status": therm_sat.status.value,
        "smt_sr_100v_status": sr_100v_unsat.status.value,
        "smt_sr_200v_status": sr_200v_sat.status.value,
        "smt_mag_saturation_status": mag_sat.status.value,
        "g0_obsolete_pack_blocked": not g0_blocked.passed,
        "buggy_power_pathology_codes": buggy_codes,
        "hygiene_potting_er_and_dc_blocked": not hygiene_bad.passed,
        "mechanical_3d_clearance_passed": mech_report.passed,
        "magnetics_step0_cps_pf": mag_v0.metrics["cps_pf"],
        "magnetics_step1_metrics": mag_v1.metrics,
        "power_stage_metrics": pe_v.metrics,
        "thermal_step0_tj_25c": th_v0.metrics["t_j_peak_25c"],
        "thermal_step1_metrics": th_v1.metrics,
        "g5_gate_on_reference_inputs_passed": g5.passed,
        "open_source_solver_stack": open_adapters,
        "sample_ledger_signoff_status": ledger.signoff_status,
        "current_gate": manifest.current_gate,
        "overall_light": manifest.overall_light.value,
        "lane_status": {lane.lane_id: f"{lane.status.value}/{lane.active_fidelity}" for lane in manifest.lanes},
    }


if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2, ensure_ascii=False))
