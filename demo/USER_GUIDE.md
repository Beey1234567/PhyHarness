# PhyHarness User Guide

<p align="left">
  <strong>English</strong> | <a href="USER_GUIDE.zh-CN.md">简体中文</a> · <a href="README.md">Demo Hub & Videos</a> · <a href="../README.md">Back to README</a>
</p>

Welcome to **PhyHarness (`v0.3.0`)** — a solver-agnostic, physics-hardened **Layered Contract Graph (LCG)** multi-agent harness for wireless, power-electronics, and multi-physics hardware engineering built on a 100% open-source solver ecosystem.

> [!IMPORTANT]
> **Architecture Reference & IP Notice**: This repository serves as an **architecture reference implementation**. Roughly **20%** of the production stack (fine-grained tool invocations and internal business workflow integrations) is intentionally withheld for IP protection. See the [Multi-Physics Coverage & Roadmap](../README.md#multi-physics-simulation-coverage--roadmap) for completed vs. planned simulation domains.

This guide walks you through installation, selecting a capability profile, running the built-in self-tests and showcases, wiring deterministic guardrails into your hardware workflow, connecting open-source or BYO-Solver MCP backends, and troubleshooting common gate blocks.

---

## 1. Prerequisites & Installation

### System Requirements
* **Python**: `3.10+`
* **OS**: Windows, Linux, or macOS
* **Core Dependencies**: `pydantic>=2.5`, `numpy>=1.24`, `pyyaml>=6.0` (zero commercial EDA licenses required for the core LCG engine, all deterministic hooks, and built-in multi-physics T-O-V nodes)

### Install Locally

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness

# Minimal core install
pip install -e .

# Recommended: include matplotlib visualization, Z3 SMT solver, scikit-rf, and dev tools
pip install -e ".[viz,z3,skrf,dev]"
```

### Verify Your Installation (10-Second Smoke Check)

```bash
# 1. Run the full deterministic unit test suite
python -m unittest discover -s tests -v

# 2. Run the 6-pillar LCG core self-test (< 1 second)
python examples/run_lcg_demo.py

# 3. Run Showcase 02: 140W GaN potted power module full multi-physics benchmark
python showcases/02_140w_gan_potted_power_module/run_demo.py
```

If all three commands exit with code `0`, your local PhyHarness environment is ready.

---

## 2. Choosing a Capability Profile

PhyHarness ships four built-in YAML capability profiles in [`profiles/`](../profiles/) so you can match verification rigor to your hardware class:

| Profile | Target Hardware | Max Fidelity | Enabled Lanes | Key Guardrails |
| :--- | :--- | :---: | :--- | :--- |
| **`lite_ai_hardware`** | General MCU / AIoT boards (minutes-scale) | `L1` | `erc_semantic`, `wired_sipi`, `dfm_bom` | G0 Forensic Lock, Quick-Turn Fab Lock, Pathology Hook, Frozen-Zone Lock |
| **`pro_wireless_device`** | Compact BLE / Wi-Fi / UWB / 60 GHz mmWave devices (hours-scale) | `L3` | Above + `rf_matching`, `antenna_enclosure` | L1–L3 RF/EM funnel, Full-ODB++ 3D SI/PI PVT, Visual Red-Team Critic, RF Monte Carlo |
| **`power_ai_hardware`** | 140W GaN/SiC chargers, 48V robotics power trees, potted isolated modules | `L3` | `erc_semantic`, `wired_sipi`, `magnetics_3d`, `power_electronics`, `thermal`, `dfm_bom` | G5.5 ODB++ EM round-trip, 3D Mechanical Clearance Critic, CISPR 32 EMI, IEC 62368-1 `77 °C` touch limit |
| **`ultra_multiphysics`** | High-density electro-thermal-magnetic-acoustic-optical systems | `L3` | All lanes (dynamically extensible via `IPDScheduler.register_lane`) | Full coupled multi-physics sign-off & custom domain plugins |

Load any built-in profile programmatically:

```python
from profiles import load_profile

cfg = load_profile("power_ai_hardware")
print(cfg["fab_tier"], cfg["max_fidelity"], cfg["enabled_lanes"])
```

---

## 3. Six-Stage End-to-End Hardware Workflow

PhyHarness replaces unconstrained LLM group chats with a **6-stage deterministic state machine** backed by a 7-domain `HardwareIR` (including Slot 7 `MagneticAssembly`, potting thermal/EM metadata, `IsolationMoat`, and `FeedbackSenseCheck`) and `LCGLayerStack`.

### Stage 1 — Lock Sacred Ground Truth (`L0`) & Run `G0` Forensic / Supply-Chain / Fab Gates

Pin immutable physical ground truth into `L0_SACRED_FACTS` and validate primary-source component provenance, lifecycle status, and fabrication rules before any layout runs:

```python
from harness import FieldBound, LCGLayerStack
from hooks import run_g0_datasheet_forensic_lock, run_g0_fab_capability_lock

layers = LCGLayerStack()
layers.lock_l0_sacred({
    "sacred.id_a_surface.step_sha256": "<verified-step-sha256>",
    "sacred.fab.min_trace_mm": 0.089,
})
layers.set_l1_architecture(
    stub_defaults={"substrate.dk": 4.25, "antenna.z_clearance_mm": 1.2},
    bounds=[
        FieldBound(key_path="substrate.dk", min_value=2.0, max_value=6.0, owner_article_id="ART-02"),
        FieldBound(key_path="antenna.z_clearance_mm", min_value=0.5, max_value=4.0, owner_article_id="ART-04"),
    ],
)

# Any downstream attempt to mutate an L0 key immediately raises SacredLayerViolationError.
# Hot-plug measured first-article VNA/bench drift non-destructively via L3:
invalidated = layers.attach_l3_calibration("L3_VNA_Lot1_Cal", {"substrate.dk": 4.46})
```

* **`run_g0_datasheet_forensic_lock(ir)`**: Verifies official PDF SHA-256 hashes, page refs, BGA/HotRod/EP geometry, factory OTP defaults, real orderable MPNs, `OBSOLETE`/`UNVERIFIED` lifecycle blocking, sample-pack cost traps, and `SCH == BOM == POS == PCB` parity.
* **`run_g0_fab_capability_lock(ir, fab_tier=...)`**: Enforces read-only quick-turn vs. precision RF hybrid fab limits (e.g., `≥ 3.5 mil` FR4; mandatory `ImAg` finish at `≥ 24 GHz`).

### Stage 2 — Sub-Millisecond Assume-Guarantee Deadlock Pre-Check (`SMT / MUS`)

Before burning hours of 3D EM, SPICE, or CFD compute, run formal physical necessary-condition checks using the 5 built-in builders in `harness/smt_contracts.py`:

* `build_ohmic_ir_drop_necessary_contract` — high-current burst DC-IR lower bound
* `chu_harrington_efficiency_ceiling` — compact antenna efficiency physical ceiling
* `build_enclosure_thermal_radiation_engine` — sealed-enclosure convection + radiation `77 °C` touch-limit proof
* `build_isolated_converter_derating_engine` — simultaneous 80% primary + secondary SR voltage derating across turns ratio `N`
* `build_magnetic_saturation_engine` — hot-ferrite anti-saturation (`B_peak <= 0.75 * B_sat(100 °C)`)

```python
from harness import (
    AssumeGuaranteeContractEngine,
    DesignVariable,
    FormalContract,
    build_ohmic_ir_drop_necessary_contract,
)

engine = AssumeGuaranteeContractEngine(
    variables=[DesignVariable(name="power_trace_width_mm", lower=0.10, upper=5.00, unit="mm")],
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
            relaxation_hint="Switch 1.0 V RF rail to full In2.Cu polygon pour.",
            linear_coeffs={"power_trace_width_mm": 1.0},
            linear_rhs=0.15,
            predicate=lambda env: env["power_trace_width_mm"] <= 0.15,
        ),
    ],
)
report = engine.check_feasibility()
# Strict three-state FeasibilityStatus: SAT / UNSAT / UNKNOWN
# On UNSAT, extracts Minimal Unsat Core (MUS) and constitutional Pareto DCP options in < 1 ms.
```

### Stage 3 — Git-Style MVCC Branches & 3D Coupling-Halo Merkle Cache

Fork competing design branches concurrently with `MVCCWorkspace` and skip redundant 3D EM runs safely via `SpatialHaloMerkleCache`:

```python
from harness import MVCCWorkspace, MerkleNodeSubscription, SpatialHaloMerkleCache

