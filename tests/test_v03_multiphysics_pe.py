"""Comprehensive unit tests for PhyHarness v0.3.0 multi-physics & power-electronics features."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

import yaml

from adapters.community_open_solvers import (
    ElmerFEMMagneticsAdapter,
    KiCadODBRoundTripAdapter,
    NgspicePowerEMIAdapter,
    OpenEMSFdtdAdapter,
    OpenFOAMThermalAdapter,
    PalaceFemAdapter,
)
from critics.mechanical_3d_clearance_critic import run_mechanical_3d_clearance_critic
from gate_helpers import passing_evidence
from harness.blackboard import TypedPhysicalBlackboard
from harness.ipd_scheduler import IPDGate, IPDScheduler
from harness.smt_contracts import (
    FeasibilityStatus,
    build_enclosure_thermal_radiation_engine,
    build_isolated_converter_derating_engine,
    build_magnetic_saturation_engine,
)
from hooks.g0_datasheet_provenance import run_g0_datasheet_forensic_lock
from hooks.g5_fab_release_dfm_parity import (
    ComponentPowerDeratingCheck,
    ODBEMRoundTripSpec,
    run_g5_fab_release_dfm_parity,
)
from hooks.post_layout_pathology import run_post_layout_pathology_scan
from hooks.pre_solver_hygiene import run_pre_solver_hygiene_check
from nodes.magnetics_3d import Magnetics3DNode
from nodes.power_electronics import PowerElectronicsNode
from nodes.thermal_cfd import ThermalCFDNode
from profiles import load_profile
from schemas.constitution import ConstitutionPolicy
from schemas.hardware_ir import (
    BoundingBox3D,
    ComponentSpec,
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
from schemas.risk_compromise_ledger import RiskCompromiseLedger
from schemas.verification import VerificationStatus

REPO_ROOT = Path(__file__).resolve().parents[1]
SHOWCASE_02_DIR = REPO_ROOT / "showcases" / "02_140w_gan_potted_power_module"


class TestV03MultiPhysicsPowerElectronics(unittest.TestCase):
    def test_7_domain_hardware_ir_supports_magnetics_0hz_and_potting(self) -> None:
        ir = HardwareIR(
            project_id="ir_v03_test",
            profile_name="power_ai_hardware",
            em_rf_ports=[
                EMRFPort(
                    port_id="P_SMPS",
                    net_name="SW_NODE",
                    freq_min_ghz=0.0,
                    freq_max_ghz=1.0,
                    structure_kind="smps_power_loop",
                )
            ],
            thermal_props=[
                ThermalProperty(
                    refdes_or_zone="SYS",
                    tdp_w=8.06,
                    enclosure_surface_area_cm2=159.3,
                    surface_emissivity=0.92,
                    max_touch_temp_c=77.0,
                    potting_conductivity_w_mk=2.6,
                    potting_er=6.6,
                    potting_shore_hardness="Shore 00-50",
                )
            ],
            magnetics=[
                MagneticAssembly(
                    refdes="T1",
                    core_geometry="EQ22",
                    core_material="MnZn_PC95",
                    ae_mm2=78.5,
                    air_gap_mm=0.42,
                    primary_turns=21,
                    secondary_turns=6,
                    faraday_shield_layers=4,
                    shield_thickness_um=18.0,
                    shield_radial_setback_mm=1.2,
                    target_lm_uh=120.0,
                )
            ],
        )
        self.assertEqual(ir.em_rf_ports[0].freq_min_ghz, 0.0)
        self.assertEqual(ir.magnetics[0].faraday_shield_layers, 4)
        self.assertEqual(ir.thermal_props[0].potting_er, 6.6)

    def test_smt_enclosure_thermal_radiation_deadlock_and_resolution(self) -> None:
        unsat = build_enclosure_thermal_radiation_engine(
            p_loss_min_w=8.06,
            p_loss_max_w=8.5,
            area_cm2_min=110.0,
            area_cm2_max=122.0,
            t_amb_c=25.0,
            t_touch_limit_c=77.0,
            emissivity=0.90,
        ).check_feasibility()
        self.assertEqual(unsat.status, FeasibilityStatus.UNSAT)
        self.assertIn("C_THERMAL_TOUCH_LAW", unsat.minimal_unsat_core)
        self.assertGreaterEqual(len(unsat.pareto_dcp_menu), 1)

        sat = build_enclosure_thermal_radiation_engine(
            p_loss_min_w=8.06,
            p_loss_max_w=8.5,
            area_cm2_min=150.0,
            area_cm2_max=162.0,
            t_amb_c=25.0,
            t_touch_limit_c=77.0,
            emissivity=0.92,
        ).check_feasibility()
        self.assertEqual(sat.status, FeasibilityStatus.SAT)

    def test_smt_isolated_converter_80pct_derating_and_core_saturation(self) -> None:
        sr_100v = build_isolated_converter_derating_engine(
            vin_max_v=380.0,
            vout_v=36.0,
            turns_ratio_min=2.5,
            turns_ratio_max=5.0,
            v_pri_rated_v=650.0,
            v_sec_rated_v=100.0,
            v_ring_pri_v=10.0,
            v_ring_sec_v=12.0,
        ).check_feasibility()
        self.assertEqual(sr_100v.status, FeasibilityStatus.UNSAT)

        sr_200v = build_isolated_converter_derating_engine(
            vin_max_v=380.0,
            vout_v=36.0,
            turns_ratio_min=3.0,
            turns_ratio_max=4.0,
            v_pri_rated_v=650.0,
            v_sec_rated_v=200.0,
            v_ring_pri_v=10.0,
            v_ring_sec_v=12.0,
        ).check_feasibility()
        self.assertEqual(sr_200v.status, FeasibilityStatus.SAT)

        tiny_core = build_magnetic_saturation_engine(
            lm_uh=120.0,
            i_peak_a=3.74,
            n_pri_min=18.0,
            n_pri_max=21.0,
            ae_mm2_min=30.0,
            ae_mm2_max=40.0,
            b_sat_hot_t=0.38,
        ).check_feasibility()
        self.assertEqual(tiny_core.status, FeasibilityStatus.UNSAT)

        eq22_core = build_magnetic_saturation_engine(
            lm_uh=120.0,
            i_peak_a=3.74,
            n_pri_min=20.0,
            n_pri_max=22.0,
            ae_mm2_min=75.0,
            ae_mm2_max=82.0,
            b_sat_hot_t=0.38,
        ).check_feasibility()
        self.assertEqual(eq22_core.status, FeasibilityStatus.SAT)

    def test_power_pathology_detectors_10_11_12(self) -> None:
        board = PCBGeometry(
            board_id="PWR_BUGGY",
            planes=[
                PlaneZone(zone_id="PGND", net_name="PGND", layer="In1.Cu", x_min_mm=0.0, y_min_mm=0.0, x_max_mm=30.0, y_max_mm=30.0)
            ],
            traces=[
                TraceSegment(net_name="HV_BUS", layer="F.Cu", x1_mm=28.0, y1_mm=10.0, x2_mm=35.0, y2_mm=10.0, width_mm=0.8, is_power=True)
            ],
            vias=[
                Via(net_name="HV_BUS", x_mm=12.0, y_mm=12.0, drill_mm=0.3, pad_mm=0.6, start_layer="F.Cu", end_layer="B.Cu", antipad_clearance_mm=None)
            ],
            isolation_moats=[
                IsolationMoat(moat_id="M1", x_min_mm=31.0, y_min_mm=0.0, x_max_mm=38.0, y_max_mm=30.0, required_creepage_mm=6.4)
            ],
            feedback_sense_checks=[
                FeedbackSenseCheck(regulator_ref="U1", feedback_net="FB", sampled_after_post_filter=True)
            ],
        )
        rep = run_post_layout_pathology_scan(board)
        self.assertFalse(rep.passed)
        codes = {f.code for f in rep.findings}
        self.assertIn("VIA_MISSING_ANTIPAD_SHORT", codes)
        self.assertIn("ISOLATION_MOAT_VIOLATION", codes)
        self.assertIn("FEEDBACK_POST_FILTER_TRAP", codes)

    def test_pre_solver_potting_er_dc_isolation_and_g0_supply_chain_guards(self) -> None:
        fake_sha = "c" * 64
        ir = HardwareIR(
            project_id="supply_hygiene_test",
            components=[
                ComponentSpec(
                    refdes="U1",
                    mpn="OBS-PART-100V",
                    footprint_name="QFN-8",
                    package_family="QFN",
                    pin_count=8,
                    pin1_polarity_verified=True,
                    datasheet_doc_id="DS1",
                    datasheet_pdf_sha256=fake_sha,
                    datasheet_page_refs=[1],
                    dual_modal_verified=True,
                    lifecycle_status="OBSOLETE",
                    sample_pack_cost_usd=240.0,
                )
            ],
        )
        g0 = run_g0_datasheet_forensic_lock(ir, max_sample_pack_cost_usd=100.0)
        self.assertFalse(g0.passed)
        g0_codes = {v.rule_id for v in g0.violations}
        self.assertIn("G0-MPN-LIFECYCLE-BLOCKED", g0_codes)
        self.assertIn("G0-SAMPLE-PACK-COST-TRAP", g0_codes)

        hyg = run_pre_solver_hygiene_check(
            fidelity=FidelityLevel.L3_FULL_3D_SIGN_OFF,
            analysis_type="pe_smps_em",
            max_freq_ghz=1.0,
            cells_per_wavelength=20.0,
            surface_roughness_enabled=True,
            port_deembedding_enabled=True,
            has_dc_0hz_point=False,
            potting_declared_er=3.2,
            potting_datasheet_er=6.6,
            dc_isolation_ohm=50.0,
        )
        self.assertFalse(hyg.passed)
        joined = "\n".join(hyg.violations)
        self.assertIn("0 Hz DC point", joined)
        self.assertIn("Potting dielectric mismatch", joined)
        self.assertIn("0 Hz DC isolation short", joined)

    def test_g55_odb_em_round_trip_and_component_power_derating(self) -> None:
        bad = run_g5_fab_release_dfm_parity(
            board_id="PWR",
            odb_em_roundtrip=ODBEMRoundTripSpec(
                eda_erc_errors=1,
                eda_drc_errors=2,
                unconnected_items=0,
                schematic_parity_errors=0,
                max_singular_value=1.05,
                max_reciprocity_error=1e-4,
                measured_hotloop_nh=2.8,
                max_hotloop_nh=1.5,
                measured_pri_sec_iso_db=-35.0,
                max_pri_sec_iso_db=-60.0,
            ),
            power_derating_checks=[
                ComponentPowerDeratingCheck(refdes="R_SNUB", dissipated_w=0.72, rated_w=0.50, max_derating_ratio=0.75)
            ],
        )
        self.assertFalse(bad.passed)
        codes = {f.code for f in bad.findings}
        self.assertIn("ODB_EM_ROUNDTRIP_FAIL", codes)
        self.assertIn("COMPONENT_POWER_OVERSTRESS", codes)

        good = run_g5_fab_release_dfm_parity(
            board_id="PWR",
            odb_em_roundtrip=ODBEMRoundTripSpec(
                eda_erc_errors=0,
                eda_drc_errors=0,
                unconnected_items=0,
                schematic_parity_errors=0,
                max_singular_value=1.000,
                max_reciprocity_error=1e-17,
                measured_hotloop_nh=0.532,
                max_hotloop_nh=1.5,
                measured_pri_sec_iso_db=-89.51,
                max_pri_sec_iso_db=-60.0,
            ),
            power_derating_checks=[
                ComponentPowerDeratingCheck(refdes="R_SNUB_A", dissipated_w=0.36, rated_w=0.50, max_derating_ratio=0.75),
                ComponentPowerDeratingCheck(refdes="R_SNUB_B", dissipated_w=0.36, rated_w=0.50, max_derating_ratio=0.75),
            ],
        )
        self.assertTrue(good.passed)

    def test_mechanical_3d_clearance_critic(self) -> None:
        empty = run_mechanical_3d_clearance_critic([])
        self.assertEqual(empty.status, VerificationStatus.INCOMPLETE)

        cavity = BoundingBox3D(
            box_id="SHELL",
            owner_lane="industrial_design",
            permission=SurfacePermission.A_SURFACE_READONLY,
            x_min_mm=0.0, y_min_mm=0.0, z_min_mm=0.0, x_max_mm=80.0, y_max_mm=46.0, z_max_mm=34.0,
        )
        b1 = BoundingBox3D(box_id="MAIN", owner_lane="power_electronics", x_min_mm=1.0, y_min_mm=4.0, z_min_mm=4.0, x_max_mm=60.0, y_max_mm=40.0, z_max_mm=15.0)
        b2 = BoundingBox3D(box_id="DAUGHTER", owner_lane="power_electronics", x_min_mm=58.0, y_min_mm=4.0, z_min_mm=4.0, x_max_mm=75.0, y_max_mm=40.0, z_max_mm=30.0)
        bad = run_mechanical_3d_clearance_critic([cavity, b1, b2], min_wall_clearance_mm=2.5)
        self.assertFalse(bad.passed)
        bad_codes = {f.code for f in bad.findings}
        self.assertIn("MECH-3D-COLLISION", bad_codes)
        self.assertIn("MECH-3D-POTTING-WALL-MARGIN", bad_codes)

        b1_ok = BoundingBox3D(box_id="MAIN", owner_lane="power_electronics", x_min_mm=4.0, y_min_mm=4.0, z_min_mm=4.0, x_max_mm=60.0, y_max_mm=40.0, z_max_mm=15.0)
        b2_ok = BoundingBox3D(box_id="DAUGHTER", owner_lane="power_electronics", x_min_mm=64.0, y_min_mm=4.0, z_min_mm=4.0, x_max_mm=76.0, y_max_mm=40.0, z_max_mm=30.0)
        ok = run_mechanical_3d_clearance_critic([cavity, b1_ok, b2_ok], min_wall_clearance_mm=2.5)
        self.assertTrue(ok.passed)

    def test_three_new_tov_nodes_and_open_source_solver_adapters(self) -> None:
        ir = HardwareIR(
            project_id="tov_v03",
            profile_name="power_ai_hardware",
            magnetics=[
                MagneticAssembly(
                    refdes="T1",
                    core_geometry="EQ22",
                    core_material="MnZn_PC95",
                    ae_mm2=78.5,
                    air_gap_mm=0.42,
                    b_sat_hot_t=0.38,
                    primary_turns=21,
                    secondary_turns=6,
                    faraday_shield_layers=0,
                    target_lm_uh=120.0,
                    max_llk_uh=2.5,
                    max_cps_pf=4.0,
                    max_core_loss_w=1.8,
                )
            ],
        )
        mag = Magnetics3DNode()
        _, _, mv0 = mag.run_single_cycle(ir, topology_step=0)
        self.assertFalse(mv0.passed)
        _, _, mv1 = mag.run_single_cycle(ir, feedback=mv0, topology_step=1)
        self.assertTrue(mv1.passed)
        self.assertLess(mv1.metrics["cps_pf"], 4.0)

        pe = PowerElectronicsNode(l_hotloop_nh=0.532, c_ps_pf=mv1.metrics["cps_pf"])
        _, _, pv = pe.run_single_cycle(ir, topology_step=0)
        self.assertTrue(pv.passed)
        self.assertGreaterEqual(pv.metrics["cemi_worst_margin_db"], 6.0)

        th = ThermalCFDNode(total_loss_w=8.06, peak_die_loss_w=2.95)
        _, _, tv0 = th.run_single_cycle(ir, topology_step=0)
        self.assertFalse(tv0.passed)
        _, _, tv1 = th.run_single_cycle(ir, feedback=tv0, topology_step=1)
        self.assertTrue(tv1.passed)
        self.assertLessEqual(tv1.metrics["t_shell_hotspot_c"], 77.0)

        adapters = [
            KiCadODBRoundTripAdapter(),
            ElmerFEMMagneticsAdapter(),
            OpenEMSFdtdAdapter(),
            PalaceFemAdapter(),
            NgspicePowerEMIAdapter(),
            OpenFOAMThermalAdapter(),
        ]
        for ad in adapters:
            caps = ad.capabilities()
            self.assertTrue(ad.adapter_name)
            self.assertTrue(len(caps.supported_analyses) > 0)

    def test_power_ai_hardware_profile_and_showcase_02_end_to_end(self) -> None:
        profile = load_profile("power_ai_hardware")
        self.assertIn("magnetics_3d", profile["enabled_lanes"])
        self.assertIn("power_electronics", profile["enabled_lanes"])

        ir = HardwareIR(project_id="prof_test", profile_name="power_ai_hardware")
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
        self.assertEqual(set(sched.next_runnable_lanes()), set(profile["enabled_lanes"]))

        # Validate Showcase 02 constitution & ledger strictly
        const_data = yaml.safe_load((SHOWCASE_02_DIR / "constitution.yaml").read_text(encoding="utf-8"))
        const = ConstitutionPolicy.model_validate(const_data)
        self.assertEqual(const.constitution_version, "3.0.0")

        ledger = RiskCompromiseLedger.model_validate_json(
            (SHOWCASE_02_DIR / "signoff_ledger_sample.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ledger.signoff_status, "PASS_WITH_CONDITIONS")

        # Execute Showcase 02 run_demo.py end-to-end
        spec = importlib.util.spec_from_file_location("showcase02_demo", SHOWCASE_02_DIR / "run_demo.py")
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        summary = mod.run_demo()
        self.assertEqual(summary["smt_thermal_122cm2_status"], "UNSAT")
        self.assertEqual(summary["smt_thermal_159cm2_status"], "SAT")
        self.assertTrue(summary["g5_gate_on_reference_inputs_passed"])
        self.assertTrue(summary["mechanical_3d_clearance_passed"])


if __name__ == "__main__":
    unittest.main()
