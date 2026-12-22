# PhyHarness

<p align="center">
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

**让 AI Agent 敬畏物理定律与制造边界的多物理场硬件工程协作框架（物理加固版分层契约图 LCG 架构）。**  
*A Solver-Agnostic, Physics-Hardened Layered Contract Graph (LCG) Multi-Agent Harness for Wireless, Power-Electronics & Multi-Physics Hardware Engineering — 100% Open-Source Solver Ecosystem.*

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-blue)](#6-快速体验与路线图roadmap)
[![Version](https://img.shields.io/badge/Version-v0.3.0-teal)](pyproject.toml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **使用文档与演示视频**：[用户使用文档（简体中文）](demo/USER_GUIDE.zh-CN.md) · [User Guide (English)](demo/USER_GUIDE.md) · [实战 Demo 视频（140W GaN 快充头 & 60 GHz 桌面毫米波助手）](demo/README.md)  
> **深度架构文档**：[二维 IPD 异步矩阵](docs/architecture_ipd_matrix.zh-CN.md) · [形式化 SMT/MUS 预检、四级回溯与宪法仲裁协议](docs/backtracking_protocol.zh-CN.md) · [节点与求解器插件 SDK](docs/node_plugin_sdk.zh-CN.md)

> [!IMPORTANT]
> - **架构参考说明与 IP 边界**：本项目请作为一个 **Architecture（架构）参考示例**，供硬件工程师与开发者学习、评估及二次扩展。出于 **IP（知识产权）保护**考虑，剩余约 **20%** 更细粒度的生产级工具调用实现、专有求解器联动细节与内部业务流程搭建未在公开仓库中释放。
> - **鼓励自主实践**：我们鼓励你基于这套框架并结合开源仿真工具，动手搭建并开展自己项目的仿真工作。
> - **真实场景复杂度与合作联系**：示例中展示的简单仿真，只是真实工程场景仿真难题中的**九牛一毛**（真实产品往往涉及天线、电源、散热、干扰、外壳与制造公差的多场强耦合）；同时，当前开源仿真软件本身也仍有很大的提升空间。如果你有强烈的真实项目需求，需要严谨的工业级仿真、分析报告或问题诊断，欢迎通过邮件 **[foxmax025424@gmail.com](mailto:foxmax025424@gmail.com)** 联系我们开展后续合作。

---

## 适合谁

PhyHarness 帮你搭建自己的多物理场仿真流程，哪怕你从没做过仿真。

| 如果你…… | 从这里开始 |
|---|---|
| 还没感受到仿真的必要 | [看同一块铜皮在直流和 5.5 GHz 下的差别](examples/return_path/README.zh-CN.md#第-2-步看看高频下什么变了) |
| 不知道怎么做仿真 | [跟着一块板，从零走到完整报告](examples/return_path/README.zh-CN.md) |
| 没有求解器、环境或流程 | [用 GitHub 的机器跑一次仿真](examples/return_path/README.zh-CN.md#第-4-步仿真你自己的改动) |
| 不会读报告，也不会出报告 | [生成一份自带讲解的报告](examples/return_path/README.zh-CN.md#第-1-步拿到报告2-分钟) |
| 有真实产品，需要严谨的仿真 | [与我们合作](#手上有真实项目) |

---

## 多物理场仿真覆盖现状与路线图（Status & Roadmap）

本项目当前核心聚焦**多物理场硬件仿真编排**，各物理域的已完成项与后续开发规划如下：

| 阶段 | 状态 | 物理场 / 仿真领域 | 范围与说明 |
| :--- | :---: | :--- | :--- |
| **当前阶段** | ✅ **已覆盖** | **PCB 级电磁仿真（PCB-Level EM）** | 2.5D/3D 平面整板全波电磁提取、ODB++ 电磁回灌闭环、无源性/互易性门禁 |
| **当前阶段** | ✅ **已覆盖** | **功率电子模块仿真（Power Electronics Module）** | 平面磁件与法拉第屏蔽、GaN 开关热回路、CISPR 32 传导 EMI 与 3D 电热共轭辐射 CFD |
| **当前阶段** | ✅ **已覆盖** | **平面天线与辐射远场仿真（Planar Antenna / Far-Field）** | 平面天线阵列、带天线罩阻抗匹配与辐射场/远场方向图闭环 |
| **下一阶段** | 🚧 **计划开发** | **信号完整性仿真（Signal Integrity, SI）** | 独立高速通道 SI 仿真链路（差分通道、串扰、眼图与端接裕量；在现有基础 `wired_sipi` 护栏上深度扩展） |
| **下一阶段** | 🚧 **计划开发** | **电源完整性仿真（Power Integrity, PI）** | 独立 PDN 目标阻抗、去耦网络优化与整板瞬态压降 PI 仿真链路（在现有突发 IR PVT 检查上深度扩展） |
| **中期期待** | 🔭 **规划中** | **光学仿真（Optical / Photonics）** | 光波导、光耦合效率与光链路物理建模 |
| **中期期待** | 🔭 **规划中** | **电光电联合仿真（EOE Simulation）** | 面向高速光模块与光互联（如 800G / 1.6T）的端到端电-光-电协同闭环 |
| **远期探索** | 🧭 **远期规划** | **力学方程与结构多场耦合（Mechanics）** | 后续按需引入热-力应力、PCB 翘曲、灌封/外壳结构力学与振动耦合方程 |

> **当前“已覆盖”的含义：** 仓库内置节点均为解析式 **L1** 估算；L2/L3 结论必须通过 `adapters/` 接入真实求解器获得，开源求解器适配器目前仅为接口占位，尚不能运行。

---

## 1. 为什么硬件开发不能照搬软件的 "Vibe Coding"？

在软件开发里，Coding Agent 写错一行代码，花 1 秒钟重新编译就能验证。但在**无线通信、高密电力电子与多物理场 AI 硬件开发**（含蓝牙、Wi-Fi、60 GHz 毫米波雷达、140W GaN 密封灌封隔离电源模块、机器人 48V 电源树等）中，直接让大模型画电路和 PCB 会遭遇三重现实打击：

1. **大模型无法“心算”麦克斯韦方程、磁芯饱和与三维电热辐射耦合**：无线模组一装壳就失谐；把 `8 W` 连续损耗塞进过小密封外壳，自然对流+辐射定律在热力学上直接锁死 IEC 62368-1 表面触摸温度上限（`77 °C`）；平面变压器省掉内缩法拉第屏蔽层，原副边电容 `C_ps` 直接打穿 CISPR 32 Class B 传导 EMI；四层板高压过孔漏声明内层反焊盘（Antipad），0 Hz 直流当场短路。
2. **“DRC 零报错却一上电就炸”的隐性幻觉**：通用 Agent 凭记忆臆造封装、误选已停产（`OBSOLETE`）或高价样片包物料、把开关电源反馈采样点挂在二级 LC 滤波器之后导致环路相位崩塌、给 `154 V` 同步整流节点错选 `100 V` MOSFET、或让单颗 0805 吸收电阻长期超额功耗——这些致命错误在常规 EDA 基础 DRC 中往往全部显示 `0 Errors`。
3. **实体试错极其昂贵**：每次盲目打板、EMC 暗室整改、灌封拆解复盘与返工，燃烧的都是数周窗口期与数万元研发预算。

**PhyHarness 不做“一句话凭空生成整块电路板”的玩具演示。**  
我们构建的是一套连接 **多智能体（Multi-Agent）** 与 **全开源物理求解器生态（`KiCad`、`ElmerFEM`/`FEMM`、`openEMS`/`Palace`、`ngspice`/`Xyce`、`OpenFOAM`、`FreeCAD`/`build123d`）** 的确定性工程护栏（Harness）——把一次源事实核验、亚毫秒级形式化死锁拦截、类 OpenUSD 非破坏性图层合成与多物理场验证锁进强类型状态机，在打第一块实体板前消灭隐性试错成本。

---

## 2. 核心架构：物理加固版分层契约图（Physics-Hardened LCG）

市面上多数多智能体框架采用**“群聊模式”**（让多个 LLM 扮演不同部门主管开会讨论）。在硬件工程中，群聊只会带来幻觉共振与 Token 浪费。

**PhyHarness v0.3 采用「物理加固版分层契约图（LCG）+ 七大物理域强类型黑板 + 二维 IPD 异步门控图 + 多物理场 T-O-V 神经符号节点」架构：**

```text
                  [ 人类架构师 / 移动端异步调度中枢 (Bot / CLI) ]
                                        ▲
                                        │ 仅在 MUS 形式化物理死锁、工艺跃迁或 DCP 拍板时推送帕累托方案
┌───────────────────────────────────────┴───────────────────────────────────────┐
│             物理加固版分层契约图 (LCG) 与强类型物理黑板 (Single Source)          │
│  • 类 OpenUSD 权限图层栈：L0 神圣锁 > L3 实测校准层 > L2 领域层 > L1 桩件默认层    │
│  • 亚毫秒级 SMT/MUS 形式化死锁预检（IR 压降、Chu-Harrington、壳温辐射极限、      │
│    原副边 80% 耐压降额、热态磁芯抗饱和）+ 宪法优先级权重确定性排序               │
│  • Git 式 MVCC 写时复制分支 + 带“三维近场耦合光环”的 SHA-256 Merkle 增量缓存      │
│  • 已签核黄金区密码级零触碰锁 (FROZEN_HASH_LOCK) + 七大物理域统一 Hardware IR    │
└─────▲──────────────▲──────────────▲──────────────▲──────────────▲─────────────┘
      │异步读写       │异步读写       │异步读写       │异步读写       │异步读写
 [ERC与高速SI/PI] [射频与带壳天线] [3D平面磁件与屏蔽] [电力电子与EMI] [3D电热共轭CFD]
  (KiCad/ODB++)  (openEMS/skrf) (ElmerFEM/FEMM) (Palace/ngspice) (OpenFOAM CHT)
      └──────────────┴──────────────┴───────┬──────┴──────────────┘
                                            ▼
     [ G0~G5.5 确定性门禁：一次源法证 + 12 算子病理 + 3D 机械干涉 + ODB++ 电磁闭环 ]
```

### `v0.3.0` 新增多物理场核心能力

1. **七大物理域统一中间表示（`schemas/hardware_ir.py`）**：新增 Slot 7 **`MagneticAssembly`**（平面磁芯几何/材质、`A_e`、气隙、热态 `B_sat`、交错绕组叠构、法拉第屏蔽层数/厚度/内缩距）；扩展 `ThermalProperty`（外壳散热面积、表面发射率、IEC 62368-1 触摸温限、灌封胶导热率/`ε_r`/邵氏硬度）；开放 `0 Hz` 直流 EM 端口支持；新增 `IsolationMoat`、`FeedbackSenseCheck`、`Via.antipad_clearance_mm` 及元器件生命周期/样片包成本/耐压功率降额字段。
2. **三大电力电子/磁学/热辐射亚毫秒 SMT/MUS 形式化预检引擎（`harness/smt_contracts.py`）**：
   * `build_enclosure_thermal_radiation_engine`：基于自然对流 + 斯蒂芬-玻尔兹曼辐射定律，在 `< 1 ms` 内数学证明过小密封外壳是否必然突破 IEC 62368-1 `77 °C` 触摸温限，并自动给出帕累托 DCP 选项。
   * `build_isolated_converter_derating_engine`：跨匝比 `N` 联立校验原副边同步 80% 耐压降额，在跑 SPICE 前直接拦截 `100 V` 同步整流管击穿死锁。
   * `build_magnetic_saturation_engine`：前置拦截热态磁通饱和（`B_peak <= 0.75 * B_sat(100 °C)`）。
3. **三大全新多物理场 `T-O-V` 神经符号节点（`nodes/`）**：
   * **`Magnetics3DNode`（`nodes/magnetics_3d/`）**：自动寻优平面变压器气隙与 `18 µm` 径向内缩法拉第屏蔽层（`C_ps` 暴降 `~89%`、气隙边缘涡流损耗降 `~42%`；目标开源求解器：`ElmerFEM` / `FEMM`）。
   * **`PowerElectronicsNode`（`nodes/power_electronics/`）**：自动寻优垂直磁通抵消热回路（`<= 1.5 nH`）、GaN 门极安全钳位（`<= 5.6 V`）、米勒误导通裕量（`<= 1.2 V`）、双并联吸收电阻降额及耦合 CISPR 32 Class B 传导 EMI 裕量（目标开源求解器：`openEMS` / `Palace` + `ngspice` / `Xyce`）。
   * **`ThermalCFDNode`（`nodes/thermal_cfd/`）**：联立自然对流 + 表面辐射 + 全腔体导热灌封胶（`k = 2.6 W/m·K`）+ 铜箔均热层，同时守住 `77 °C` 外壳触摸极限与 `40 °C` 环温 `125 °C` 结温红线（目标开源求解器：`OpenFOAM chtMultiRegionFoam + fvDOM`）。
4. **12 算子几何病理 + 灌封/`0 Hz` 卫生审计 + G5.5 ODB++ 电磁闭环 + 3D 机械干涉红队**：
   * **新增 3 大电力电子/多层板病理算子（`hooks/post_layout_pathology.py`）**：`VIA_MISSING_ANTIPAD_SHORT`（跨异网内层缺反焊盘短路）、`ISOLATION_MOAT_VIOLATION`（原副边 `>= 6.4 mm` 加强绝缘隔离槽侵入）、`FEEDBACK_POST_FILTER_TRAP`（反馈挂在二级 LC 滤波后导致环路振荡）。
   * **求解前灌封 `ε_r` 真值与 `0 Hz` 直流短路拦截（`hooks/pre_solver_hygiene.py`）**：严防把真实 `ε_r = 6.60` 灌封胶错填为 `3.2`（`>15%` 漂移拦截）及 `< 100 kΩ` 直流短路。
   * **供应链防幻觉与样片成本陷阱门禁（`hooks/g0_datasheet_provenance.py`）**：拦截 `OBSOLETE`/`UNVERIFIED` 料号及高价样片包陷阱。
   * **G5.5 `KiCad` ODB++ 电磁回灌闭环与无源功耗降额（`hooks/g5_fab_release_dfm_parity.py`）**：强制 `0 ERC / 0 DRC / 0 Unconnected / 0 Parity` + ODB++ 电磁复提无源/互易/热回路/隔离度验收 + `<= 75%` 电阻功耗降额。
   * **3D 机械装配干涉与灌封壁厚红队（`critics/mechanical_3d_clearance_critic.py`）**：纯几何检测多板正交装配碰撞与 `>= 2.5 mm` 灌封壁厚安全裕量（对接 `FreeCAD` / `build123d`）。

---

## 3. 五大“反忽悠”硬核护栏机制

1. **G0 一次源法证、供应链生命周期与只读板厂工艺锁**（`g0_datasheet_provenance`、`g0_fab_capability_lock`）：锁定原厂 PDF SHA-256、封装球阵/脚位、出厂 OTP、在产 MPN 生命周期与样片包成本阈值，以及快板/精密混压板厂边界。
2. **12 算子几何病理 + G5/G5.5 发板前与 ODB++ 电磁回灌强对账 + 视觉/3D 红队**：拦截阶梯走线、参考地分割、缺反焊盘、隔离槽侵入、滤波后反馈、BOM↔POS 漂移、电阻超额功耗与 3D 机械碰撞，并强制产出《风险、妥协与条件签核自白书》（`risk_compromise_ledger`）。
3. **频段与结构感知的 L1–L3 多保真度仿真漏斗**：自定义辐射体与三维结构强制跳过 L1 直入 L2；L3 阶段执行整板 ODB++ 全量导入、无源/互易/网格收敛及 PVT / Monte Carlo 良率签核。
4. **求解器前后验卫生门禁（`pre_solver_hygiene`）**：校验 `Layout` vs `Circuit` 角色、强制 `0 Hz` 直流点、灌封 `ε_r` 实测一致性、直流隔离检查，以及后验 S 参数无源性（`σ_max <= 1.001`）与互易性（`<= 1e-6`）。
5. **亚毫秒 MUS 死锁捕获 + 四级熔断回溯路由器**：`< 1 ms` 严格三态（`SAT / UNSAT / UNKNOWN`）前置排雷，求解不收敛时沿 `L0 → L1 → L2 → L3 帕累托 DCP` 逐级收敛。

---

## 4. 全开源求解器生态、能力状态矩阵与按需裁剪

* **100% 厂商中立的开源求解器接口层（`adapters/community_open_solvers/`）**：
  * `KiCadODBRoundTripAdapter`（`KiCad CLI` 原理图 ERC / PCB DRC / ODB++ 导出）
  * `ElmerFEMMagneticsAdapter`（`ElmerFEM` / `FEMM` 3D/2D 磁路与静电 `C_ps` 提取）
  * `OpenEMSFdtdAdapter` 与 `PalaceFemAdapter`（0 Hz–mmWave 全波电磁提取）
  * `NgspicePowerEMIAdapter`（`ngspice` / `Xyce` 瞬态、卷积与 CISPR 32 LISN 传导 EMI）
  * `OpenFOAMThermalAdapter`（`OpenFOAM chtMultiRegionFoam + fvDOM` 3D 共轭电热辐射 CFD）
  * 同时保留 `adapters/ref_python_skrf/`（纯 Python 零依赖射频参考引擎）与 `adapters/generic_mcp_byos/`（通用 BYO-Solver MCP 协议模板）。
* **四档配置裁剪（`profiles/`）**：`lite_ai_hardware.yaml` · `pro_wireless_device.yaml` · **`power_ai_hardware.yaml`（v0.3 新增）** · `ultra_multiphysics.yaml`。

### 能力成熟度矩阵（`v0.3.0` 如实披露）

| 子系统模块 | 当前状态 | 说明 |
|---|---|---|
| LCG 图层栈（`L0–L3`）、MVCC 三向合并、3D 光环 Merkle 缓存、七域 IR | **已实现并验证** | 含 `MagneticAssembly`、灌封电热属性、隔离槽与反馈拓扑契约 |
| 确定性门禁（`G0`、`G5`/`G5.5`、12 算子几何病理、求解前后验卫生） | **已实现并验证** | 统一 `VerificationStatus`（缺数据/`NaN` 严格返 `INCOMPLETE`/`INVALID`） |
| Assume-Guarantee 契约与 MUS 预检（`smt_contracts`，5 套物理构建器） | **已实现并验证** | `SAT / UNSAT / UNKNOWN` 三态；覆盖 IR 压降、Chu-Harrington、壳温辐射、原副边降额、磁芯饱和 |
| 多物理场 `T-O-V` 节点（`RFMatching`、`Magnetics3D`、`PowerElectronics`、`ThermalCFD`）与 3D 干涉红队 | **已实现并验证** | 零商业许可证纯 Python 物理闭环，接入 `IPDScheduler` 动态编排 |
| 开源外部物理求解器适配层（`KiCad`、`ElmerFEM`、`openEMS`、`Palace`、`ngspice`、`OpenFOAM`） | **标准协议已就绪 / 实机跑通规划中** | 已完成 `SolverAdapter` 能力声明与健康探针；下一步将在本地开源工具链上逐一完成全链路精度跑通 |

---

## 5. 真实硬件实战载体与自检演示

* **`examples/run_lcg_demo.py`**：LCG 核心六合一引擎自检脚本（`< 1 s`）。
* **`showcases/01_mmwave_health_radar`**：60 GHz FMCW 3T4R MIMO 双板雷达脱敏收敛实录。
* **`showcases/02_140w_gan_potted_power_module`（v0.3 新增）**：140W GaN 全腔体灌封双板隔离电源模块多物理场闭环演示——亚毫秒壳温/耐压 MUS 拦截、12 算子电力电子病理、内缩法拉第屏蔽（`C_ps -88.9%`）、垂直热回路与 CISPR 32 Class B（`+7.82 dB`）、灌封共轭电热辐射（`74.39 °C <= 77 °C`）、3D 机械壁厚红队与 `KiCad` ODB++ 电磁回灌签核。

---

## 手上有真实项目？

回流路径这个例子，只是消费电子仿真工作中的沧海一粟。真实产品里还有大量类似的细节需要工程师考虑，而且彼此影响：天线、电源、散热、干扰、外壳和制造公差。

**自己动手。** 我们鼓励你基于这套架构，接入需要的开源库来开展工作。开源库本身仍有很大的完善空间，过程中难免遇到问题，所以在采用结果之前，请先[检查结果](examples/return_path/README.zh-CN.md#仿真结果不对劲时)。

**或者与我们合作。** 如果你有真实需求或实际项目，需要严谨的仿真，欢迎联系我们。我们可以协助你完成工业级仿真、输出报告并诊断问题。

**联系方式：** [foxmax025424@gmail.com](mailto:foxmax025424@gmail.com)

**想一起改进它？** 欢迎提交 PR，请看[贡献指南](CONTRIBUTING.md)。

---

## 6. 快速体验与路线图（Roadmap）

### 你的第一次高频仿真

信号走线下方的地平面被一条槽切断了。你搭了一座小铜桥，万用表也确认接通了。板子修好了吗？

![四块板的地电流、S21 与码流](examples/return_path/boards.png)

```text
Board               Check  Ground at DC  Arrives at 1 GHz  2.45 GHz  5.5 GHz
Solid ground        PASS   1.0 mohm                  99 %      99 %     98 %
2 mm slot           FAIL   open circuit              14 %      77 %      9 %
Bridge 10 mm away   FAIL   2.7 mohm                  78 %      22 %     23 %
Bridge under trace  PASS   1.9 mohm                  99 %      99 %     98 %
```

（各列依次为：板子、布局检查、直流地电阻、在 1 / 2.45 / 5.5 GHz 到达的功率。四块板依次为：完整地平面、2 mm 开槽、铜桥离走线 10 mm、铜桥在走线正下方。）

**要看铜桥搭在哪里。** 搭在走线正下方，信号完全恢复；搭在 10 mm 外，2.45 GHz 只有 22% 到达，比不修还差。直流下两种修法几乎一样，而高频回流电流要走走线正下方。高频数据来自开源求解器 [openEMS](https://www.openems.de/) 对这块板的三维仿真。

亲自看一看，结果已保存在仓库里，无需求解器：

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness
pip install -e ".[viz,skrf]"
python examples/return_path/analyze.py     # 生成 return_path_report/report.html
```

**[继续看分步教程](examples/return_path/README.zh-CN.md)**：了解高频下发生了什么，修改板子，仿真你自己的版本（不装求解器也可以），再把它变成你自己的流程。

**继续深入：**

| 命令 | 展示内容 |
|---|---|
| `python examples/run_lcg_demo.py` | 找出一份无法实现的天线规格中相互冲突的需求；并且只有射频走线附近的铜皮变化时，才重新计算已缓存的结果 |
| `python showcases/02_140w_gan_potted_power_module/run_demo.py` | 用 L1 估算跑完 140W GaN 模块，然后停在 `TR2` / `PENDING`，因为其余泳道还没有证据 |

### 路线图（Roadmap）

* **当前阶段（`v0.3`）— 已完成核心多物理场**：**PCB 级电磁仿真**、**Power Electronics Module 仿真**（3D 平面磁件、GaN 开关与 EMI、3D 电热 CFD、ODB++ 回灌）及 **平面天线与辐射远场仿真** 架构与实战案例闭环。
* **下一阶段（`v0.4`）— SI / PI 专项深化**：重点开发独立的 **信号完整性（SI）** 与 **电源完整性（PI）** 仿真工作流，并推进开源求解器工具链（`KiCad CLI`、`ElmerFEM/FEMM`、`openEMS/Palace`、`ngspice/Xyce`、`OpenFOAM`）端到端实跑对标。
* **中期期待（`v0.5+`）— 光学与电光电（EOE）**：引入 **光学仿真** 与 **电光电（EOE）联合仿真** 插件，面向高速光电模块与光互联场景。
* **远期探索（`v1.0+`）— 力学方程耦合**：探索引入 **结构/热-力力学方程**（热应力、板翘曲、灌封与结构力学耦合）。
