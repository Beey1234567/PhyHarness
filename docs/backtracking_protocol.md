# L0–L3 Four-Tier Backtracking & Constitutional Arbitration Protocol

<p align="left">
  <strong>English</strong> | <a href="backtracking_protocol.zh-CN.md">简体中文</a> · <a href="../README.md">Back to README</a>
</p>

When any swimlane prepares to launch a heavy 3D solver, **`AssumeGuaranteeContractEngine` (`harness/smt_contracts.py`)** first checks cross-domain **necessary physical outer bounds** in `< 1 ms` (extracting the exact **Minimal Unsat Core (MUS)** and auto-ranking Pareto options by constitutional priority if `UNSAT`). Once inside solver execution, any `Verify (V) = FAIL` routes through **`BacktrackingRouter` + `ConstitutionalArbiter`** along four cost-escalating tiers:

```mermaid
flowchart TD
    PRE["Pre-EM Formal Contract Check (SMT / Symbolic MUS < 1 ms)"] -->|UNSAT: Deadlock Caught!| L3
    PRE -->|SAT: Necessary Outer Bounds Feasible| SOLVE["Run Physics Solver (or 0ms 3D-Halo Merkle Cache Hit)"]
    SOLVE -->|Verify (V) = PASS| OK["Commit MVCC Branch + Refresh FROZEN_HASH_LOCK"]
    SOLVE -->|Verify (V) = FAIL| L0["Level-0: In-Node Numerical Optimizer (0 LLM Tokens)"]
    L0 -->|Converges PASS| OK
    L0 -->|Budget Exhausted / Local Minimum| L1["Level-1: Expert LLM Topology Upgrade (L->Pi / Via Fence / New Primitive)"]
    L1 -->|Re-run O+V PASS| OK
    L1 -->|Still Fails or Crosses Boundary| L2["Level-2: Constitutional Arbiter + Cross-Lane Budget / B-Surface Renegotiation"]
    L2 -->|DIRTY Re-Convergence PASS| OK
    L2 -->|Hits Physical Limit (Bode-Fano / Chu-Harrington / Thermal)| L3["Level-3: Circuit-Breaker -> Quantified A/B/C Pareto Options -> Human DCP"]
```

---

## 1. Escalation Tiers & Circuit-Breaker Budgets

| Tier | Name | Executor | Allowed Actions | Escalation Trigger |
| :---: | :--- | :--- | :--- | :--- |
| **Level-0** | In-Node Parameter Optimization | Deterministic math optimizer (coordinate search / Nelder-Mead / Bayesian / E24 snapping) | Tune continuous or discrete values inside the current topology & spatial lock (**0 LLM tokens**). | Stagnation (`|Δcost| < 1e-3`) or `l0_evals_used >= max_l0_evals`. |
| **Level-1** | In-Node Topology Upgrade | Expert LLM + `rf_feature_distiller` | Consume distilled physics gradients (resonant offset $\Delta f$, loaded $Q$, capacitive/inductive quadrant) to upgrade topology (e.g., L-section → Pi-section, add stitching via fence). | `l1_topologies_tried >= max_l1_topologies` or required geometry breaches own spatial lock. |
| **Level-2** | Constitutional Arbitration & Cross-Lane Renegotiation | `ConstitutionalArbiter` + `IPDScheduler` | Roll back to prior gate; invoke weighted constitutional articles to renegotiate B-surface keepouts, stackup material, link budget, or HW-FW contracts, flagging only colliding peers **`DIRTY`**. | Conflict hits a `veto_power=True` rule, breaches fab tier, or `l2_renegotiations_tried >= max_l2_renegotiations`. |
| **Level-3** | Physical Limit Circuit-Breaker & Human DCP | Human Architect / Remote Control Plane (e.g., Grok Bot) | Freeze snapshot and generate **quantified A/B/C Pareto options** (enclosure delta, BOM delta, schedule delta, performance trade-off) for signed human DCP approval. | Non-bypassable; execution resumes only after human decision is written to `StateManifest`. |

---

## 2. Deterministic Constitutional Arbitration Rules

Cross-lane conflicts submit a typed `ConflictProposal` to `ConstitutionalArbiter`:

1. **Absolute Veto First**: Any opposing article with `veto_power=True` (spectrum EIRP, legal band, safety creepage) immediately issues `DENY`.
2. **Weighted Priority & Conditional Compensation**: When the defending article outweighs the proposer (e.g., `ART-02 RF/Antenna (75)` > `ART-04 Industrial Design (50)`) and a playbook exists, the arbiter issues **`CONDITIONAL_COMPENSATION`** (e.g., permit radome air-gap compression only if coupled radome EM retuning maintains $S_{11} \le -12\text{ dB}$).
3. **Mandatory Operating Conditions**: Any ruling relying on firmware registers (e.g., PMIC `BUCK2 = 1.035 V` Forced-PWM, Wi-Fi duty cycle `≤ 10%`) or assembly hardware automatically appends an `OperatingConditionContract` to `RiskCompromiseLedger`, locking the release to `PASS_WITH_CONDITIONS`.
