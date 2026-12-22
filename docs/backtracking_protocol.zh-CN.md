# L0–L3 四级熔断回溯与宪法权重仲裁协议

<p align="left">
  <a href="backtracking_protocol.md">English</a> | <strong>简体中文</strong> · <a href="../README.zh-CN.md">返回首页</a>
</p>

在启动昂贵的 3D 电磁/PI 求解前，**`AssumeGuaranteeContractEngine`（`harness/smt_contracts.py`）** 首先在 `< 1 ms` 内对跨泳道**物理必要外包络不等式**做可行域交集预检（一旦经数学证明为 `UNSAT`，0 秒提取最小冲突核 **MUS** 并按宪法条款权重生成帕累托拍板菜单；若采样未找到解且无数学证明则诚实返回 `UNKNOWN`）。进入求解阶段后，若 `V (Verify)` 返回 `FAIL`，则由 **`BacktrackingRouter` + `ConstitutionalArbiter`** 严格约束在成本递增的四级阶梯内：

```mermaid
flowchart TD
    PRE["求解前形式化契约预检 (SMT / 符号 MUS < 1 ms)"] -->|UNSAT: 毫秒级捕获死锁!| L3
    PRE -->|SAT: 必要外包络有解| SOLVE["运行物理求解器 (或 0ms 命中 3D 光环 Merkle 缓存)"]
    SOLVE -->|Verify (V) = PASS| OK["提交 MVCC 分支 + 刷新 FROZEN_HASH_LOCK"]
    SOLVE -->|Verify (V) = FAIL| L0["Level-0: 节点内数学优化器重拧连续/离散参数 (零 LLM Token)"]
    L0 -->|收敛 PASS| OK
    L0 -->|超过预算/陷入局部极小| L1["Level-1: 唤醒专家 LLM 升阶拓扑 (单阶->双阶/增设地孔墙/改换叠层原语)"]
    L1 -->|拓扑升阶后重新 O+V 收敛| OK
    L1 -->|仍不收敛或需跨泳道让步| L2["Level-2: 宪法权重仲裁器 + 跨泳道退回上一关重分预算或 B 面空间锁"]
    L2 -->|仲裁通过并标 DIRTY 重算收敛| OK
    L2 -->|触及物理极限 (Bode-Fano / Chu-Harrington / 热极限)| L3["Level-3: 熔断停机 -> 生成 A/B/C 帕累托权衡方案 -> 推送人类 DCP 拍板"]
```

---

## 1. 四级熔断升级条件

| 级别 | 名称 | 执行主体 | 允许操作 | 升级触发判据 |
| :---: | :--- | :--- | :--- | :--- |
| **Level-0** | 节点内参数寻优 | 确定性数学优化器（Nelder-Mead / Powell / 贝叶斯 / 离散 E24 搜索） | 仅在当前拓扑和空间锁内连续/离散调节尺寸或元件值，**消耗 0 LLM Token**。 | 连续 $N$ 轮无改善（如 $|\Delta \text{cost}| < 10^{-3}$）或达到最大评估次数 `max_l0_evals`。 |
| **Level-1** | 节点内拓扑升阶 | 专家 LLM + 物理特征蒸馏器 (`rf_feature_distiller`) | 基于蒸馏后的物理梯度（如谐振频偏 $\Delta f$、感/容性阻抗象限、加载 $Q$ 值）升阶电路/天线拓扑（如单节 L 型 $\rightarrow$ $\pi$ 型匹配、增设缝合地孔墙、微带短截线增补）。 | 超过 `max_l1_topologies` 次拓扑升阶仍未达标，或所需修改超出本泳道空间边界。 |
| **Level-2** | 宪法仲裁与跨泳道重分 | `ConstitutionalArbiter` + `IPDScheduler` | 退回上一里程碑，在黑板宪法权重（如法规 `100` > PI/SI/热 `85` > 射频/天线 `75` > 体验 `70` > 外观 `50` > 成本 `35`）约束下，申请调整 B 面空间锁、叠层板材、供电预算或固件条件契约，并对受影响包围盒打 **`DIRTY`** 标记。 | 冲突触及 `veto_power=True` 条款、突破普惠板厂工艺档位、或退回次数超过 `max_l2_renegotiations`。 |
| **Level-3** | 物理极限熔断与 DCP 拍板 | 人类架构师 / 远程控制面（如 Grok Bot） | 系统立刻冻结当前快照，基于历史求解证据生成 **2–3 个量化帕累托退让选项（A/B/C）**（明确尺寸、BOM 增量、性能/距离变化与交期影响），等待人类 DCP 决策后恢复执行。 | 不可自动绕过；必须由带签名身份的人类审批写入 `StateManifest`。 |

---

## 2. 宪法优先级仲裁规则（Deterministic Conflict Ruling）

跨泳道冲突不再通过自然语言群聊扯皮，而是向 `ConstitutionalArbiter` 提交强类型 `ConflictProposal`：

1. **一票否决条款优先**：任一涉事条款具有 `veto_power=True`（如无线电法规 EIRP、频段合规、安规电气间隙）时，直接否决违规提案（`DENY`）。
2. **高权重胜出与有条件补偿**：当防守方条款权重高于提案方（如 `ART-02 射频/天线 (75)` > `ART-04 外观薄化 (50)`），若配置了补偿策略，则签发 **`CONDITIONAL_COMPENSATION`**（例如：允许压缩天线罩空气间隙，但强制锁定套壳 $S_{11} \le -12\text{ dB}$ 并触发带壳 EM 反偏重调）。
3. **跨场软硬协同契约**：若仲裁结果依赖固件参数（如 PMIC I2C 升压至 `1.035 V` + Forced-PWM、Wi-Fi 占空比 `≤ 10%`），裁决书自动将条件注入 `RiskCompromiseLedger.operating_conditions`，签核状态自动标为 `PASS_WITH_CONDITIONS`。
