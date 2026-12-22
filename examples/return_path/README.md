# Your first high-frequency simulation, from zero

<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>

You need no simulation experience, no licence and, for the first three steps, no solver. In about 15 minutes you will see how the same copper behaves differently at high frequency, repair a board, and get a report you can read.

**The board:** a 14 mm trace, 0.2 mm above a ground plane, on a 20 x 20 mm board. A signal goes in at one end and should come out at the other. All high-frequency numbers below come from a 3D simulation with the open-source solver [openEMS](https://www.openems.de/). The results are stored in [`data/`](data).

## Step 1: Get the report (2 minutes)

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness
pip install -e ".[viz,skrf]"
python examples/return_path/analyze.py
```

Open `return_path_report/report.html`. It holds every number and plot on this page and explains how to read them.

## Step 2: See what changes at high frequency

![The solid board at DC and at 5.5 GHz](dc_vs_high_frequency.png)

**The return current moves.** Every signal needs a way back, here through the ground plane. At DC the current spreads over the whole plane, and only 17% stays within 1 mm of the trace. At 5.5 GHz, 87% does. Nothing about the copper changed. At DC current follows the least resistance; at high frequency it follows the smallest loop, directly under the trace.

**A short trace becomes long.** At 0.1 GHz both ends of the trace move together. At 5.5 GHz the far end is 168° behind, so it is near its minimum when the near end is at its maximum. The trace is no longer "just a wire".

## Step 3: Break the ground, then repair it

A 2 mm slot now cuts the ground plane in two. We try the same repair, a 2 mm wide copper bridge, in two places.

![Ground current, S21 and bit stream for the four boards](boards.png)

```text
Board               Check  Ground at DC  Arrives at 1 GHz  2.45 GHz  5.5 GHz
Solid ground        PASS   1.0 mohm                  99 %      99 %     98 %
2 mm slot           FAIL   open circuit              14 %      77 %      9 %
Bridge 10 mm away   FAIL   2.7 mohm                  78 %      22 %     23 %
Bridge under trace  PASS   1.9 mohm                  99 %      99 %     98 %
```

- **Slot, no repair:** at 5.5 GHz 9% of the power arrives. 62% is reflected, and 29% is radiated or lost.
- **Bridge 10 mm away:** an ohmmeter says the ground is repaired, and even a 1 Gbit/s bit stream looks fine. But at 2.45 GHz only 22% arrives, *less than without the repair*. The return current has to take a long detour.
- **Bridge under the trace:** the same amount of copper, and the signal is back to that of the solid board.

**What to take away:** at high frequency, *where* the ground connects matters as much as *whether* it connects. Give the return current an unbroken path under the trace.

### How to read the terms

| Term | Meaning |
|---|---|
| S21 | What arrives compared with what was sent. 0 dB is everything, -3 dB half the power, -10 dB a tenth |
| S11 | What bounces back to the sender |
| Radiated or lost | The rest. Anything above the solid board's 1 to 2% mostly leaves as radio waves and can disturb other circuits |
| Check | The harness's layout check. It looks at the geometry only and runs no solver |

## Step 4: Simulate your own change

Move the bridge or change the slot. **Guess the result first**, then compare. Would a bridge at y = 7, just beside the trace, be good enough?

**Without a solver, on GitHub's machines:** fork this repository, open the **Actions** tab, enable workflows if asked, choose **Simulate my board**, then **Run workflow**. Enter a slot width and a bridge height. Download the report from the finished run.

**On your own computer:** install [openEMS](https://github.com/thliebig/openEMS-Project/releases) with its Python packages (the Windows download contains them, for Python 3.13 and 3.14) and `pip install h5py`. Then:

```bash
python examples/return_path/simulate.py --quick --bridge-y 7 --name my_board --out my_run
python examples/return_path/analyze.py --data my_run
```

The quick run took about 1.5 minutes on a 32-thread desktop. Your board appears in the report next to the four stored ones. If a result surprises you, check it with [the next section](#when-your-simulation-looks-wrong).

## When your simulation looks wrong

A solver always gives you an answer, even when the model is wrong. We made every mistake below while building this example, and repeated the first three on purpose to measure them.

### Three checks before you trust a result

```python
import numpy as np, skrf

net = skrf.Network("my_run/my_board.s2p")
s = net.s
gain = np.linalg.svd(s, compute_uv=False).max()
print(f"1. Largest gain: {gain:.4f}")
print(f"2. Difference between directions: {abs(s[:, 0, 1] - s[:, 1, 0]).max():.4f}")
print(f"3. Power missing at {net.f[0] / 1e6:.0f} MHz: {100 * (1 - (abs(s[0, :, 0]) ** 2).sum()):.1f} %")
```

| Check | Why | On this board |
|---|---|---|
| 1. Largest gain | Copper and plastic cannot create power, so it must not exceed 1 | Up to 1.001 in the stored data, up to 1.003 with `--quick`. Clearly more means a modelling error |
| 2. Difference between directions | This board must behave the same from left to right as from right to left | 0.001 or less |
| 3. Power missing at the lowest frequency | Such a small board hardly radiates or heats up at 50 MHz | Below 1%. A slotted board can show about -0.2%, which is a small numerical error. This check does not apply to boards that are meant to absorb or radiate there |

Then run once more with a finer mesh (`--cell-scale 1 --margin-mm 32` instead of `--quick`). If your conclusion changes, the mesh was too coarse.

### What went wrong for us

| What you see | Cause | Fix |
|---|---|---|
| The solid board loses 8% of its power at 50 MHz, where 0.5% is normal | The dielectric loss was entered as a fixed conductivity, matched at 10 GHz. That makes the loss far too high at low frequency | Leave the loss out and say so, as here, or use a material model whose loss follows frequency |
| More power comes out than goes in, and it gets worse with frequency: gain 1.003 at 7 GHz, 1.018 at 10 GHz, on a mesh where the correct model stays below 1 up to 7 GHz | The port was as wide as the trace | A port half as wide as the trace, and only keep the band where check 1 holds |
| The slotted board runs for 36,000 time steps, the solid one for 4,000 | The absorbing boundary was only 20 mm away, too close for the low-frequency field around the slot | Move it to 32 mm: 12,000 steps. The run took 68 s instead of 165 s although the model is larger, and S-parameters changed by 0.002 at most |
| The current map is empty | openEMS writes the field positions in metres, the model is in millimetres | Multiply the positions by 1000 |

**The first mistake passes checks 1 and 2.** Only check 3 finds it. So no single check is enough, and passing all three still does not replace a measurement.

`--quick` keeps the 20 mm distance. If your slotted board is slow, use `--cell-scale 1.5 --margin-mm 32` instead: the same mesh, with more air.

## Step 5: Turn it into your own flow

You have now used each part of a simulation flow:

| Part | In this example | In your project |
|---|---|---|
| Describe the design | `build_board()` in [`check_board.py`](../check_board.py) | Your boards as [`HardwareIR`](../../schemas/hardware_ir.py) |
| Check before simulating | Layout check, PASS or FAIL | The checks in [`hooks/`](../../hooks) |
| Simulate | [`simulate.py`](simulate.py) | Your solver, connected through a [`SolverAdapter`](../../docs/node_plugin_sdk.md) |
| Read and report | [`analyze.py`](analyze.py) | Your limits and plots |
| Decide | Which repair works? | [Gates](../../docs/architecture_ipd_matrix.md) that refuse to pass without evidence |

## What these numbers cover

They apply to this small board only. The model has a lossless dielectric and ideal 50 ohm ports, covers 0.05 to 7 GHz, and has not been compared with a measurement. The DC values are calculated on the same copper shapes by `analyze.py`. `--quick` uses a coarse mesh: good for comparing ideas, not for final numbers.
