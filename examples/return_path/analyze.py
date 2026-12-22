"""Turn simulation results into plots and a report that explains how to read them. No solver needed.

    pip install -e ".[viz,skrf]"
    python examples/return_path/analyze.py                  # the four stored boards
    python examples/return_path/analyze.py --data my_run    # your own simulate.py results, next to the stored ones

Writes report.html and two images to return_path_report/. The high-frequency numbers come from the stored openEMS
results in data/. The DC numbers are solved here, on the same copper shapes.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from examples.check_board import build_board
from hooks.post_layout_pathology import run_post_layout_pathology_scan

DATA = HERE / "data"
TABLE_GHZ = (1.0, 2.45, 5.5)
SIGMA_COPPER = 5.8e7  # S/m, the same value as in simulate.py
BITS = np.array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0])  # 1 Gbit/s, repeats every 20 ns
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]


class Board:
    """One simulated board: its geometry, layout check, S-parameters and ground current."""

    def __init__(self, name: str, folder: Path, label: str, slot_mm: float, bridge_y: float | None):
        import skrf

        self.name, self.label, self.slot_mm, self.bridge_y = name, label, slot_mm, bridge_y
        self.geometry = build_board(slot_mm, bridge_y)
        self.check = run_post_layout_pathology_scan(self.geometry).status.value
        self.net = skrf.Network(str(folder / f"{name}.s2p"))
        self.current = dict(np.load(folder / f"{name}_ground_current.npz"))

    def s(self, ghz: float) -> tuple[complex, complex]:
        """S11 (what comes back) and S21 (what arrives) at the nearest simulated frequency."""
        return tuple(self.net.s[int(np.abs(self.net.f - ghz * 1e9).argmin()), :, 0])

    def power_split(self, ghz: float) -> tuple[float, float, float]:
        """Percent of the power sent in that arrives, is reflected, or does neither (radiated or lost in copper)."""
        s11, s21 = self.s(ghz)
        arrives, reflected = 100 * abs(s21) ** 2, 100 * abs(s11) ** 2
        return arrives, reflected, 100 - arrives - reflected


def load_boards(folder: Path = DATA) -> list[Board]:
    index = json.loads((folder / "boards.json").read_text(encoding="utf-8"))
    return [Board(name, folder, **info) for name, info in index.items()]


def solve_dc(geometry, cell: float = 0.1):
    """Direct current through the ground copper between the two trace ends (thin-sheet Laplace equation).

    Returns the ground resistance in ohm (infinite if the copper is not connected) and x, y, |K| in A/m for 1 A.
    """
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.linalg import spsolve

    width, length = geometry.board_outline_mm
    x, y = np.arange(cell / 2, width, cell), np.arange(cell / 2, length, cell)
    xx, yy = np.meshgrid(x, y, indexing="ij")
    copper = np.zeros(xx.shape, bool)
    for p in geometry.planes:
        copper |= (xx > p.x_min_mm) & (xx < p.x_max_mm) & (yy > p.y_min_mm) & (yy < p.y_max_mm)
    ident = np.full(copper.shape, -1)
    ident[copper] = np.arange(copper.sum())
    trace = geometry.traces[0]

    def contact(px: float) -> np.ndarray:
        """Cells under one port: half the trace wide, one cell on either side of the trace end."""
        return ident[(np.abs(xx - px) < cell) & (np.abs(yy - trace.y1_mm) < trace.width_mm / 4 + cell / 2) & copper]

    source, sink = contact(trace.x1_mm), contact(trace.x2_mm)
    a = np.concatenate([ident[:-1][copper[:-1] & copper[1:]], ident[:, :-1][copper[:, :-1] & copper[:, 1:]]])
    b = np.concatenate([ident[1:][copper[:-1] & copper[1:]], ident[:, 1:][copper[:, :-1] & copper[:, 1:]]])
    n = int(copper.sum())
    links = coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n))
    links = (links + links.T).tocsr()
    part = connected_components(links, directed=False)[1]
    if part[source[0]] != part[sink[0]]:
        return float("inf"), x, y, np.zeros(copper.shape)

    thickness = next(layer.thickness_mm for layer in geometry.stackup if layer.name == "In1.Cu") * 1e-3
    sheet_ohm = 1 / (SIGMA_COPPER * thickness)
    amps = np.zeros(n)
    amps[source] += 1 / len(source)
    amps[sink] -= 1 / len(sink)
    matrix = (diags(np.asarray(links.sum(1)).ravel()) - links).tocsr()
    keep = np.arange(1, n)  # cell 0 is the 0 V reference
    volts = np.zeros(n)
    volts[keep] = spsolve(matrix[keep][:, keep].tocsc(), amps[keep] * sheet_ohm)
    v = np.where(copper, volts[ident], np.nan)
    kx, ky = (np.nan_to_num(np.gradient(v, cell * 1e-3, axis=i)) / sheet_ohm for i in (0, 1))
    return float(volts[source].mean() - volts[sink].mean()), x, y, np.hypot(kx, ky)


def current_at_high_frequency(board: Board):
    """x, y and |K| in A/m per ampere of signal current sent in (1 V incident on 50 ohm is 20 mA)."""
    m = board.current
    return m["x"], m["y"], 50 * np.sqrt(np.abs(m["kx"]) ** 2 + np.abs(m["ky"]) ** 2)


def share_near_trace(x, y, k, at_x: float = 6.0, within: float = 1.0) -> float:
    """Percent of the ground current crossing x = at_x that stays within 1 mm of the trace centre line."""
    row = k[int(np.abs(np.asarray(x) - at_x).argmin())]
    fine = np.linspace(y[0], y[-1], 8001)
    value = np.interp(fine, y, row)
    return 100 * value[np.abs(fine - 5.0) <= within].sum() / value.sum()


def bit_stream(net) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Send a repeating bit pattern through S21. Returns time in ns, the sent and the received waveform."""
    step = net.f[1] - net.f[0]
    harmonics = np.rint(net.f / step).astype(int)
    if not np.allclose(harmonics * step, net.f, rtol=1e-9) or harmonics[0] != 1:
        raise ValueError("S-parameters must sit on harmonics of the pattern's repeat rate")
    n = 4000
    t = np.arange(n) / (n * step)
    sent = np.fft.rfft(np.repeat(BITS, n // len(BITS)).astype(float))
    freq = np.arange(len(sent)) * step
    sent *= np.exp(-((freq / 2.8e9) ** 2))  # finite rise time, so nothing is left at the 7 GHz band edge
    s21 = np.zeros(len(sent), complex)
    s21[harmonics] = net.s[:, 1, 0]
    s21[0] = net.s[0, 1, 0].real  # 0 Hz is outside the data; use the lowest simulated point
    return t * 1e9, np.fft.irfft(sent, n), np.fft.irfft(sent * s21, n)


def results_table(boards: list[Board]) -> str:
    wide = max(len(b.label) for b in boards)
    rows = [f"{'Board':<{wide}}  Check  Ground at DC  Arrives at 1 GHz  2.45 GHz  5.5 GHz"]
    for b in boards:
        ohm = solve_dc(b.geometry)[0]
        dc = "open circuit" if np.isinf(ohm) else f"{ohm * 1e3:.1f} mohm"
        a, m, h = (b.power_split(g)[0] for g in TABLE_GHZ)
        rows.append(f"{b.label:<{wide}}  {b.check:<5}  {dc:<12}  {a:14.0f} %  {m:6.0f} %  {h:5.0f} %")
    return "\n".join(rows)


def _style():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.edgecolor": "#bbbbbb", "axes.titlesize": 11})
    ramp = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
    return plt, ramp


def _plain(ax) -> None:
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)


def _map(ax, x, y, k, geometry, ramp, peak):
    level = 20 * np.log10(np.maximum(k, 1e-9) / peak).T
    image = ax.pcolormesh(x, y, level, cmap=ramp, vmin=-40, vmax=0, shading="gouraud", rasterized=True)
    left, right = geometry.planes[0].x_max_mm, geometry.planes[1].x_min_mm
    if right > left:
        gaps, low = [], 0.0
        for p in sorted(geometry.planes[2:], key=lambda p: p.y_min_mm):
            gaps.append((low, p.y_min_mm))
            low = p.y_max_mm
        for a, b in [*gaps, (low, 20.0)]:
            ax.fill_between([left, right], a, b, facecolor="#efefef", edgecolor="#aaaaaa", hatch="///", lw=0)
    trace = geometry.traces[0]
    ax.plot([trace.x1_mm, trace.x2_mm], [trace.y1_mm] * 2, color=INK, lw=1, ls=(0, (4, 3)))
    ax.set(xlim=(0, 20), ylim=(0, 20), aspect="equal", xlabel="x (mm)", xticks=range(0, 21, 5), yticks=range(0, 21, 5))
    return image


def plot_basics(solid: Board, out: Path) -> None:
    """The same undamaged board at DC and at high frequency."""
    plt, ramp = _style()
    fig = plt.figure(figsize=(11, 8.6), layout="constrained")
    top, bottom = fig.subfigures(2, 1, height_ratios=[1.5, 1])
    ghz = float(solid.current["freq_hz"]) / 1e9
    _, *dc = solve_dc(solid.geometry)
    hf = current_at_high_frequency(solid)
    peak = np.percentile(hf[2], 99.5)
    axes = top.subplots(1, 2, sharey=True)
    for ax, (x, y, k), name in zip(axes, (dc, hf), ("DC", f"{ghz:g} GHz")):
        image = _map(ax, x, y, k, solid.geometry, ramp, peak)
        ax.set_title(f"{name}: {share_near_trace(x, y, k):.0f}% of the current within 1 mm of the trace", loc="left", weight="bold")
    axes[0].set_ylabel("y (mm)")
    top.colorbar(image, ax=axes, shrink=0.85, label="ground current (dB)")
    top.suptitle("Same copper, same signal current: where it returns in the ground plane (dashed: trace above)",
                 x=0.01, ha="left", size=12, weight="bold")
    for ax, g in zip(bottom.subplots(1, 2, sharey=True), (0.1, ghz)):
        s21 = solid.s(g)[1]
        t = np.linspace(0, 2 / g, 500)
        ax.plot(t, np.sin(2 * np.pi * g * t), color="#999999", lw=1.5, ls="--", label="Sent")
        ax.plot(t, abs(s21) * np.sin(2 * np.pi * g * t + np.angle(s21)), color=COLORS[0], lw=2, label="Arriving 14 mm away")
        ax.set(xlim=(0, 2 / g), xlabel="Time (ns)")
        ax.set_title(f"{g:g} GHz: arrives {-np.degrees(np.angle(s21)) % 360:.0f}° late", loc="left", weight="bold")
        _plain(ax)
    bottom.axes[0].set_ylabel("Voltage (relative)")
    bottom.legend(*bottom.axes[0].get_legend_handles_labels(), frameon=False, loc="outside lower center", ncols=2)
    fig.savefig(out, dpi=110)
    plt.close(fig)


def plot_boards(boards: list[Board], out: Path) -> None:
    """Ground current, S21 and a bit stream for every board."""
    plt, ramp = _style()
    n = len(boards)
    rows = (n + 3) // 4
    fig = plt.figure(figsize=(13, 3.7 * rows + 4.2), layout="constrained")
    top, bottom = fig.subfigures(2, 1, height_ratios=[3.7 * rows, 4.2])
    peak = np.percentile(current_at_high_frequency(boards[0])[2], 99.5)
    axes = top.subplots(rows, 4, sharey=True, squeeze=False).ravel()
    for ax in axes[n:]:
        ax.set_visible(False)
    for ax, b in zip(axes, boards):
        image = _map(ax, *current_at_high_frequency(b), b.geometry, ramp, peak)
        ax.set_title(f"{b.label}\ncheck: {b.check}, arrives: {b.power_split(5.5)[0]:.0f}%", loc="left", weight="bold")
    axes[0].set_ylabel("y (mm)")
    top.colorbar(image, ax=list(axes), shrink=0.8, label="ground current (dB)")
    top.suptitle("Ground current at 5.5 GHz (dashed: trace above, hatched: no copper)", x=0.01, ha="left", size=12, weight="bold")
    left, right = bottom.subplots(1, 2)
    for i, b in enumerate(boards):
        color = COLORS[i % len(COLORS)]
        left.plot(b.net.f / 1e9, b.net.s_db[:, 1, 0], color=color, lw=2, ls="--" if i % 2 else "-", label=b.label)
        t, sent, received = bit_stream(b.net)
        base = 1.6 * (n - 1 - i)
        right.plot(t, sent + base, color="#aaaaaa", lw=1.2, ls="--")
        right.plot(t, received + base, color=color, lw=2)
        right.text(-0.3, base + 0.1, b.label, ha="right")
    left.set(xlim=(0, 7), ylim=(-30, 2), xlabel="Frequency (GHz)", ylabel="S21 (dB)")
    left.set_title("How much of the signal arrives (0 dB = all of it)", loc="left", weight="bold")
    left.legend(frameon=False, loc="lower right")
    right.set(xlim=(0, 20), xlabel="Time (ns)", yticks=[])
    right.set_title("A 1 Gbit/s bit stream at the far end (dashed: sent)", loc="left", weight="bold")
    for ax in (left, right):
        _plain(ax)
    right.spines["left"].set_visible(False)
    fig.savefig(out, dpi=110)
    plt.close(fig)


def write_report(boards: list[Board], folder: Path) -> Path:
    def picture(name: str, alt: str) -> str:
        return f'<img alt="{alt}" src="data:image/png;base64,{base64.b64encode((folder / name).read_bytes()).decode()}">'

    cells = []
    for b in boards:
        ohm = solve_dc(b.geometry)[0]
        dc = "open circuit" if np.isinf(ohm) else f"{ohm * 1e3:.1f} mΩ"
        for i, g in enumerate(TABLE_GHZ):
            a, r, x = b.power_split(g)
            first = f'<th rowspan="3">{html.escape(b.label)}</th><td rowspan="3">{b.check}</td><td rowspan="3">{dc}</td>' if i == 0 else ""
            db = 20 * np.log10(abs(b.s(g)[1]))
            cells.append(f"<tr>{first}<td>{g:g} GHz</td><td>{db:.1f} dB</td><td>{a:.0f}%</td><td>{r:.0f}%</td><td>{x:.0f}%</td></tr>")
    sources = "".join(f"<li>{html.escape(b.label)}: {html.escape(b.net.comments.strip())}</li>" for b in boards)
    text = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Return path simulation report</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;color:{INK};background:#fff;max-width:1000px;margin:2rem auto;padding:0 1rem}}
img{{max-width:100%}}div{{overflow-x:auto}}table{{border-collapse:collapse}}th,td{{border-bottom:1px solid {GRID};padding:.35rem .8rem;text-align:left}}</style></head><body>
<h1>Return path simulation report</h1>
<p>A 14 mm trace on a 20 x 20 mm board, 0.2 mm above its ground plane. A signal goes in at one end; the report shows what reaches the other.</p>
<h2>Results</h2>
<div><table><tr><th>Board</th><th>Layout check</th><th>Ground resistance at DC</th><th>Frequency</th><th>S21</th><th>Arrives</th><th>Reflected</th><th>Radiated or lost</th></tr>{"".join(cells)}</table></div>
<h2>How to read it</h2>
<ul>
<li><b>S21</b> compares what arrives with what was sent. 0 dB is everything, -3 dB is half the power, -10 dB is a tenth.</li>
<li><b>Reflected</b> power (S11) bounces back to the sender because the path changes suddenly.</li>
<li><b>Radiated or lost</b> is the rest. Compare it with the solid board: the extra part mostly leaves as radio waves, so it can disturb other circuits.</li>
<li><b>Ground resistance at DC</b> is what an ohmmeter would measure. If two boards agree there but not in S21, the difference is a high-frequency effect.</li>
<li><b>Ground current</b> maps: a tight dark band under the trace is healthy. Current along slot and board edges means the return path is broken.</li>
</ul>
<h2>All boards</h2>{picture("boards.png", "Ground current, S21 and bit stream for every board")}
<h2>The solid board at DC and at high frequency</h2>{picture("dc_vs_high_frequency.png", "Ground current and delay at DC and 5.5 GHz")}
<h2>Where the numbers come from</h2>
<ul>{sources}<li>DC: thin-sheet Laplace equation on the same copper shapes, solved by analyze.py.</li></ul>
<p>The model has a lossless dielectric and ideal 50 ohm ports. The numbers apply to this small board only.</p>
</body></html>
"""
    out = folder / "report.html"
    out.write_text(text, encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA, help="folder written by simulate.py (default: the stored boards)")
    parser.add_argument("--out", type=Path, default=Path("return_path_report"))
    args = parser.parse_args()
    boards = load_boards()
    if args.data.resolve() != DATA.resolve():
        boards += [b for b in load_boards(args.data) if b.name not in {x.name for x in boards}]
    args.out.mkdir(parents=True, exist_ok=True)
    print(results_table(boards))
    plot_basics(boards[0], args.out / "dc_vs_high_frequency.png")
    plot_boards(boards, args.out / "boards.png")
    print(f"\nReport: {write_report(boards, args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
