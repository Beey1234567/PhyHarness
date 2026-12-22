# Contributing to PhyHarness

Pull requests are welcome, from a corrected sentence to a new solver adapter. 欢迎提交 PR，中文或英文都可以。

**Good first contributions**

- Try the [tutorial](examples/return_path/README.md) and report or fix whatever confused you.
- Simulate a new board variant and explain what it teaches.
- Connect an open-source solver; the adapters in `adapters/` for most of them are still stubs.
- Fix a check that raises a false alarm or misses a real problem. A failing test is already a useful contribution.

**How to submit**

1. Fork the repository and create a branch.
2. Make one change per pull request, with a test if it changes behaviour.
3. Run the tests, `ruff` and the release check below.
4. Open the pull request and say what changed, why, and how you checked it.

For a large change, open an issue first so we can agree on the direction. Never post confidential designs: everything here is public.

The rest of this page is the reference for working on the code.

PhyHarness is a Python harness that gates multi-agent hardware design with deterministic checks.
**This repository is published. Everything committed here must be free of commercial EDA product names** (see "Publishing").

## Commands

Run from the repository root. Use a virtual environment: the system `python` may be one bundled with another tool and lack the dependencies.

```bash
py -3.12 -m venv .venv                 # Linux/macOS: python3 -m venv .venv
.venv/Scripts/python -m pip install -e ".[viz,z3,skrf,dev]"   # Linux/macOS: .venv/bin/python

python -m pytest -q                    # all tests, about 1 s
python -m pytest -q -k merge           # one topic
python -m ruff check .                 # real defects only, no style rules
python examples/run_lcg_demo.py        # core engine self-test
python showcases/02_140w_gan_potted_power_module/run_demo.py
python tools/check_public_release.py   # must print "clean" before any push
```

On Windows set `PYTHONUTF8=1` if a demo fails to print. CI runs the same steps on Ubuntu and Windows.

## Structure

| Path | Role |
|---|---|
| `schemas/` | Pydantic data contracts. `hardware_ir.py` is the design model. Imports nothing else in the repo. |
| `harness/` | Engine: `blackboard.py` (shared state, frozen zones), `ipd_scheduler.py` (gates), `mvcc_merkle_dag.py` (branch merge and result cache), `smt_contracts.py` (feasibility proofs), `constitution.py` (rule audit, arbitration), `lcg_layers.py`, `backtracking_router.py`, `tov_node_base.py` |
| `hooks/` | Deterministic checks that return a report with `passed` and `status` |
| `critics/` | Independent geometry and visual review |
| `nodes/` | Domain nodes: propose topology, optimize, verify |
| `adapters/` | Solver interface. `ref_python_skrf` runs; `generic_mcp_byos` needs an injected invoker; `community_open_solvers` are stubs that raise `NotImplementedError` |
| `profiles/` | Only `enabled_lanes` and `fab_tier` are read, and only by callers. Other keys are documentation. |
| `examples/`, `showcases/`, `demo/` | Runnable demos, case studies, videos |

Dependency direction: `schemas` <- `harness` <- `nodes`. `harness/` must not import `hooks/`, `nodes/` or `adapters/`. The `hooks` <-> `adapters` import cycle is known; do not add to it.

Gates: `G0 -> TR0 -> TR1 -> TR2 -> TR3 -> TR4_DCP`, one step at a time.

## Core constraints

1. **Fidelity is a claim about what ran.** L1 = closed-form or circuit estimate. L2/L3 = a real solver ran and left files. A passing L2/L3 verdict without `artifact_paths` is rejected. The magnetics, power and thermal nodes are L1.
2. **Missing evidence is never PASS.** Empty input, absent metrics or a skipped check returns `INCOMPLETE`.
3. **Gates take reports, not booleans.** `record_gate_check` needs the hook's report object, or a `GateAttestation` naming a person and an evidence location for items no hook can compute.
4. **No state is dropped silently.** Merge every field or raise `MergeConflictError`. After a merge, GREEN lanes whose design changed go back to YELLOW.
5. **Frozen zones stay frozen.** The lock covers traces, vias, antipads and the ground reference under the net.
6. **Constitution files are strict.** Unknown keys and unknown article ids fail to load.
7. **UNSAT means proven.** If a proof does not apply, return `UNKNOWN`.

## When you change something

- **New field on `HardwareIR` or `PCBGeometry`:** add a merge key if it is a list (`_IR_LIST_KEYS`, `_BOARD_LIST_KEYS`) and classify it in the `*_HASHED*` sets in `mvcc_merkle_dag.py`. Tests fail until you do.
- **New gate check:** add its report class to `GATE_REPORT_TYPES`.
- **New node:** report L1 unless `verify_physics` calls a `SolverAdapter` and returns its files.
- **Bug fix:** add the failing case to `tests/` first.
- Work on a branch; `main` is published.

## Do not

- Hardcode a PASS, a GREEN lane, or a solver result, including in demos. Label typed-in numbers as reference values.
- Loosen a limit, tolerance or test to make a check pass.
- Commit secrets, licence details, absolute local paths, vendor PDK files, or customer design files.
- Add videos or other large binaries to git; attach them to a GitHub Release.

## Publishing

1. Use open-source tool names (KiCad, openEMS, Palace, ElmerFEM, FEMM, ngspice, Xyce, OpenFOAM) for **integrations and target toolchains**.
2. For a **result**, name an open-source tool only if that tool really produced it. Otherwise write a neutral description such as "3D full-wave EM solver" or "reference value, source run not included". Swapping in the name of a tool that never ran is a false claim, and it creates the kind of dispute this rule exists to prevent.
3. Check file names, comments, commit messages, images and videos too. The scanner covers text only.
4. Run `python tools/check_public_release.py`. Before making the repository public, also run it with `--history`: old commits are published along with new ones.

## Deliberately not doing

Do not add these without a concrete need: a merged or rewritten core, a lane-name enum, a plugin framework, a logging stack, splitting large files for size alone, package renaming, a strict type-checking gate, a coverage threshold, SHA-pinned CI actions, or governance files.
