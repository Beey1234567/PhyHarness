# 第三方物理场节点与求解器 Adapter 接入规范（Node & Adapter SDK）

<p align="left">
  <a href="node_plugin_sdk.md">English</a> | <strong>简体中文</strong> · <a href="../README.zh-CN.md">返回首页</a>
</p>

PhyHarness 通过两套极简强类型契约解耦“多智能体编排逻辑”与“底层物理求解器”，任何第三方硬件团队均可按本规范接入新的物理场节点（热、声、光、结构）或求解器后端（KiCad、openEMS、Palace、商业 EDA MCP）。

---

## 1. 实现一个标准 `T-O-V` 专业节点

所有专业能力节点必须继承 `harness.tov_node_base.TOVNodeBase`，并严格切分三段式职责：

```python
from harness.tov_node_base import TOVNodeBase, TopologyProposal, OptimizationResult, VerificationVerdict

class MyThermalNode(TOVNodeBase):
    node_id = "thermal_enclosure_node"
    domain = "thermal"

    def propose_topology(self, ir, feedback=None, topology_step=0) -> TopologyProposal:
        # T: 仅在此调用 LLM / 规则引擎决定离散拓扑与可调参数边界（如导热垫厚度/散热片材质）
        ...

    def optimize_parameters(self, proposal, ir) -> OptimizationResult:
        # O: 严禁消耗 LLM Token！仅允许确定性数学优化器或降阶代理模型搜索候选参数
        ...

    def verify_physics(self, candidate, ir) -> VerificationVerdict:
        # V: 必须调用真实 SolverAdapter 获取物理指标，并执行 Post-Solver Sanity 核验
        ...
```

### 节点接入强约束
1. **黑板唯一通道**：节点只允许读取 `HardwareIR` 与写回结构化补丁/证据，禁止与其他节点私下传递非结构化自然语言对话文本。
2. **严禁越权修改冻结黄金区**：任何修改版图几何的节点在提交 ECO 前，必须通过 `Blackboard.audit_frozen_zones()` 哈希零触碰门禁。
3. **物理诚实**：`verify_physics()` 必须报告真实的求解器指标与产物路径；未达标时必须返回 `passed=False` 并附结构化违规原因供 `BacktrackingRouter` 升级。

---

## 2. 实现一个求解器无关 Adapter（`SolverAdapter`）

外部求解器 MCP 驱动桥与开源/纯 Python 引擎共享完全一致的 `adapters.base.SolverAdapter` 抽象基类契约：

- `adapter_name`: 求解器唯一标识（如 `ref_python_skrf`、`external_em_mcp_byos`、`community_openems_fdtd`）。
- `supported_fidelities`: 支持的保真度集合（`L1` / `L2` / `L3`）。
- `health_check(public_sanitized=True) -> AdapterHealth`: 可达性、版本与许可证状态检测（公开模式下自动脱敏本机路径）。
- `run_simulation(request: SimulationRequest) -> SimulationResult`: 执行确定性物理仿真，返回 S 参数、关键指标、无源性（`max_singular_value`）、互易性（`max_reciprocity_error`）及网格收敛误差（`mesh_delta_s`）。

参考实现：
- 零依赖纯 Python 射频后端：[adapters/ref_python_skrf/solver.py](../adapters/ref_python_skrf/solver.py)
- 厂商中立 BYO-Solver MCP 协议模板：[adapters/generic_mcp_byos/mcp_bridge.py](../adapters/generic_mcp_byos/mcp_bridge.py)
- 社区开源求解器扩展槽：[adapters/community_open_solvers/interfaces.py](../adapters/community_open_solvers/interfaces.py)