ws = MVCCWorkspace(base_ir, layers)
exp = ws.fork_branch("exp/clearance-1p95mm", from_branch="main")
exp.layers.write_l2_opinion("id_dcp", {"antenna.z_clearance_mm": 1.95}, author="Architect")
ws.commit("exp/clearance-1p95mm", author="Architect", message="Increase B-surface clearance")

cache = SpatialHaloMerkleCache()
sub = MerkleNodeSubscription(
    node_id="em_3d_rf",
    board_id="MAIN_REV1",
    target_nets=["RF_FEED_2G4"],
    halo_radius_mm=4.0,  # >= lambda_0 / 2 coupling halo
)
record = cache.evaluate_or_skip(exp.ir, exp.layers, sub, run_em_callable)
```

* Editing an unrelated LED resistor outside the `4.0 mm` halo hits cache in `0 ms`.
* Any copper trace, via, plane, or 3D component moving inside the coupling halo invalidates the digest and forces re-verification.
* Lock signed-off RF or high-speed nets with `blackboard.freeze_golden_zone(...)` (`FROZEN_HASH_LOCK`).

### Stage 4 — 12-Detector Pathology, `G5`/`G5.5` ODB++ Parity & Dual Red-Team Critics

Catch "0-DRC-Error" silent defects before simulation and tape-out:

* **`run_post_layout_pathology_scan(board)`** (12 vector detectors): staircase routing, excess tortuosity, unmitered RF `90°` bends, analytical GND split/missing-plane crossings, missing companion return vias, missing CPWG stitching vias, dangling stubs, SMPS switching-node detours/vias, non-RF traces crossing RF projections, plus **`VIA_MISSING_ANTIPAD_SHORT`**, **`ISOLATION_MOAT_VIOLATION`** (`≥ 6.4 mm` IEC 62368-1), and **`FEEDBACK_POST_FILTER_TRAP`**.
* **`run_g5_fab_release_dfm_parity(...)`**: Catches BOM ↔ POS RefDes drift, unauthorized SMD via-in-pad, EP paste coverage outside `[45%, 65%]`, Gerber Job stackup drift, regulator `COUT_MAX` violations, `6.0 mm` connector mating-corridor collisions, passive resistor power derating (`<= 75%`), and **G5.5 KiCad ODB++ EM round-trip closure** (`0 ERC / 0 DRC / 0 Unconnected / 0 Parity` + EM passivity/reciprocity/hot-loop/isolation).
* **Dual Critics**: `VisualRedTeamCritic` (isolated layered 2D board inspection) and `Mechanical3DClearanceCritic` (3D multi-board collision & `≥ 2.5 mm` potting-wall margin checks).

### Stage 5 — Multi-Physics `T-O-V` Nodes & 4-Tier Circuit-Breaker Backtracking

Each domain node strictly separates **T (Topology)**, **O (Zero-LLM-Token Numerical Optimization)**, and **V (Solver Verification)**:

* `nodes/rf_matching/` — Broadband E24 parasitic-aware matching + 500-trial `±8%` Monte Carlo yield
* `nodes/magnetics_3d/` — Planar transformer air-gap & radially recessed Faraday shield optimization
* `nodes/power_electronics/` — Vertical flux-canceling hot-loops, GaN gate/Miller safety & CISPR 32 Class B EMI
* `nodes/thermal_cfd/` — Coupled natural convection + surface radiation + silicone potting CHT closure
* `IPDScheduler.select_starting_fidelity(port)` automatically enforces the **Skip-L1 Law** for custom radiators and 3D structures; `BacktrackingRouter` escalates failures cleanly (`L0 → L1 → L2 → L3 Human Pareto DCP`).

### Stage 6 — Remote `StateManifest` & Mandatory `RiskCompromiseLedger`

Final sign-off always produces:
1. **`RiskCompromiseLedger`**: Structured disclosure of modeling approximations, closest fab margins, disabled domains, passed independent critics, frozen-zone zero-diff check, and `PASS_WITH_CONDITIONS` operating contracts.
2. **`StateManifest`**: Compact traffic-light JSON safe to forward to a remote human control plane while keeping raw CAD/ODB++/STEP/Touchstone archives strictly local.

---

## 4. Open-Source Solver Ecosystem & BYO-Solver MCP Setup

PhyHarness provides standardized 100% open-source solver interfaces in [`adapters/community_open_solvers/`](../adapters/community_open_solvers/) plus a vendor-neutral **BYO-Solver MCP bridge** in [`adapters/generic_mcp_byos/`](../adapters/generic_mcp_byos/):

| Physics Domain | Open-Source Adapter | Target Backend |
| :--- | :--- | :--- |
| Schematic / PCB / ODB++ | `KiCadODBRoundTripAdapter` | `KiCad CLI` |
| 3D/2D Magnetics & Electrostatic `C_ps` | `ElmerFEMMagneticsAdapter` | `ElmerFEM` / `FEMM` |
| 0 Hz–mmWave Full-Wave EM | `OpenEMSFdtdAdapter`, `PalaceFemAdapter` | `openEMS` / `Palace` |
| Circuit Transient & CISPR 32 EMI | `NgspicePowerEMIAdapter` | `ngspice` / `Xyce` |
| 3D Conjugate Electro-Thermal CFD | `OpenFOAMThermalAdapter` | `OpenFOAM (chtMultiRegionFoam + fvDOM)` |
| Reference Pure-Python RF Engine | `RefPythonRFAdapter` | Built-in `numpy` / optional `scikit-rf` |

Configure external MCP or CLI endpoints strictly via environment variables:

```bash
export PHYHARNESS_CIRCUIT_MCP_URL="http://127.0.0.1:8801/mcp"
export PHYHARNESS_EM_MCP_URL="http://127.0.0.1:8802/mcp"
export PHYHARNESS_SIPI_MCP_URL="http://127.0.0.1:8803/mcp"
export PHYHARNESS_KICAD_CLI="/usr/bin/kicad-cli"
```

Every solver call passes through capability negotiation (`SolverAdapter.validate_request`), pre-solver hygiene (including potting `ε_r` truth and `0 Hz` DC isolation checks), and post-solver sanity checks (`max(svd(S)) <= 1.001`, reciprocity `<= 1e-6`, mesh convergence `|ΔS| <= 0.015`).

To implement your own custom physics node or adapter, see [`docs/node_plugin_sdk.md`](../docs/node_plugin_sdk.md).

---

## 5. Watch the Real-World Demo Videos

Explore both full-stack hardware demos in this [`demo/`](README.md) directory:

1. **140W Ultra-Compact Potted GaN Fast Charger** — [PhyHarness_140W_GaN_Charger_Demo_1080p.mp4](PhyHarness_140W_GaN_Charger_Demo_1080p.mp4)
   Full-stack power electronics workflow across 3D planar magnetics, dual-board full-wave EM & transient co-simulation, CISPR 32 Class B EMI verification, and 3D electro-thermal CFD closure.
2. **60 GHz Desktop mmWave Health Radar Assistant** — [English Video](PhyHarness_60GHz_DeskRadar_Demo_EN_1080p.mp4) | [简体中文视频](PhyHarness_60GHz_DeskRadar_Demo_ZH_1080p.mp4)
   End-to-end dual-board 60 GHz FMCW 3T4R MIMO workflow featuring remote async dispatch, 1.4 A burst PI PVT closure, radome-loaded array EM convergence, frozen RF/USB zones, and conditional sign-off.

---

## 6. Troubleshooting & Common Gate Blocks

| Symptom / Exception | Root Cause | Recommended Fix |
| :--- | :--- | :--- |
| `SacredLayerViolationError` | A downstream domain lane attempted to overwrite an `L0_SACRED_FACTS` key (e.g., ID A-surface hash or fab DRC floor). | Write refinements to `L2_DOMAIN_OPINIONS` inside `L1` bounds, or escalate to a human DCP if an `L0` requirement truly changed. |
| `CalibrationScopeViolationError` | `L3_SIM2REAL_CALIBRATION` attempted to override a non-calibration parameter. | Restrict `L3` overlays strictly to physical material, parasitic, or VNA/bench calibration prefixes (`substrate.*`, `cal.*`, etc.). |
| `FrozenZoneViolationError` | An ECO modified geometry inside a signed-off `FROZEN_HASH_LOCK` net group. | Revert the accidental edit on the locked net, or explicitly unfreeze and re-verify the full EM/SI gate if intentional. |
| `VerificationStatus.INCOMPLETE` / `INVALID` | Missing required inputs, empty collections, or `NaN`/`Inf` values fed into a deterministic hook (`G0`, `G5`, pathology, hygiene). | Provide complete, finite engineering inputs — PhyHarness deliberately blocks vacuous `PASS` verdicts. |
| `FeasibilityStatus.UNKNOWN` from SMT pre-check | An opaque nonlinear predicate could not be proven `UNSAT` mathematically within sampling budget. | Add conservative linear or monotone outer-bound metadata (`linear_coeffs` / `monotone_directions`), or proceed to `L1/L2` numerical evaluation. |
| Pre-solver potting `ε_r` or `0 Hz` DC block | Assumed potting `ε_r` drifted `> 15%` from datasheet value (`6.60`), or `0 Hz` DC isolation dropped `< 100 kΩ` (e.g., missing inner-plane antipad). | Update dielectric model to verified datasheet `ε_r` and add inner-plane antipad clearances before re-running EM. |
| Unexpected 3D EM cache miss | Copper trace, via, reference plane, or 3D component changed within the `SpatialHaloMerkleCache` coupling halo (`≥ λ₀/2`). | Expected physical protection — verify whether the nearby edit perturbs near-field coupling before accepting the new EM run. |

---

## 7. Further Reading

* [2D IPD Asynchronous Matrix](../docs/architecture_ipd_matrix.md)
* [Formal SMT/MUS Pre-Check, 4-Tier Backtracking & Constitutional Arbitration](../docs/backtracking_protocol.md)
* [Third-Party Physics Node & Solver Adapter SDK](../docs/node_plugin_sdk.md)
* [Showcase 01 — 60 GHz FMCW Health Radar](../showcases/01_mmwave_health_radar/README.md)
* [Showcase 02 — 140W GaN Potted Power Module](../showcases/02_140w_gan_potted_power_module/README.md)
