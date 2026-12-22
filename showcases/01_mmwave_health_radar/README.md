# Showcase 01: 60 GHz FMCW 3T4R MIMO Desktop Health Radar (Sanitized Real Case Study)

This showcase summarizes a real dual-board millimeter-wave consumer hardware design (**44×44 mm 4-layer Rogers RO4835LoPro + FR4 hybrid radar core board + 4-layer HMI/PMIC base board + 34-pin shielded Type-D FPC**) driven through the PhyHarness engineering methodology.

> All proprietary schematics, raw ODB++ archives, and local commercial workstation paths are omitted. Only sanitized constitutional rules, before/after quantitative convergence evidence, and the signed `RiskCompromiseLedger` sample are published.

---

## 1. Before-vs-After Quantitative Convergence Summary

| Engineering Domain | Initial Baseline (Before Guardrails) | Final Converged Result (After PhyHarness Closure) | Constitutional Limit | Guardrail That Caught / Closed It |
| :--- | :--- | :--- | :--- | :--- |
| **1.0 V RF Rail 1.4 A Chirp Transient IR Drop** | `0.565 V` (**FAIL** — severe under-voltage reset on `0.10 mm` trace!) | **`0.9602 – 1.0446 V`** (`8/8` PVT corners, `25–85 °C × ±1.5%`, **PASS**) | `[0.950, 1.050] V` | Full-Board ODB++ 3D PI + Power-Pin-Only Hook + `COND-FW-01` (`BUCK2=1.035 V` Forced-PWM) |
| **4 MHz VCO/RF Rail SMPS Ripple** | Ideal lumped estimate (retired) | **`38.0 / 8.7 µVpp`** (3D PI FEM transfer impedance, **>131× margin**) | `<= 5.0 mVpp` | Pre-Solver Full-ODB++ Rule + Post-Solver Passivity (`max_sv = 0.9996`) |
| **60 GHz Radome-Loaded 7-Port Array Matching** | Bare-board 2/7 ports `<= -10 dB` (worst `-4.95 dB`) | **`7/7` ports `<= -13.06 dB`** @ 62 GHz, TX–RX isolation **`-38.15 dB`** | `<= -12 dB` / `<= -25 dB` | L2/L3 Radome 2.5D MoM Planar EM (20/25 cpw) + Role-Swap Co-Sim |
| **USB 2.0 Differential Control & EMI** | Uncoupled `0.10/0.12 mm`, Skew `3.80 mm` | **90 Ω coupled pair**, Skew `< 0.30 mm`, 1 GHz `SCD21` improved **`21.4 dB`** | `90 Ω ±10%` | 3D SI PA-SI + `FROZEN_HASH_LOCK` (97 RF/USB segs, `0 diffs` across ECOs) |
| **34-Pin Inter-Board SPI Overshoot** | Unshielded FFC `3.636 V` (**FAIL** `> 3.60 V`) | **Shielded Ground-Backed Type-D FPC + 33 Ω**: **`3.391 V`** (`2.8%` overshoot) | `<= 3.60 V` | Multi-board `inter_board_links` + `COND-ASM-01` |
| **Primary-Source Footprint & BOM Authenticity** | 10 latent P0/P1 defects (25-ball fake BGA, symmetric QFN on HotRod, fabricated MPNs) | **`0` P0/P1 defects**, exact 161-ball BGA & `8/5/8/5` HotRod, **`78/78` + `75/75` 4-way parity** | `0` forensic errors | `g0_datasheet_provenance` Primary-Source Forensic Lock |
| **Non-RF PCB Routing Quality** | Staircase zig-zag segments (`DRC = 0` blind spot!) | **100% 45° octilinear**, `0` staircase findings, `0` RF/USB lock diffs | `0` pathology errors | `post_layout_pathology` + Visual Red-Team Critic |
| **2D-MIMO Posture DOA Accuracy** | Uncalibrated `4.0°` (**FAIL**) | Calibrated **`< 0.3°`** (500-trial coupled Monte Carlo, **PASS**) | `<= 3.0°` | `COND-CAL-01` Factory 12-Ch Calibration Contract |

![Sanitized 60 GHz Radar Convergence Summary](fig_mmwave_convergence_summary.png)

---

## 2. Artifacts in This Showcase

- [constitution.yaml](constitution.yaml): Sanitized 6-article priority constitution (`ART-00` Veto 100 down to `ART-05` BOM 35) with deterministic conflict playbooks.
- [signoff_ledger_sample.json](signoff_ledger_sample.json): Schema-validated `RiskCompromiseLedger` (`PASS_WITH_CONDITIONS`) demonstrating mandatory risk disclosure, 4 independent critics, and HW-FW-Assembly-Calibration operating contracts.
- [generate_summary_chart.py](generate_summary_chart.py): Reproducible script that generates `fig_mmwave_convergence_summary.png` directly from the verified quantitative metrics above.
