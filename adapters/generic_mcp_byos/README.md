# Generic BYO-Solver (Bring-Your-Own-Solver) MCP Bridge Templates

This directory provides **100% vendor-neutral, environment-driven MCP invocation contracts** for connecting PhyHarness to any external physics backend (open-source solvers such as `openEMS` / `Palace` / `ngspice` / `KiCad CLI`, or user-hosted private workstation MCP servers) without shipping any proprietary SDKs or vendor trademarks.

## Security & Isolation Rules

1. **Zero hardcoded local paths or endpoints** in code — all endpoints are read from environment variables:
   ```bash
   export PHYHARNESS_CIRCUIT_MCP_URL="http://127.0.0.1:8801/mcp"
   export PHYHARNESS_EM_MCP_URL="http://127.0.0.1:8802/mcp"
   export PHYHARNESS_SIPI_MCP_URL="http://127.0.0.1:8803/mcp"
   export PHYHARNESS_KICAD_CLI="/usr/bin/kicad-cli"
   ```
2. **Mandatory Pre-Flight, Capability & Post-Solver Wrapping**: Every call passes through `SolverAdapter.validate_request` (capability negotiation), `run_cross_tool_semantic_audit`, `run_pre_solver_hygiene_check`, `SolverAdapter.validate_result` (output schema check), and `run_post_solver_sanity_check` before any metric can enter the Blackboard.
3. **Zero Proprietary Files Sent to Cloud**: Only the compact `StateManifest` JSON (traffic lights + Pareto options) crosses to a remote approval plane; raw ODB++, STEP, and Touchstone files remain strictly on the local workstation.
