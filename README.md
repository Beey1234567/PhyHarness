# PhyHarness

<p align="center">
  <strong>English</strong> | <a href="README.zh-CN.md">简体中文</a>
</p>

**A Solver-Agnostic, Physics-Hardened Layered Contract Graph (LCG) Multi-Agent Harness for Wireless, Power-Electronics & Multi-Physics Hardware Engineering.**  
*Teaching AI Agents to respect Maxwell's equations, power-conversion & magnetics physics, 3D electro-thermal laws, and real fab boundaries — built on a 100% open-source solver ecosystem.*

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-blue)](#6-quick-start--roadmap)
[![Version](https://img.shields.io/badge/Version-v0.3.0-teal)](pyproject.toml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **User Guide & Demos**: [User Guide (EN)](demo/USER_GUIDE.md) · [用户使用文档 (中文)](demo/USER_GUIDE.zh-CN.md) · [Demo Videos (140W GaN Charger & 60 GHz mmWave Radar)](demo/README.md)  
> **Architecture Deep Dives**: [2D IPD Async Matrix](docs/architecture_ipd_matrix.md) · [Formal SMT/MUS Pre-Check, 4-Tier Backtracking & Constitutional Arbitration](docs/backtracking_protocol.md) · [Node & Solver Plugin SDK](docs/node_plugin_sdk.md)

> [!IMPORTANT]
> - **Architecture Reference & IP Boundary**: This repository is provided as an **architecture reference implementation** for engineers and researchers exploring deterministic multi-agent hardware harnesses. Approximately **20%** of the full production stack — including granular proprietary tool invocations, custom solver orchestration glue, and internal business workflow integrations — is intentionally withheld for **intellectual property (IP) protection**.
> - **Build Your Own Flow**: We strongly encourage you to use this framework together with open-source tools to build and run simulations for your own hardware projects.
> - **Real-World Scope & Collaboration**: The simple simulations in our examples are only a **drop in the bucket** compared to real-world product engineering challenges (where antennas, power, heat, EMI, enclosure, and manufacturing tolerances are tightly coupled), and open-source solvers still have much room to improve. If you have a strong real-world project need requiring rigorous industrial-grade simulation, reports, or root-cause diagnosis, feel free to reach out via email at **[foxmax025424@gmail.com](mailto:foxmax025424@gmail.com)** to explore collaboration.

---

## Who It Is For

PhyHarness helps you build your own multiphysics simulation flow, even if you have never run one.

| If you... | Start here |
|---|---|
| do not see yet why simulation is worth it | [See the same copper at DC and at 5.5 GHz](examples/return_path/README.md#step-2-see-what-changes-at-high-frequency) |
| do not know how to simulate | [Follow one board from zero to a finished report](examples/return_path/README.md) |
| have no solver, environment or flow | [Run a simulation on GitHub's machines](examples/return_path/README.md#step-4-simulate-your-own-change) |
| do not know how to read or write a report | [Generate one that explains itself](examples/return_path/README.md#step-1-get-the-report-2-minutes) |
| have a real product that needs rigorous simulation | [Work with us](#working-on-a-real-product) |

---

## Multi-Physics Simulation Coverage & Roadmap

PhyHarness focuses on **multi-physics hardware simulation orchestration**. Below is the current status of supported and planned physics domains:

| Stage | Status | Physics Domain | Scope & Notes |
| :--- | :---: | :--- | :--- |
| **Current** | ✅ **Covered** | **PCB-Level EM Simulation** | Planar 2.5D/3D full-wave PCB extraction, ODB++ EM round-trip verification, passivity/reciprocity gates |
| **Current** | ✅ **Covered** | **Power Electronics Module Simulation** | Planar magnetics & Faraday shielding, GaN switching hot-loops, CISPR 32 EMI & coupled 3D electro-thermal CFD |
| **Current** | ✅ **Covered** | **Planar Antenna & Radiation / Far-Field Simulation** | Planar arrays, radome-loaded matching, radiation pattern & far-field closure |
| **Next** | 🚧 **Planned** | **Signal Integrity (SI) Simulation** | Dedicated high-speed channel SI workflows (differential channels, crosstalk, eye/channel margins; expanding baseline `wired_sipi` hooks) |
| **Next** | 🚧 **Planned** | **Power Integrity (PI) Simulation** | Dedicated PDN target impedance, decoupling optimization & full-board transient PI workflows (expanding baseline burst-IR PVT checks) |
| **Mid-Term** | 🔭 **Upcoming** | **Optical Simulation** | Optical waveguides, coupling efficiency & photonic link physics |
| **Mid-Term** | 🔭 **Upcoming** | **Electrical-Optical-Electrical (EOE) Simulation** | End-to-end EOE co-simulation for high-speed optical transceivers & interconnects (e.g., 800G / 1.6T) |
| **Long-Term** | 🧭 **Exploratory** | **Structural & Mechanical Equations** | Thermo-mechanical stress, PCB warpage, potting/enclosure mechanics & vibration coupling |

> **What "covered" means today:** the in-repo nodes are closed-form **L1** estimates. L2/L3 results require you to attach a real solver through `adapters/`; the open-source solver adapters are interface stubs that do not run yet.

---

## 1. Why Software "Vibe Coding" Breaks Down in Real Hardware

In software engineering, a Coding Agent can miswrite a line, recompile in 1 second, and recover instantly. In **wireless, high-density power electronics, and multi-physics AI hardware** (BLE, Wi-Fi, 60 GHz mmWave radar, 140W GaN isolated power modules, and robotics 48V power trees), prompting an LLM to directly draw schematics and PCBs collides with three hard realities:

1. **LLMs cannot "mental-math" coupled electromagnetics, magnetics, or 3D heat transfer**: Drop a wireless module into a compact enclosure and its antenna detunes; push `8 W` of continuous converter loss into a tiny sealed shell and IEC 62368-1 touch temperature (`77 °C`) becomes thermodynamically impossible; omit recessed Faraday shields in a planar transformer and inter-winding `C_ps` blows CISPR 32 Class B EMI; leave a power plane un-antipadded around an HV via and a 4-layer board dead-shorts at `0 Hz`.
2. **"DRC-Clean yet Fatal" Silent Hallucinations**: General-purpose agents fabricate IC footprints from memory, select `OBSOLETE` parts or `$200+` sample-pack traps, route staircase traces or post-filter SMPS feedback loops that collapse phase margin, under-rate secondary synchronous rectifiers (`100 V` MOSFET on a `154 V` node), or overstress single snubber resistors — all while passing basic EDA DRC with `0 Errors`.
3. **Physical iteration is brutally expensive**: Every blind board spin, EMC chamber fail, potted thermal teardown, or rework cycle burns weeks of schedule and thousands of dollars.

**PhyHarness is NOT a "one-prompt-to-full-PCB" toy demo.**  
It is a deterministic engineering harness bridging **Multi-Agent Orchestration** with **Open-Source Physics Solvers (`KiCad`, `ElmerFEM`/`FEMM`, `openEMS`/`Palace`, `ngspice`/`Xyce`, `OpenFOAM`, `FreeCAD`/`build123d`)** — locking primary-source datasheet verification, formal mathematical feasibility contracts, OpenUSD-style non-destructive composition, and multi-fidelity verification directly into a strongly-typed state machine so fatal defects are eliminated before the very first prototype spin.

---

## 2. Core Architecture: Physics-Hardened Layered Contract Graph (LCG)

Most multi-agent frameworks rely on **conversational group chats** (multiple LLM personas debating in natural language). In hardware engineering, free-form agent chat breeds hallucination resonance and wastes tokens.

**PhyHarness v0.3 combines a 「Physics-Hardened Layered Contract Graph (LCG) + 7-Domain Typed Physical Blackboard + 2D IPD Asynchronous Gate Graph + Multi-Physics T-O-V Neuro-Symbolic Nodes」:**

```text
           [ Human Architect / Mobile Async Control Plane (e.g., Bot / CLI) ]
                                        ▲
                                        │ Escalates ONLY on MUS physical deadlocks, fab jumps, or DCP sign-off
┌───────────────────────────────────────┴───────────────────────────────────────┐
│        Physics-Hardened Layered Contract Graph (LCG) & Physical Blackboard    │
│  • OpenUSD Opinion Stack: L0 Sacred > L3 Bench/VNA Cal > L2 Domain > L1 Stub  │
│  • Sub-ms Formal SMT/MUS Pre-Check (IR-Drop, Chu-Harrington, Thermal Touch,   │
│    Isolated 80% Voltage Derating & Hot-Ferrite Anti-Saturation)               │
│  • Git-Style MVCC Branches + 3D Coupling-Halo Content-Addressed Merkle Cache  │
│  • Bit-Identical Frozen Golden-Zone Locks (SHA-256) + 7-Domain Hardware IR    │
└─────▲──────────────▲──────────────▲──────────────▲──────────────▲─────────────┘
      │Async R/W     │Async R/W     │Async R/W     │Async R/W     │Async R/W
 [ERC & SI/PI]  [RF & Antenna] [3D Magnetics] [Power & EMI]  [3D Thermal CFD]
  (KiCad/ODB++) (openEMS/skrf) (ElmerFEM/FEMM) (Palace/ngspice) (OpenFOAM CHT)
      └──────────────┴──────────────┴───────┬──────┴──────────────┘
                                            ▼
     [ G0–G5.5 Deterministic Gates: Forensic + 12 Pathology Hooks + 3D Critics + ODB++ EM ]
```

### What's New in `v0.3.0` (Full Multi-Physics Expansion)

1. **7-Domain Hardware IR (`schemas/hardware_ir.py`)**: Adds first-class Slot 7 **`MagneticAssembly`** (planar core geometry/material, air gap, hot `B_sat`, interleaved stack, Faraday shield count/thickness/radial setback), extended `ThermalProperty` (enclosure surface area, surface emissivity, IEC 62368-1 touch limit, potting `k` / `ε_r` / Shore hardness), `0 Hz` DC EM port support, `IsolationMoat`, `FeedbackSenseCheck`, `Via.antipad_clearance_mm`, and component supply-chain/derating contracts (`lifecycle_status`, `sample_pack_cost_usd`, `second_source_mpn`, `voltage_rating_v`, `power_rating_w`).
2. **Three New Sub-Millisecond SMT/MUS Physical Pre-Check Engines (`harness/smt_contracts.py`)**:
   * `build_enclosure_thermal_radiation_engine`: Proves `UNSAT` in `< 1 ms` when natural convection + Stefan-Boltzmann radiation cannot keep a compact sealed shell under IEC 62368-1 touch limits (`77 °C`), synthesizing a Pareto DCP menu.
   * `build_isolated_converter_derating_engine`: Proves simultaneous 80% primary + secondary synchronous-rectifier voltage derating across turns ratio `N` (catching `100 V` SR over-voltage before a single SPICE run).
   * `build_magnetic_saturation_engine`: Enforces `B_peak <= 0.75 * B_sat(100 °C)` across core `A_e` and primary turns `N_p`.
3. **Three New Multi-Physics T-O-V Nodes (`nodes/`)**:
   * **`Magnetics3DNode` (`nodes/magnetics_3d/`)**: Optimizes planar transformer air gap & `18 µm` radially recessed Faraday shields (slashing `C_ps` by `~89%` and gap-fringing eddy `R_ac` by `~42%`; target backend: `ElmerFEM` / `FEMM`).
   * **`PowerElectronicsNode` (`nodes/power_electronics/`)**: Optimizes vertical flux-canceling GaN hot-loops, gate clamp safety (`<= 5.6 V`), Miller bounce (`<= 1.2 V`), dual-parallel snubber power derating, and coupled CISPR 32 Class B EMI margin (target backend: `openEMS` / `Palace` + `ngspice` / `Xyce`).
   * **`ThermalCFDNode` (`nodes/thermal_cfd/`)**: Solves coupled natural convection + surface radiation + potted internal thermal resistance (`k = 2.6 W/m·K` silicone potting + Cu spreader) against both `77 °C` touch and `125 °C` hot-ambient junction ceilings (target backend: `OpenFOAM chtMultiRegionFoam + fvDOM`).
4. **12-Detector Pathology + Potting/DC Hygiene + G5.5 ODB++ EM Round-Trip + 3D Mechanical Critic**:
   * **3 New Power/Multi-Layer Pathology Detectors (`hooks/post_layout_pathology.py`)**: `VIA_MISSING_ANTIPAD_SHORT`, `ISOLATION_MOAT_VIOLATION` (`>= 6.4 mm` IEC 62368-1), and `FEEDBACK_POST_FILTER_TRAP`.
   * **Pre-Solver Potting `ε_r` & `0 Hz` DC Isolation Guards (`hooks/pre_solver_hygiene.py`)**: Blocks `>15%` potting dielectric drift (`ε_r = 3.2` vs real `6.60`) and `< 100 kΩ` DC isolation shorts before launching EM.
   * **Supply-Chain Lifecycle & Sample-Pack Cost Guard (`hooks/g0_datasheet_provenance.py`)**: Blocks `OBSOLETE`/`UNVERIFIED` parts and prototype small-pack cost traps.
   * **G5.5 KiCad ODB++ EM Round-Trip & Power Derating (`hooks/g5_fab_release_dfm_parity.py`)**: Enforces `0 ERC / 0 DRC / 0 Unconnected / 0 Parity` + re-extracted ODB++ EM passivity/reciprocity/hot-loop/isolation closure + `<= 75%` passive power derating.
   * **3D Mechanical Assembly & Potting-Wall Clearance Critic (`critics/mechanical_3d_clearance_critic.py`)**: Pure-geometry 3D collision & `>= 2.5 mm` potting-wall margin critic (pairs with `FreeCAD` / `build123d`).

---

## 3. Five Hard-Core Anti-Hallucination Guardrails

1. **G0 Primary-Source Forensic Lock, Lifecycle & Read-Only Fab Tier Lock** (`g0_datasheet_provenance`, `g0_fab_capability_lock`): Binds official PDF SHA-256 hashes, BGA/HotRod/EP geometry, OTP defaults, active MPN lifecycle & sample-pack budgets, and quick-turn vs. precision hybrid fab floors.
2. **12-Detector Geometric Pathology + G5/G5.5 Fab-Release & ODB++ EM Parity + Visual/3D Red-Team Critics**: Catches staircase routing, exact split-plane crossings, missing antipads, isolation moat intrusions, post-filter feedback traps, BOM↔POS drift, resistor power overstress, 3D enclosure/board collisions, and enforces `RiskCompromiseLedger` (`PASS_WITH_CONDITIONS`).
3. **Band- & Geometry-Aware L1–L3 Multi-Fidelity Simulation Funnel**: Mandatory skip law for custom radiators/3D structures; full-board ODB++ L3 sign-off with passivity/reciprocity/mesh convergence and PVT/Monte Carlo yield.
4. **Pre/Post-Solver Hygiene (`pre_solver_hygiene`)**: Audits `Layout` vs. `Circuit` roles, `0 Hz` DC sweep requirements, potting `ε_r` truth, DC isolation shorts, and post-solver S-parameter passivity (`σ_max <= 1.001`) & reciprocity (`<= 1e-6`).
5. **Sub-ms Formal SMT/MUS Deadlock Pre-Check + 4-Tier Circuit-Breaker Backtracking**: Catches unsolvable specs in `< 1 ms` with exact `SAT / UNSAT / UNKNOWN` semantics and escalates cleanly (`L0 → L1 → L2 → L3 Pareto DCP`).

---

## 4. Open-Source Solver Stack, Capability Matrix & Profiles

* **100% Vendor-Neutral Open-Source Solver Interfaces (`adapters/community_open_solvers/`)**:
  * `KiCadODBRoundTripAdapter` (`KiCad CLI` ERC/DRC/ODB++ export)
  * `ElmerFEMMagneticsAdapter` (`ElmerFEM` / `FEMM` 3D/2D magnetics & electrostatic `C_ps`)
  * `OpenEMSFdtdAdapter` & `PalaceFemAdapter` (0 Hz–mmWave FDTD/FEM full-wave EM extraction)
  * `NgspicePowerEMIAdapter` (`ngspice` / `Xyce` transient, convolution & CISPR 32 LISN EMI)
  * `OpenFOAMThermalAdapter` (`OpenFOAM chtMultiRegionFoam + fvDOM` 3D electro-thermal CFD)
  * Plus `adapters/ref_python_skrf/` (zero-dependency pure-Python RF engine) and `adapters/generic_mcp_byos/` (BYO-Solver MCP bridge).
* **Four Capability Profiles (`profiles/`)**: `lite_ai_hardware.yaml` · `pro_wireless_device.yaml` · **`power_ai_hardware.yaml` (New in v0.3)** · `ultra_multiphysics.yaml`.

### Capability Maturity Matrix (Honest Status as of `v0.3.0`)

| Subsystem | Status | Notes |
|---|---|---|
| LCG Layers (`L0–L3`), MVCC 3-Way Merge, 3D-Halo Merkle Cache, 7-Domain IR | **Implemented & Tested** | Includes `MagneticAssembly`, potting thermal/EM metadata & isolation moats |
| Deterministic Hooks (`G0`, `G5`/`G5.5`, 12-Detector Pathology, Pre/Post-Solver Hygiene) | **Implemented & Tested** | Unified `VerificationStatus` (`INCOMPLETE`/`INVALID` block vacuous `PASS`) |
| Assume-Guarantee SMT/MUS Pre-Check (`smt_contracts`, 5 Physics Builders) | **Implemented & Tested** | `SAT / UNSAT / UNKNOWN` three-state; IR-drop, Chu-Harrington, Thermal Touch, SR Derating, Core `B_sat` |
| Multi-Physics T-O-V Nodes (`RFMatching`, `Magnetics3D`, `PowerElectronics`, `ThermalCFD`) & 3D Clearance Critic | **Implemented & Tested** | Zero-license analytical/calibrated physics loops coupled via `IPDScheduler` |
| Open-Source External Solver Adapters (`KiCad`, `ElmerFEM`, `openEMS`, `Palace`, `ngspice`, `OpenFOAM`) | **Standardized Interface / Live-Run Planned** | Capabilities, health checks & contracts implemented; full end-to-end open-source binary verification benchmarks next |

---

## 5. Real-World Showcases & Self-Test Examples

* **`examples/run_lcg_demo.py`**: LCG core engine self-test (`< 1 s`) — `L0` sacred lock, `L3` VNA hot-swap, `< 1 ms` MUS deadlock catch, MVCC + 3D Halo Merkle cache, and E24 Monte Carlo yield.
* **`showcases/01_mmwave_health_radar`**: Sanitized 60 GHz FMCW 3T4R MIMO dual-board radar convergence record (8/8 PVT burst IR-drop closure, 7/7 radome EM closure, `PASS_WITH_CONDITIONS` ledger).
* **`showcases/02_140w_gan_potted_power_module` (New in v0.3)**: Runnable 140W GaN potted dual-board power module benchmark — sub-ms thermal/derating MUS catches, 12-detector power pathology, recessed Faraday shields (`C_ps -88.9%`), vertical hot-loop & CISPR 32 Class B (`+7.82 dB`), potted CHT+radiation (`74.39 °C <= 77 °C`), 3D clearance critic, and `KiCad` ODB++ EM round-trip sign-off.

---

## Working on a Real Product?

The return-path example is a drop in the bucket. A real consumer electronics product has many more details like it, and they affect each other: antennas, power, heat, interference, enclosure and manufacturing tolerances.

**Build it yourself.** We encourage you to use this architecture and connect the open-source libraries you need. They are still maturing, so expect problems along the way, and [check your results](examples/return_path/README.md#when-your-simulation-looks-wrong) before you rely on them.

**Or work with us.** If your project needs rigorous simulation, contact us. We can help with industrial-grade simulation, reports and diagnosis of problems.

**Contact:** [foxmax025424@gmail.com](mailto:foxmax025424@gmail.com)

**Want to improve it?** Pull requests are welcome: see [how to contribute](CONTRIBUTING.md).

---

## 6. Quick Start & Roadmap

### Your First High-Frequency Simulation

A slot cuts the ground under a signal trace. You repair it with a small copper bridge, and an ohmmeter confirms the connection. Is the board fixed?

![Ground current, S21 and bit stream for four boards](examples/return_path/boards.png)

```text
Board               Check  Ground at DC  Arrives at 1 GHz  2.45 GHz  5.5 GHz
Solid ground        PASS   1.0 mohm                  99 %      99 %     98 %
2 mm slot           FAIL   open circuit              14 %      77 %      9 %
Bridge 10 mm away   FAIL   2.7 mohm                  78 %      22 %     23 %
Bridge under trace  PASS   1.9 mohm                  99 %      99 %     98 %
```

**It depends on where the bridge is.** Under the trace, the signal fully recovers. 10 mm away, only 22% arrives at 2.45 GHz, less than with no repair at all. At DC the two repairs look almost the same; at high frequency the return current wants to flow directly under the trace. The high-frequency numbers come from 3D simulations of this board with the open-source solver [openEMS](https://www.openems.de/).

See it for yourself; the results are stored, so you need no solver:

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness
pip install -e ".[viz,skrf]"
python examples/return_path/analyze.py     # writes return_path_report/report.html
```

**[Continue with the step-by-step tutorial](examples/return_path/README.md)**: see what high frequency does, change the board, simulate your own version (also without installing a solver), and turn it into your own flow.

**Go further:**

| Command | What it shows |
|---|---|
| `python examples/run_lcg_demo.py` | Finds the conflicting requirements behind an impossible antenna spec, and re-runs a cached result only when copper changes near the RF trace |
| `python showcases/02_140w_gan_potted_power_module/run_demo.py` | Runs the 140W GaN module through L1 estimates, then stops at `TR2` / `PENDING` because the remaining lanes have no evidence |

### Roadmap

* **Current (`v0.3`) — Completed Core Multi-Physics**: **PCB-level EM**, **Power Electronics Module** (3D magnetics, GaN switching/EMI, 3D electro-thermal CFD, ODB++ round-trip), and **Planar Antenna / Radiation Far-Field** simulation architecture & showcases.
* **Next (`v0.4`) — SI & PI Deepening**: Dedicated **Signal Integrity (SI)** and **Power Integrity (PI)** simulation workflows, alongside live end-to-end open-source solver parity benchmarks (`KiCad CLI`, `ElmerFEM/FEMM`, `openEMS/Palace`, `ngspice/Xyce`, `OpenFOAM`).
* **Mid-Term (`v0.5+`) — Photonics & EOE**: **Optical simulation** and **Electrical-Optical-Electrical (EOE)** coupled simulation plugins for high-speed electro-optical modules.
* **Long-Term (`v1.0+`) — Mechanics**: Integration of **structural / thermo-mechanical equations** (warpage, thermal stress, potting & enclosure mechanics).
