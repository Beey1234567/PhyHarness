# 二维 IPD 五泳道 × 六里程碑时空协同与交付物规范

<p align="left">
  <a href="architecture_ipd_matrix.md">English</a> | <strong>简体中文</strong> · <a href="../README.zh-CN.md">返回首页</a>
</p>

PhyHarness 将传统串行“画完原理图 → 画完板 → 仿真发现废了 → 推倒重来”的低效硬件流，重构为 **5 条异步专业泳道 × 6 个确定性门控里程碑（G0–TR4/DCP）** 的二维并发矩阵。

---

## 1. 物理空间权限分层：A 面 / B 面 / 黄金冻结区

为防止多 Agent 在共享物理黑板上互相踩踏，所有二维/三维空间对象与 LCG 参数严格分为五类空间与 LCG 图层权限域：

| 空间与 LCG 图层域 | 权限策略 | 工程含义 |
| :--- | :--- | :--- |
| **L0 神圣事实与 A 面外观边界** | `READ_ONLY` | 原厂 Datasheet 封装、外壳外表面 `.step` 哈希与板厂极限 DRC。任何下游越权写入直接抛出 `SacredLayerViolationError`。 |
| **L1 架构区间锁与 B 面内腔** | `NEGOTIABLE_LOCK` | 硬区间契约（`FieldBound`）+ 弱桩件默认值；内腔空气间隙与堆叠允许按宪法权重重协商。 |
| **L2 领域创作层 + 3D 光环 Merkle 缓存** | `MVCC_BRANCHABLE` | 各泳道在 MVCC 分支并发迭代；重型 EM 节点按包含 $\ge \lambda_0/2$ 近场耦合光环的 SHA-256 Merkle 树实现精确增量免算。 |
| **L3 首板 VNA 实测校准层** | `SCOPED_HOTSWAP` | 仅限材料/校准前缀（`substrate.*`, `calibration.*`）的无损热插拔增量层，挂载/卸载自动联动阻抗与 EM 缓存失效。 |
| **黄金签核冻结区（`FROZEN_HASH_LOCK`）** | `BIT_IDENTICAL_LOCK` | 一旦射频馈线/天线/90 Ω 差分对通过 EM/SI 签核，写入几何 SHA-256 哈希；后续任何低频 ECO 与 MVCC 分支合入必须校验 **`0 diffs`**。 |

---

## 2. 五泳道 × 六关口时空协同矩阵

| 关口 | 同步纪律与核心动作 | 强制准入 / 签核交付物 |
| :--- | :--- | :--- |
| **G0：事实与工艺准入**<br>*(Fact & Fab Gate)* | **没收盲画权限**：通过一次源法证锁核验原厂 Datasheet PDF 哈希、BGA 缺球/非对称 HotRod 封装、逐脚电源/地/OTP、真实可采购 MPN 与 `exclude_from_bom` 印刷结构；锁定目标板厂只读工艺档位。 | `Verified_Footprint.json`（含 PDF 页码哈希）+ 只读板厂工艺契约 `FabCapabilityContract`。 |
| **TR0：桩件签发**<br>*(Stub Release)* | 发布粗粒度接口桩件（A 面 `.step` 外轮廓、板框叠层表、多板 `inter_board_links` 契约、功耗与频段指标），**5 条泳道零等待同时起跑**。 | `Enclosure_Stub.step`、`Stackup_Preset.json`、`Link_Budget.yaml`、`ConstitutionPolicy`。 |
| **TR1：空间与拓扑锁**<br>*(Architecture Lock)* | 语义级 ERC 拦截电平烧毁、漏上拉、OTP 冲突与 TX-TX 反接；天线与结构在黑板上划定初版 3D 净空区包围盒锁与功能岛隔离锁。 | 零语义错误网表 + 带 3D 空间边界锁的黑板快照 `v1`。 |
| **TR2：分域异步寻优**<br>*(Speculative Sandbox)* | **快泳道推测先行**（电连通、常规布线、高速 SI/PI 先行闭环）；**慢泳道按 L1–L3 频段感知漏斗攻坚**（Sub-6GHz 用真实厂商 PDK `.s2p`，mmWave 用含分布参数不连续性的微带 + 场路角色互换联合优化）。若慢泳道申请扩大空间边界，仅对越界包围盒打 **`DIRTY` 脏标记**局部重算。 | 各子域局部达标参数包、几何病理 `0 Error` 报告、双盲视觉红队审图记录与黄金区 `FROZEN_HASH_LOCK`。 |
| **TR3：跨域耦合大联考**<br>*(Co-Existence Gate)* | 全泳道强制会师评测：① 高速有线（USB/MIPI/SPI/FPC）谐波对无线接收机 Desense 自干扰；② 真实带壳天线复数阻抗与射频前端场路联合级联；③ 多天线 $S_{21}$ 隔离与 3D 机械零干涉；④ 整板 ODB++ 全量 3D DC-IR / PDN / 瞬态压降验证。 | 整机跨域耦合体检报告（任何互扰或压降超标即按宪法权重触发四级回溯）。 |
| **TR4 / DCP：良率、产品对齐与签核**<br>*(Yield, PM & Sign-off)* | ① 无源器件容差（$\pm 5\%\sim 10\%$）+ 板材 $D_k/D_f$ Monte Carlo；② 大电流突发瞬态 × 铜阻热漂 TCR（25–85°C）× PMIC 精度多角落 PVT；③ **PM Alignment**（有效距离/视场/功耗温升/BOM 成本/供应链交付对齐）；④ 输出首板 VNA 实测反标基准与《风险、妥协与条件签核自白书》。 | Gerber / ODB++ / STEP、四向一致可采购 BOM（`SCH==BOM==POS==PCB`）、`RiskCompromiseLedger`（含 `PASS_WITH_CONDITIONS` 固件/产测/装配契约）。 |

---

## 3. L1–L3 频段与结构感知动态跳级漏斗

| 保真度层 | 典型耗时 | 适用范围与求解手段 | 强制跳级 / 边界铁律 |
| :--- | :---: | :--- | :--- |
| **L1（校准原理图与真实 PDK）** | 秒级 | Sub-6GHz 分立匹配网络（吸附真实厂商 `.s2p` PDK，如 Murata）；mmWave 馈电网络分布参数微带校准原语（计入色散、铜粗糙度、T 结/台阶不连续性）。 | **凡涉及自定义辐射天线单元、平面天线阵列、异形开槽、超表面或无成熟等效电路的三维耦合结构，路由器强制跳过 L1 直接进入 L2。** |
| **L2（2.5D MoM / 粗网格 EM 探路）** | 分钟级 | 2.5D 矩量法或放宽网格密度（$10\sim 15\text{ cells}/\lambda$）快速扫频，耦合贝叶斯/单纯形优化器零 LLM Token 锁定拓扑与区间。 | 输出必须经无源性/互易性检验后方可写入黑板。 |
| **L3（整板 ODB++ 全物理 3D 终极签核）** | 小时级 | 开启真实铜厚、毫米波铜箔表面粗糙度（Huray 模型）、自适应网格加密收敛（`|ΔS| <= 0.015`），叠加外壳/电池电磁干扰体与多角落 PVT / Monte Carlo。 | **PCB 本体与 3D SI/PI（DC-IR/PDN/回流）强制完整实板 ODB++ 全量导入**（禁止局部切块导致回流与腔体谐振失真）；局部切块（Cutout）仅允许用于外部机械外壳/电池干扰体的包围盒裁剪。 |
