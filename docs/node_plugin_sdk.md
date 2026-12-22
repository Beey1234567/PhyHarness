# Third-Party Physics Node & Solver Adapter SDK

<p align="left">
  <strong>English</strong> | <a href="node_plugin_sdk.zh-CN.md">简体中文</a> · <a href="../README.md">Back to README</a>
</p>

PhyHarness decouples multi-agent orchestration from physical simulation engines through two minimal, strongly-typed Python base classes so any hardware team can plug in new physics domains (thermal, acoustics, photonics) or EDA backends (KiCad, openEMS, Palace, external MCP servers).

---

## 1. Implementing a Standard `T-O-V` Engineering Node

Every domain swimlane subclasses `harness.tov_node_base.TOVNodeBase` and strictly separates three stages:

```python
from harness.tov_node_base import TOVNodeBase, TopologyProposal, OptimizationResult, VerificationVerdict

class MyThermalNode(TOVNodeBase):
    node_id = "thermal_enclosure_node"
    domain = "thermal"

    def propose_topology(self, ir, feedback=None, topology_step=0) -> TopologyProposal:
        # T: Discrete architectural choice & parameter bounds (LLM / expert rules)
        ...

    def optimize_parameters(self, proposal, ir) -> OptimizationResult:
        # O: STRICTLY ZERO LLM TOKENS — deterministic mathematical optimization only
        ...

    def verify_physics(self, candidate, ir) -> VerificationVerdict:
        # V: Call a real SolverAdapter + run Post-Solver Sanity checks
        ...
```

### Mandatory Node Invariants
1. **Blackboard-Only I/O**: Read from `HardwareIR` and return structured updates/evidence; never exchange prose chat with sibling nodes.
2. **Respect Frozen Golden Zones**: Any layout-mutating node must pass `Blackboard.audit_frozen_zones()` before committing an ECO.
3. **Physical Honesty**: `verify_physics()` must report genuine solver metrics and artifact paths; failing targets must return `passed=False` with structured violations for `BacktrackingRouter`.

---

## 2. Implementing a Solver-Agnostic Adapter (`SolverAdapter`)

External solver MCP bridges and open-source/Python engines share the exact same `adapters.base.SolverAdapter` contract:

- `adapter_name`: Unique backend identifier (e.g., `ref_python_skrf`, `external_em_mcp_byos`, `community_openems_fdtd`).
- `supported_fidelities`: Supported fidelity set (`L1` / `L2` / `L3`).
- `health_check(public_sanitized=True) -> AdapterHealth`: Reachability, version, and license status (auto-redacts local paths in public mode).
- `run_simulation(request: SimulationRequest) -> SimulationResult`: Executes deterministic simulation and returns S-parameters, metrics, passivity (`max_singular_value`), reciprocity (`max_reciprocity_error`), and mesh convergence (`mesh_delta_s`).

Reference implementations:
- Zero-dependency pure-Python RF backend: [adapters/ref_python_skrf/solver.py](../adapters/ref_python_skrf/solver.py)
- Vendor-neutral BYO-Solver MCP templates: [adapters/generic_mcp_byos/mcp_bridge.py](../adapters/generic_mcp_byos/mcp_bridge.py)
- Community open-source solver extension slots: [adapters/community_open_solvers/interfaces.py](../adapters/community_open_solvers/interfaces.py)
