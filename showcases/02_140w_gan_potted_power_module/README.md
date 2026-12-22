# Showcase 02: 140W GaN Potted Dual-Board Isolated Power Module (`power_ai_hardware`)

> **Zero-Commercial-License End-to-End Multi-Physics Benchmark**  
> Open-Source Target Toolchain: **`KiCad`** (Schematic/PCB/ODB++) · **`ElmerFEM` / `FEMM`** (3D/2D Magnetics & Electrostatic Shield) · **`openEMS` / `Palace`** (0 Hz–1 GHz Full-Wave EM Extraction) · **`ngspice` / `Xyce`** (Transient + Convolution + CISPR 32 EMI) · **`OpenFOAM`** (`chtMultiRegionFoam` + `fvDOM` 3D Conjugate Heat Transfer & Radiation) · **`FreeCAD` / `build123d`** (3D Clearance & Enclosure)


> **Sanitized Real Case Study:** All proprietary schematics, raw ODB++ archives, and local solver workspaces are omitted. Only sanitized constitutional rules, before/after quantitative convergence evidence, and the signed `RiskCompromiseLedger` sample are published here. Solver-grade figures in this README and in the sample ledger are reference values from the verified workflow whose raw solver runs are not included in this repository.

---

## 1. Engineering Target & Dual-Board Topology

High-density isolated power delivery (140W USB-PD 3.1 EPR, `28 V / 5 A`, universal `90–264 Vac` input) inside a sealed, potted palm-sized enclosure is a textbook **strongly coupled multi-physics problem** across 5 interacting domains:

1. **Primary AC-DC & Active-Clamp Flyback (ACF) Mainboard (`62 × 38 mm`, 4-layer, 2 oz Cu)** — Bridge/PFC bus (`380 Vdc`), 650 V GaN ACF half-bridge (`f_sw = 200 kHz`), reinforced `8.0 mm` primary-to-secondary isolation moat (`IEC 62368-1`), and 200 V synchronous rectifier (`ISC151N20NM6ATMA1`) generating an isolated `36 V` intermediate bus.
2. **Planar Micro-Transformer (`EQ22 / MnZn_PC95`, `21T:6T`, `N = 3.50`, `0.42 mm` air gap)** — 6-layer interleaved winding stack (`P1-S1-Sh-P2-S2-P3`) with `4 × 18 µm` radially recessed Faraday shields.
3. **Orthogonal Secondary Buck-PD Daughterboard (`38 × 26 mm`, 4-layer, 2 oz Cu)** — Monolithic 100 V half-bridge GaN (`f_sw = 800 kHz`) with vertical flux-canceling hot loop (`0.532 nH`), dual-parallel `3.0 Ω / 0.5 W` 0805 pulse-rated RC snubber, and `28 V / 5 A` USB-C PD 3.1 output.
4. **Full-Cavity Potted Enclosure (`80 × 46 × 34 mm`, `125.1 cm³`, `159.3 cm²`)** — `k = 2.6 W/(m·K)` soft silicone potting (`Shore 00-50`, `ε_r = 6.60`), `0.10 mm` copper/graphite internal heat spreader, and matte high-emissivity (`ε ≥ 0.90`) flame-retardant PC shell.

---

## 2. Eight Real Multi-Physics Bugs Caught & Closed by PhyHarness v0.3

| # | Bug Caught Pre-Tape-Out | PhyHarness v0.3 Guardrail | Quantified Fix & Verification Closure |
|---|---|---|---|
| 1 | **Secondary 100 V SR MOSFET Over-Voltage** (`154.1 V` blocking > `80 V` derated) | `build_isolated_converter_derating_engine` (sub-ms SMT/MUS) | Proved `UNSAT` for 100 V class across all `N`; upgraded to 200 V `ISC151N20NM6ATMA1` (`154.1 V < 160 V` PASS) |
| 2 | **Sealed `70×40×30 mm` (`122 cm²`) Shell Touch-Temp Deadlock** (`86.4 °C > 77 °C` IEC 62368-1) | `build_enclosure_thermal_radiation_engine` + `ThermalCFDNode` | Proved `UNSAT` at `122 cm²` for `8.06 W` loss; expanded to low-risk `80×46×34 mm` (`159.3 cm²`) → **`74.39 °C <= 77 °C` PASS** |
| 3 | **Unpotted Trapped-Air Thermal Runaway** (`196 °C` burnout vs `125 °C` limit) | `ThermalCFDNode` | Full-cavity `k = 2.6 W/(m·K)` silicone potting + `0.10 mm` Cu wrap drops peak junction to **`80.1 °C @ 25 °C`** and **`93.1 °C @ 40 °C`** |
| 4 | **Transformer Inter-Winding CM EMI Failure** (`C_ps = 24.03 pF` → CISPR 32 `+0.49 dB FAIL`) | `Magnetics3DNode` + `PowerElectronicsNode` | Added `4 × 18 µm` radially recessed Faraday shields: `C_ps` slashed **`24.03 pF → 2.67 pF (-88.9%)`**, shield eddy `R_ac` cut **`-41.8%`**, CISPR 32 margin jumps to **`+7.82 dB PASS`** |
| 5 | **Single `0805` Snubber Resistor Power Overstress** (`0.72 W > 0.50 W` rating) | `g5_fab_release_dfm_parity` (`ComponentPowerDeratingCheck`) | Split into dual-parallel `3.0 Ω / 0.5 W` pulse-rated 0805 resistors (`0.36 W/part <= 75%` derating PASS) |
| 6 | **Potting Dielectric `ε_r` Model Mismatch & Inner-Plane Antipad Short** | `pre_solver_hygiene` (`ε_r` drift + `0 Hz` DC check) + `post_layout_pathology` (Detectors 10–12) | Enforced real datasheet `ε_r = 6.60` (`C_SW = 1.54 pF`), explicit inner-plane antipads, `8.0 mm` moat (`-89.51 dB @ 12 MHz`), and pre-filter FB sensing |
| 7 | **Supply-Chain Lifecycle & Prototype Pack Cost Trap** (`OBSOLETE` MPN / `$200+` lab pack) | `g0_datasheet_provenance` (`lifecycle_status` + `sample_pack_cost_usd`) | Blocked obsolete/high-MOQ parts before layout; locked active second-sourced production MPNs |
| 8 | **KiCad → ODB++ → Open-Source EM Production Closure** | `g5_fab_release_dfm_parity` (`ODBEMRoundTripSpec`) | Dual-board `0 ERC / 0 DRC / 0 Unconnected / 0 Parity` + ODB++ EM re-extraction (`σ_max = 1.000`, `rec_err < 1e-17`, pri-sec `-89.51 dB`, sec loop `0.532 nH`) |

---

## 3. Artifacts & Visual Walkthrough

- [PhyHarness_140W_GaN_Charger_Demo_1080p.mp4](../../demo/PhyHarness_140W_GaN_Charger_Demo_1080p.mp4): Full 1080p walkthrough video of the multi-physics workflow (see also [demo/README.md](../../demo/README.md)).
- [constitution.yaml](constitution.yaml): Sanitized constitutional rules (`ART-00` Veto 100 down to `ART-05` BOM 35) with deterministic conflict arbitration playbooks.
- [signoff_ledger_sample.json](signoff_ledger_sample.json): Schema-validated `RiskCompromiseLedger` (`PASS_WITH_CONDITIONS`) recording verified margins, operating contracts, and deferred EVT qualification gates.
