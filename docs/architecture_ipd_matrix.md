# 2D IPD Five-Swimlane × Six-Milestone Coordination Matrix

<p align="left">
  <strong>English</strong> | <a href="architecture_ipd_matrix.zh-CN.md">简体中文</a> · <a href="../README.md">Back to README</a>
</p>

PhyHarness replaces the fragile serial waterfall (*schematic → PCB → discover fatal EM/PI bug → spin again*) with a **5-Swimlane × 6-Gate (G0–TR4/DCP)** asynchronous hardware execution graph.

---

## 1. Spatial Authority Layers: A-Surface / B-Surface / Frozen Golden Zones

To prevent agents from overwriting one another on the shared physical blackboard, every 2D/3D spatial entity and LCG parameter falls under one of five spatial & LCG authority regimes:

| Spatial / Layer Zone | Permission Policy | Engineering Meaning |
| :--- | :--- | :--- |
| **L0 Sacred Facts & A-Surface Shell** | `READ_ONLY` | Official datasheet footprints, exterior ID `.step` curvature/hashes, and fab DRC floors. Downstream mutation raises `SacredLayerViolationError`. |
| **L1 Bounds & B-Surface Cavity** | `NEGOTIABLE_LOCK` | Hard interval `FieldBound` contracts + weak stub defaults; interior cavity clearances negotiable under constitutional priority weights. |
| **L2 Domain Opinions + 3D Halo Merkle Cache** | `MVCC_BRANCHABLE` | Swimlane parameters authored on isolated MVCC branches; heavy EM nodes cache by SHA-256 Merkle digest including a $\ge \lambda_0/2$ near-field coupling halo. |
| **L3 Sim-to-Real VNA Overlay** | `SCOPED_HOTSWAP` | Detachable empirical calibration delta layer (`substrate.*`, `calibration.*`); auto-invalidates dependent impedance/EM Merkle caches upon attach/detach. |
| **Frozen Golden Zone (`FROZEN_HASH_LOCK`)** | `BIT_IDENTICAL_LOCK` | Signed-off RF/high-speed trace & via geometry SHA-256 locked (`0 diffs` enforced across all subsequent ECOs and MVCC branch merges). |

---

## 2. Five Swimlanes × Six Gates Coordination Matrix

| Gate | Synchronization Discipline & Core Actions | Mandatory Entry / Sign-Off Deliverables |
| :--- | :--- | :--- |
| **G0: Fact & Fab Gate** | **Revoke blind-drawing authority**: Primary-source forensic lock verifies official datasheet PDF SHA-256, BGA depopulation / asymmetric HotRod geometry, pin-by-pin power/GND/OTP, real orderable MPNs, and `exclude_from_bom` printed structures; locks read-only fab DRC tier. | `Verified_Footprint.json` (with PDF page hashes) + read-only `FabCapabilityContract`. |
| **TR0: Stub Release** | Publish coarse interface stubs (A-surface `.step` outline, stackup preset, multi-board `inter_board_links`, power & band link budget). **All 5 swimlanes launch concurrently with zero wait.** | `Enclosure_Stub.step`, `Stackup_Preset.json`, `Link_Budget.yaml`, `ConstitutionPolicy`. |
| **TR1: Architecture & Spatial Lock** | Semantic ERC intercepts voltage-level mismatches, missing pull-ups, OTP conflicts, and TX-to-TX wiring errors; RF/antenna and mechanical lanes establish initial 3D keepout boxes and functional island isolation. | Zero-semantic-error netlist + Blackboard snapshot `v1` with 3D spatial locks. |
| **TR2: Speculative Asynchronous Sandbox** | **Fast lanes run speculatively** (ERC, conventional routing, high-speed SI/PI complete without waiting for 3D EM); **slow EM lanes converge via the L1–L3 funnel** (vendor PDK `.s2p` for Sub-6 GHz; distributed `MSTEP/MTEE` + Role-Swap for mmWave). If a slow lane expands a B-surface boundary, only intersecting boxes are marked **`DIRTY`** for localized re-run. | Converged domain parameter packs, `0-Error` geometric pathology report, isolated Visual Red-Team review, and `FROZEN_HASH_LOCK`. |
| **TR3: Cross-Domain Co-Existence Gate** | Full-lane rendezvous verification: (1) high-speed wired (USB/MIPI/SPI/FPC) harmonics vs. wireless receiver Desense; (2) realistic enclosure-loaded complex antenna impedance cascaded with RF front-end; (3) multi-antenna $S_{21}$ isolation & 3D mechanical zero-collision; (4) full-board ODB++ 3D DC-IR / PDN / burst transient check. | System-level coexistence health report (any violation invokes the 4-Tier Backtracking Router under constitutional priority). |
| **TR4 / DCP: Yield, PM Alignment & Sign-Off** | (1) Passive tolerance ($\pm 5\%\sim 10\%$) + substrate $D_k/D_f$ Monte Carlo; (2) burst transient IR drop × copper TCR (25–85 °C) × PMIC tolerance PVT corners; (3) **PM Alignment** (range/FOV/power/thermal/BOM/supply-chain); (4) VNA back-annotation baseline and mandatory `RiskCompromiseLedger`. | Gerber / ODB++ / STEP, 4-way parity orderable BOM (`SCH==BOM==POS==PCB`), and `RiskCompromiseLedger` (including `PASS_WITH_CONDITIONS` HW-FW-Assembly-Cal contracts). |

---

## 3. Band- & Structure-Aware L1–L3 Simulation Funnel

| Fidelity Tier | Typical Runtime | Scope & Solver Methods | Mandatory Skip / Boundary Laws |
| :--- | :---: | :--- | :--- |
| **L1 (Calibrated Schematic & Vendor PDK)** | Seconds | Sub-6 GHz lumped matching snapped to vendor `.s2p` PDKs (e.g., Murata); mmWave feeds using calibrated distributed microstrip discontinuity primitives. | **Custom radiators, planar antenna arrays, and 3D coupled structures MUST skip L1 and enter directly at L2.** |
| **L2 (2.5D MoM / Coarse EM)** | Minutes | 2.5D Method of Moments or relaxed-mesh sweeps (`10–15 cells/λ`) paired with zero-token numerical optimizers. | Outputs must pass passivity & reciprocity checks before writing to Blackboard. |
| **L3 (Full-Board ODB++ 3D Sign-Off)** | Hours | True copper thickness, mmWave conductor roughness (Huray model), adaptive mesh convergence (`|ΔS| <= 0.015`), enclosure/battery loading, Monte Carlo & PVT. | **PCB copper and 3D SI/PI (DC-IR/PDN/return paths) MUST import full-board ODB++**; local cutout cropping is permitted only for exterior mechanical enclosure/battery bodies. |
