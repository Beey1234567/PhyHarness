# PhyHarness 用户使用文档

<p align="left">
  <a href="USER_GUIDE.md">English</a> | <strong>简体中文</strong> · <a href="README.md">Demo 导航与视频</a> · <a href="../README.zh-CN.md">返回主页</a>
</p>

欢迎使用 **PhyHarness（`v0.3.0`）** —— 面向无线射频、高密电力电子与多物理场硬件工程的、基于全开源求解器生态的 **物理加固版分层契约图（LCG）多智能体工程护栏框架**。

> [!IMPORTANT]
> **架构参考说明与 IP 边界**：本仓库定位为 **Architecture（架构）参考示例**。出于知识产权保护考虑，约 **20%** 更深入的生产级工具调用与内部业务流程编排未对外释放。已完成与规划中的多物理场仿真领域详见主页 [多物理场仿真覆盖现状与路线图](../README.zh-CN.md#多物理场仿真覆盖现状与路线图status--roadmap)。

本文档覆盖从环境安装、四档能力配置（Profile）选择、本地一键自检与案例运行、六阶段端到端工程流程、开源与 BYO-Solver MCP 求解器接入，到常见门禁拦截排错的完整使用指南。

---

## 1. 环境准备与快速安装

### 运行要求
* **Python**：`3.10+`
* **操作系统**：Windows / Linux / macOS
* **核心依赖**：`pydantic>=2.5`、`numpy>=1.24`、`pyyaml>=6.0`（运行核心 LCG 引擎、全部确定性门禁与内置多物理场 `T-O-V` 节点**无需任何商业 EDA 许可证**）

### 本地安装

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness

# 最小化核心安装
pip install -e .

# 推荐安装：包含可视化绘图、Z3 形式化求解器、scikit-rf 与开发测试工具
pip install -e ".[viz,z3,skrf,dev]"
```

### 10 秒快速验证（零商业许可证）

```bash
# 1. 运行全套确定性单元测试
python -m unittest discover -s tests -v

# 2. 运行 LCG 六合一核心自检（< 1 秒）
python examples/run_lcg_demo.py

# 3. 运行实战案例 02：140W GaN 全腔体灌封电源模块全链路多物理场闭环
python showcases/02_140w_gan_potted_power_module/run_demo.py
```

三条命令均正常退出（退出码 `0`）即代表本地 PhyHarness 环境就绪。

---

## 2. 按需选择能力档位（Profile）

PhyHarness 在 [`profiles/`](../profiles/) 中内置了四档 YAML 配置，可按项目复杂度灵活裁剪：

| 档位名称 | 适用硬件场景 | 最高保真度 | 启用泳道 | 核心护栏 |
| :--- | :--- | :---: | :--- | :--- |
| **`lite_ai_hardware`** | 常规 MCU / AIoT 硬件（分钟级防呆） | `L1` | `erc_semantic`、`wired_sipi`、`dfm_bom` | G0 一次源法证、普惠快板工艺锁、几何病理、黄金区冻结锁 |
| **`pro_wireless_device`** | 紧凑 BLE / Wi-Fi / UWB / 60 GHz 毫米波雷达（小时级收敛） | `L3` | 以上 + `rf_matching`、`antenna_enclosure` | L1–L3 射频/天线漏斗、整板 ODB++ 3D SI/PI PVT、双盲视觉红队、RF Monte Carlo |
| **`power_ai_hardware`** | 140W GaN/SiC 快充、机器人 48V 电源树、密封灌封隔离电源模块 | `L3` | `erc_semantic`、`wired_sipi`、`magnetics_3d`、`power_electronics`、`thermal`、`dfm_bom` | G5.5 ODB++ 电磁回灌、3D 机械壁厚红队、CISPR 32 EMI、IEC 62368-1 `77 °C` 触摸温限 |
| **`ultra_multiphysics`** | 高密电-磁-热-声-光强耦合硬件系统 | `L3` | 全泳道（支持 `IPDScheduler.register_lane` 动态注册扩展） | 全耦合多物理场签核与自定义领域插件 |

在代码中加载内置 Profile：

```python
from profiles import load_profile

cfg = load_profile("power_ai_hardware")
print(cfg["fab_tier"], cfg["max_fidelity"], cfg["enabled_lanes"])
```

---

## 3. 六阶段端到端硬件工程使用流程

PhyHarness 摒弃容易产生幻觉共振的“Agent 自由群聊”，采用由七大物理域 `HardwareIR`（含 Slot 7 `MagneticAssembly`、灌封电热属性、`IsolationMoat` 与 `FeedbackSenseCheck`）及 `LCGLayerStack` 驱动的**六阶段确定性状态机**。

### 阶段一：锁死 `L0` 神圣事实基准并执行 `G0` 法证、供应链与工艺门禁

在启动任何布板与仿真前，将不可逾越的物理事实锁入 `L0_SACRED_FACTS`，并执行一次源法证锁、元器件生命周期检查与板厂工艺锁：

```python
from harness import FieldBound, LCGLayerStack
from hooks import run_g0_datasheet_forensic_lock, run_g0_fab_capability_lock

layers = LCGLayerStack()
layers.lock_l0_sacred({
    "sacred.id_a_surface.step_sha256": "<已校验的外观STEP哈希>",
    "sacred.fab.min_trace_mm": 0.089,
})
layers.set_l1_architecture(
    stub_defaults={"substrate.dk": 4.25, "antenna.z_clearance_mm": 1.2},
    bounds=[
        FieldBound(key_path="substrate.dk", min_value=2.0, max_value=6.0, owner_article_id="ART-02"),
        FieldBound(key_path="antenna.z_clearance_mm", min_value=0.5, max_value=4.0, owner_article_id="ART-04"),
    ],
)

# 下游任意节点试图篡改 L0 键会立即触发 SacredLayerViolationError。
# 首板实测漂移（如 VNA 板材 Dk 漂移）可通过 L3 校准层非破坏性热挂载，换板厂一键卸载：
invalidated = layers.attach_l3_calibration("L3_VNA_Lot1_Cal", {"substrate.dk": 4.46})
```

* **`run_g0_datasheet_forensic_lock(ir)`**：校验原厂 PDF SHA-256、页码引用、BGA/HotRod/EP 几何、PMIC 出厂 OTP、真实可采购 MPN，自动拦截 `OBSOLETE`/`UNVERIFIED` 停产料号与高价样片包陷阱，并强制 `SCH == BOM == POS == PCB` 四向一致。
* **`run_g0_fab_capability_lock(ir, fab_tier=...)`**：核对普惠快板（`≥ 3.5 mil` FR4）与高频混压精密板厂（`≥ 24 GHz` 强制 `ImAg` 沉银）的只读工艺边界。

### 阶段二：亚毫秒级 Assume-Guarantee 形式化死锁预检（`SMT / MUS`）

在消耗数小时 3D 电磁、SPICE 或热流 CFD 算力前，利用 `harness/smt_contracts.py` 内置的 5 套物理构建器做亚毫秒级必要条件预检：

* `build_ohmic_ir_drop_necessary_contract` —— 大电流突发高温 DC-IR 压降下界
* `chu_harrington_efficiency_ceiling` —— 紧凑天线体积效率物理上界
* `build_enclosure_thermal_radiation_engine` —— 密封外壳自然对流 + 辐射 `77 °C` 触摸温限证明
* `build_isolated_converter_derating_engine` —— 隔离变换器跨匝比 `N` 原副边同步 80% 耐压降额证明
* `build_magnetic_saturation_engine` —— 热态铁氧体抗饱和约束（`B_peak <= 0.75 * B_sat(100 °C)`）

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
            description="窄走线通道限制电源线宽 <= 0.15 mm",
            relaxation_hint="将 1.0 V 射频电源轨改走 In2.Cu 整面低阻铺铜。",
            linear_coeffs={"power_trace_width_mm": 1.0},
            linear_rhs=0.15,
            predicate=lambda env: env["power_trace_width_mm"] <= 0.15,
        ),
    ],
)
report = engine.check_feasibility()
# 严格返回三态 FeasibilityStatus：SAT / UNSAT / UNKNOWN
# 命中 UNSAT 时 < 1 ms 提取最小冲突核（MUS）并按宪法权重输出帕累托 DCP 选项！
```

### 阶段三：Git 式 MVCC 平行分支与 3D 电磁耦合光环 Merkle 缓存

通过 `MVCCWorkspace` 在写时复制分支上并行探索多个架构方案，并通过 `SpatialHaloMerkleCache` 跳过无关重算同时根除近场耦合“假缓存命中”：

```python
from harness import MVCCWorkspace, MerkleNodeSubscription, SpatialHaloMerkleCache

ws = MVCCWorkspace(base_ir, layers)
exp = ws.fork_branch("exp/clearance-1p95mm", from_branch="main")
exp.layers.write_l2_opinion("id_dcp", {"antenna.z_clearance_mm": 1.95}, author="Architect")
ws.commit("exp/clearance-1p95mm", author="Architect", message="扩大 B 面天线净空至 1.95 mm")

cache = SpatialHaloMerkleCache()
sub = MerkleNodeSubscription(
    node_id="em_3d_rf",
    board_id="MAIN_REV1",
    target_nets=["RF_FEED_2G4"],
    halo_radius_mm=4.0,  # >= lambda_0 / 2 电磁近场耦合光环
)
record = cache.evaluate_or_skip(exp.ir, exp.layers, sub, run_em_callable)
```

* 修改耦合光环之外的远端 LED 限流电阻：`0 ms` 命中缓存跳过重算。
* 光环内铜皮、过孔、地平面或 3D 元件发生移动：自动失效摘要并强制重验。
* 黄金射频/高速走线签核后，调用 `blackboard.freeze_golden_zone(...)` 上 `FROZEN_HASH_LOCK` 密码级零触碰锁。

### 阶段四：12 算子几何病理、`G5`/`G5.5` ODB++ 闭环与双盲红队

在进入重算力仿真与投板前，拦截常规 EDA 显示 `0 DRC Errors` 的隐性致命隐患：

* **`run_post_layout_pathology_scan(board)`**（12 大向量算子）：阶梯状锯齿走线、迂曲度超标、射频未倒角 `90°` 拐弯、参考地分割/缺失跨越、缺伴随回流地孔、缺 CPWG 缝合地孔、悬空残桩、SMPS 开关节点绕行/换层过孔、数字/电源线 2D 投影穿越射频馈线，以及 **`VIA_MISSING_ANTIPAD_SHORT`**（高压过孔缺内层反焊盘短路）、**`ISOLATION_MOAT_VIOLATION`**（`≥ 6.4 mm` 加强绝缘隔离槽侵入）与 **`FEEDBACK_POST_FILTER_TRAP`**（反馈采样挂在二级 LC 滤波后）。
* **`run_g5_fab_release_dfm_parity(...)`**：拦截 BOM ↔ POS 位号差异、非 BGA/EP 普通 SMD 盘中孔、EP 钢网开窗偏离 `[45%, 65%]`、Gerber Job 板厚漂移、稳压器 `COUT_MAX` 越界、连接器 `6.0 mm` 插拔走廊干涉、无源电阻功率降额超标（`<= 75%`），以及 **G5.5 `KiCad` ODB++ 电磁回灌闭环**（`0 ERC / 0 DRC / 0 Unconnected / 0 Parity` + 电磁无源/互易/热回路/隔离度复提验收）。
* **双独立红队评审**：`VisualRedTeamCritic`（上下文隔离的 2D 分层视觉找茬）与 `Mechanical3DClearanceCritic`（3D 多板装配碰撞与 `≥ 2.5 mm` 灌封壁厚安全裕量审查）。

### 阶段五：多物理场 `T-O-V` 节点与四级熔断回溯

每个专业领域节点严格解耦 **T（拓扑选型）**、**O（零 LLM Token 数值寻优）** 与 **V（求解器验证）**：

* `nodes/rf_matching/` —— 宽带含寄生 E24 匹配 + 500 次 `±8%` Monte Carlo 良率签核
* `nodes/magnetics_3d/` —— 平面变压器气隙与径向内缩法拉第屏蔽层寻优
* `nodes/power_electronics/` —— 垂直磁通抵消热回路、GaN 门极/米勒安全与 CISPR 32 Class B EMI
* `nodes/thermal_cfd/` —— 自然对流 + 表面辐射 + 全腔体导热灌封共轭传热闭环
* `IPDScheduler.select_starting_fidelity(port)` 对自定义辐射体与三维结构自动跳过 L1 直入 `L2`；验证失败由 `BacktrackingRouter` 按 `L0 → L1 → L2 → L3 帕累托人类 DCP` 逐级收敛。

### 阶段六：远程 `StateManifest` 与强制《风险与妥协自白书》

最终签核必须同时输出：
1. **`RiskCompromiseLedger`**：完整披露模型近似假设、最近工艺极限、未开启物理域、已通过的独立红队、冻结区零差异核验与 **`PASS_WITH_CONDITIONS` 软硬/装配/校准条件契约**。
2. **`StateManifest`**：仅含红绿灯、关键指标与帕累托选项的精简 JSON，可安全推送至移动端/远程控制面，原始 CAD/ODB++/STEP/Touchstone 文件全程留在本地工作站。

---

## 4. 全开源求解器生态与 BYO-Solver MCP 接入

PhyHarness 在 [`adapters/community_open_solvers/`](../adapters/community_open_solvers/) 提供 100% 厂商中立的开源求解器接口，并在 [`adapters/generic_mcp_byos/`](../adapters/generic_mcp_byos/) 提供通用 **BYO-Solver MCP 桥接协议**：

| 物理域 | 开源适配层 | 目标后端 |
| :--- | :--- | :--- |
| 原理图 / PCB / ODB++ | `KiCadODBRoundTripAdapter` | `KiCad CLI` |
| 3D/2D 磁路与静电 `C_ps` | `ElmerFEMMagneticsAdapter` | `ElmerFEM` / `FEMM` |
| 0 Hz–mmWave 全波电磁提取 | `OpenEMSFdtdAdapter`、`PalaceFemAdapter` | `openEMS` / `Palace` |
| 瞬态卷积与 CISPR 32 传导 EMI | `NgspicePowerEMIAdapter` | `ngspice` / `Xyce` |
| 3D 共轭电热辐射 CFD | `OpenFOAMThermalAdapter` | `OpenFOAM (chtMultiRegionFoam + fvDOM)` |
| 零依赖纯 Python 射频引擎 | `RefPythonRFAdapter` | 内置 `numpy` / 可选 `scikit-rf` |

外部 MCP 或命令行工具端点统一通过环境变量配置（严禁硬编码本地路径）：

```bash
export PHYHARNESS_CIRCUIT_MCP_URL="http://127.0.0.1:8801/mcp"
export PHYHARNESS_EM_MCP_URL="http://127.0.0.1:8802/mcp"
export PHYHARNESS_SIPI_MCP_URL="http://127.0.0.1:8803/mcp"
export PHYHARNESS_KICAD_CLI="/usr/bin/kicad-cli"
```

每次外部求解调用都会自动包裹能力协商（`SolverAdapter.validate_request`）、求解前卫生校验（含灌封 `ε_r` 真值与 `0 Hz` 直流短路拦截）以及求解后合理性检验（无源性 `max(svd(S)) <= 1.001`、互易性 `<= 1e-6`、网格收敛 `|ΔS| <= 0.015`）。

如需扩展自定义多物理场节点或求解器，请查阅 [`docs/node_plugin_sdk.zh-CN.md`](../docs/node_plugin_sdk.zh-CN.md)。

---

## 5. 观看端到端实战 Demo 视频

本 [`demo/`](README.md) 目录包含两个跨物理域的真实硬件实战演示视频（1080p）：

1. **140W 超小型全腔体灌封 GaN 快充头设计 Demo** —— [PhyHarness_140W_GaN_Charger_Demo_1080p.mp4](PhyHarness_140W_GaN_Charger_Demo_1080p.mp4)
   展示三级隔离快充架构在三维平面磁件、双板全波 EM 与时域级联卷积、CISPR 32 Class B 传导 EMI 及三维流固辐射电热 CFD 下的完整多物理场闭环与隐患拦截。
2. **60 GHz 桌面毫米波健康雷达助手 Demo** —— [简体中文版](PhyHarness_60GHz_DeskRadar_Demo_ZH_1080p.mp4) | [English Version](PhyHarness_60GHz_DeskRadar_Demo_EN_1080p.mp4)
   展示双板 60 GHz FMCW 3T4R MIMO 硬件从远程异步派单、1.4 A 突发 PI 全 8 角落 PVT 收敛、含罩 7 端口阵列 EM 闭环、97 线段黄金区密码冻结，到条件签核交付的完整闭环。

---

## 6. 常见门禁拦截与排错指南

| 现象 / 异常类型 | 触发原因 | 处理建议 |
| :--- | :--- | :--- |
| `SacredLayerViolationError` | 下游领域泳道试图修改 `L0_SACRED_FACTS` 中的神圣基准（如外观 A 面 STEP 哈希或板厂工艺下限）。 | 仅在 `L1` 合法边界内向 `L2_DOMAIN_OPINIONS` 写入设计精化；若确需改动 `L0`，必须上报人类 DCP 审批。 |
| `CalibrationScopeViolationError` | `L3_SIM2REAL_CALIBRATION` 尝试覆写非校准前缀参数。 | 将 `L3` 实测增量严格限定在板材/寄生/实测校准前缀（如 `substrate.*`、`cal.*`）。 |
| `FrozenZoneViolationError` | 后续 ECO 触碰了已上 `FROZEN_HASH_LOCK` 的黄金射频/高速走线。 | 撤回对锁区走线的误改动；若确需修改，须显式解冻并重跑完整 EM/SI 门禁。 |
| 门禁返回 `INCOMPLETE` / `INVALID` | 向 `G0` / `G5` / 病理 / 卫生门禁传入空集合、缺字段或 `NaN`/`Inf` 数值。 | 补全真实、有限的工程输入——PhyHarness 严禁空输入静默放行 `PASS`。 |
| SMT 预检返回 `UNKNOWN` | 黑盒非线性谓词在采样预算内无法数学证明 `UNSAT`。 | 补充保守的线性或单调物理外包络元数据（`linear_coeffs` / `monotone_directions`），或进入 `L1/L2` 数值求解。 |
| 灌封 `ε_r` 或 `0 Hz` 直流短路拦截 | 灌封胶介电常数与手册实测值（`6.60`）偏差 `> 15%`，或 `0 Hz` 直流隔离 `< 100 kΩ`（如高压过孔漏挖内层反焊盘）。 | 将介电模型修正为实测 `ε_r` 并补齐内层反焊盘净空后重跑 EM。 |
| 3D EM 缓存意外未命中 | 目标网络 `≥ λ₀/2` 耦合光环内的铜皮、过孔、地平面或 3D 元件发生了几何变化。 | 属于预期物理保护！请核查近场改动是否影响电磁耦合后再确认新仿真结果。 |

---

## 7. 延伸阅读

* [二维 IPD 异步门控矩阵](../docs/architecture_ipd_matrix.zh-CN.md)
* [形式化 SMT/MUS 预检、四级回溯与宪法仲裁协议](../docs/backtracking_protocol.zh-CN.md)
* [第三方物理节点与求解器插件 SDK](../docs/node_plugin_sdk.zh-CN.md)
* [实战案例 01 — 60 GHz 毫米波健康雷达](../showcases/01_mmwave_health_radar/README.md)
* [实战案例 02 — 140W GaN 全腔体灌封隔离电源模块](../showcases/02_140w_gan_potted_power_module/README.md)
