# PhyHarness Demos & User Documentation

<p align="left">
  <strong>Demo Index</strong> · <a href="USER_GUIDE.md">User Guide (English)</a> · <a href="USER_GUIDE.zh-CN.md">用户使用文档（简体中文）</a> · <a href="../README.md">Back to README</a>
</p>

This directory contains the **PhyHarness `v0.3.0` User Guide** (English & Simplified Chinese) and **end-to-end 1080p hardware engineering demo videos** demonstrating how PhyHarness orchestrates multi-agent hardware workflows, formal SMT/MUS feasibility gates, 12-detector layout pathology checks, and multi-physics solver co-simulation across two real-world hardware domains: **Power Electronics (140W GaN Potted Fast Charger)** and **60 GHz Millimeter-Wave RF (Desktop Health Radar Assistant)**.

---

## 1. Directory Contents

| File | Category | Language | Resolution / Format | Size | Description |
| :--- | :--- | :--- | :--- | ---: | :--- |
| [USER_GUIDE.md](USER_GUIDE.md) | User Documentation | English | Markdown | — | Complete `v0.3.0` installation, 4 profiles, 7-domain LCG/hooks/solver walkthrough, open-source & BYO-Solver MCP setup & troubleshooting |
| [USER_GUIDE.zh-CN.md](USER_GUIDE.zh-CN.md) | 用户使用文档 | 简体中文 | Markdown | — | 完整 `v0.3.0` 安装配置、四档 Profile、七域 LCG/门禁/求解器端到端实操指南、开源与 BYO-Solver MCP 接入及排错 |
| [PhyHarness_140W_GaN_Charger_Demo_1080p.mp4](PhyHarness_140W_GaN_Charger_Demo_1080p.mp4) | Demo Video (Power Electronics) | 中文 / Bilingual UI | 1920×1080 @ 30fps (02:08) | 44.3 MB | End-to-end ultra-compact potted 140W GaN fast charger multi-physics design & sign-off walkthrough |
| [PhyHarness_60GHz_DeskRadar_Demo_ZH_1080p.mp4](PhyHarness_60GHz_DeskRadar_Demo_ZH_1080p.mp4) | Demo Video (60 GHz mmWave) | 简体中文 | 1920×1080 @ 30fps (01:17) | 28.8 MB | Desktop 60 GHz mmWave radar assistant end-to-end harness & async mobile dispatch walkthrough (ZH) |
| [PhyHarness_60GHz_DeskRadar_Demo_EN_1080p.mp4](PhyHarness_60GHz_DeskRadar_Demo_EN_1080p.mp4) | Demo Video (60 GHz mmWave) | English | 1920×1080 @ 30fps (01:17) | 34.1 MB | Desktop 60 GHz mmWave radar assistant end-to-end harness & async mobile dispatch walkthrough (EN) |

> **Tip for GitHub Web Viewing**: Click any `.mp4` file link above and select **View raw** / **Download** (or clone the repository locally) to play the full 1080p video smoothly. All videos use H.264/AAC with `faststart` streaming headers and stay below 45 MB per file for fast cloning without Git LFS bandwidth limits.

---

## 2. Featured Demo Highlights

### Demo A — 140W Ultra-Compact Potted GaN Fast Charger (`PhyHarness_140W_GaN_Charger_Demo_1080p.mp4`)

Visual companion to [`showcases/02_140w_gan_potted_power_module`](../showcases/02_140w_gan_potted_power_module/README.md) (`power_ai_hardware` profile), demonstrating a full-stack isolated power electronics loop across 5 interacting physical domains:

* **Sub-ms Formal Feasibility Pre-Check**: Caught secondary 100 V synchronous rectifier over-voltage (`UNSAT` across turns ratio `N`, forcing upgrade to 150–200 V class) and compact sealed-shell touch-temperature deadlocks (`> 77 °C` IEC 62368-1) before launching heavy 3D simulations.
* **3D Planar Magnetics & Recessed Faraday Shielding**: `EQ22` interleaved planar transformer (`0.42 mm` air gap) with radially recessed Faraday shields slashes inter-winding `C_ps`, suppresses gap-fringing eddy losses, and closes high-efficiency planar magnetics.
* **Full-Wave Dual-Board EM, Cascaded Co-Simulation & CISPR 32 Class B EMI**: Enforced real silicone potting permittivity (`ε_r = 6.60`), caught inner-plane HV antipad shorts and post-filter feedback traps, closed vertical flux-canceling GaN hot-loops (`< 1.1 nH`), and verified CISPR 32 Class B conducted EMI margin.
* **3D Conjugate Electro-Thermal CFD & Mechanical Closure**: Full-cavity thermal potting (`k = 2.6 W/(m·K)`) + internal copper heat spreader + matte high-emissivity enclosure (`ε ≥ 0.90`) brings continuous 140W full-load touch temperature below **`77 °C`** and peak silicon junctions well below **`125 °C`**.

---

### Demo B — 60 GHz Desktop mmWave Health Radar Assistant (`PhyHarness_60GHz_DeskRadar_Demo_ZH_1080p.mp4` / `_EN_1080p.mp4`)

Visual companion to [`showcases/01_mmwave_health_radar`](../showcases/01_mmwave_health_radar/README.md) (`pro_wireless_device` profile), demonstrating a dual-board **60 GHz FMCW 3T4R MIMO** wireless hardware engineering loop:

* **Asynchronous Control Plane + Local Deterministic Harness**: Remote mobile/CLI task dispatch drives local LCG verification while raw ODB++, STEP, and Touchstone files remain strictly on the workstation; only compact `StateManifest` JSON & Pareto DCP menus cross the control plane.
* **1.4 A Burst Transient PI Closure**: Caught a fatal `0.565 V` under-voltage reset on a `0.10 mm` 1.0 V RF rail trace and closed all **8/8 PVT corners** (`25–85 °C × ±1.5%`) to **`0.9602 – 1.0446 V`**.
* **Radome-Loaded 60 GHz Array & Frozen Golden-Zone Lock**: Converged **7/7 ports `≤ -13.06 dB`** at 62 GHz (`-38.15 dB` TX–RX isolation), locked **97 RF/USB segments** under cryptographic `FROZEN_HASH_LOCK` (`0 diffs` across ECOs), and eliminated staircase routing & inter-board SPI overshoot (`3.636 V → 3.391 V`).
* **Auditable Conditional Sign-Off (`PASS_WITH_CONDITIONS`)**: Published a schema-validated `RiskCompromiseLedger` binding firmware, assembly, and 12-channel factory DOA calibration contracts (`4.0° → < 0.3°`).

---

## 3. Run Local Interactive Demos in 10 Seconds

You do not need any commercial EDA licenses to run the core PhyHarness engine and runnable showcases locally:

```bash
pip install -e ".[viz]"
python -m unittest discover -s tests -v
python examples/run_lcg_demo.py
python showcases/02_140w_gan_potted_power_module/run_demo.py
```

For full step-by-step instructions, see the **[User Guide (English)](USER_GUIDE.md)** or **[用户使用文档（简体中文）](USER_GUIDE.zh-CN.md)**.
