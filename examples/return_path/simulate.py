"""Full-wave 3D simulation of the board in examples/check_board.py, using the open-source solver openEMS (FDTD).

You only need this script to simulate a board of your own or to regenerate data/. See README.md in this folder.

    python examples/return_path/simulate.py --quick --bridge-y 10 --name my_board --out my_run   # your own variant
    python examples/return_path/simulate.py                                                     # the four stored boards

Model: both ends of the trace are 50 ohm ports to the ground plane below. Copper is a 35 um conducting sheet. The
dielectric is lossless, so power that reaches neither port was radiated or lost in copper.

Accuracy of the stored data: a coarser mesh (cell scale 1 instead of 0.7) changes no S-parameter by more than 0.016 on
the solid and slotted boards. --quick uses a much coarser mesh: good for comparing ideas, not for final numbers.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from examples.check_board import build_board

CASES = {
    "solid": {"label": "Solid ground", "slot_mm": 0.0, "bridge_y": None},
    "slot": {"label": "2 mm slot", "slot_mm": 2.0, "bridge_y": None},
    "bridge_far": {"label": "Bridge 10 mm away", "slot_mm": 2.0, "bridge_y": 15.0},
    "bridge_near": {"label": "Bridge under trace", "slot_mm": 2.0, "bridge_y": 5.0},
}
F_PULSE = 20e9  # the excitation covers more than we keep, so the kept band is well excited
FREQ = np.linspace(50e6, 7e9, 140)
MAP_FREQ = 5.5e9


def spaced(anchors: list[float], step: float) -> np.ndarray:
    """Mesh lines through every anchor, no further apart than step."""
    lines: list[float] = []
    for a, b in zip(anchors, anchors[1:]):
        lines.extend(np.linspace(a, b, max(1, math.ceil((b - a) / step - 1e-9)) + 1)[:-1])
    return np.array([*lines, anchors[-1]])


def grade(start: float, stop: float, first: float, biggest: float, ratio: float = 1.35) -> list[float]:
    """Lines growing from start towards stop (either direction)."""
    sign, pos, step, out = (1 if stop > start else -1), start, first, []
    while abs(stop - pos) > step * 1.5:
        pos += sign * step
        out.append(pos)
        step = min(step * ratio, biggest)
    return [*out, stop]


def run_one(case: str, slot_mm: float, bridge_y: float | None, excited: int, scale: float, margin: float, work: Path) -> None:
    """One solver run: excite one port, save the S-parameter column and the ground-plane current."""
    import h5py
    from CSXCAD import ContinuousStructure
    from openEMS import openEMS

    board = build_board(slot_mm, bridge_y)
    trace = board.traces[0]
    core = next(layer for layer in board.stackup if layer.kind == "dielectric")
    copper = next(layer for layer in board.stackup if layer.kind == "copper")
    width, length = board.board_outline_mm
    h, w = core.thickness_mm, trace.width_mm

    fdtd = openEMS(NrTS=600000, EndCriteria=1e-5)
    fdtd.SetGaussExcite(F_PULSE / 2, F_PULSE / 2)
    fdtd.SetBoundaryCond(["PML_8"] * 6)
    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    grid = csx.GetGrid()
    grid.SetDeltaUnit(1e-3)

    # Fine cells at the ports, the trace edges and the slot edges; coarser cells in air.
    fine, big = 0.35 * scale, 2.0 * scale
    d = 0.06 * scale
    y0 = trace.y1_mm
    edge_x = sorted({0.0, trace.x1_mm, trace.x2_mm, width, *(v for p in board.planes for v in (p.x_min_mm, p.x_max_mm))})
    x = spaced(edge_x, fine)
    y = np.concatenate([
        [y0 + s * v for s in (-1, 1) for v in (0.0, w / 4, w / 2 - d / 3, w / 2 + 2 * d / 3)],
        grade(y0 + w / 2 + 2 * d / 3, length, d * 1.4, 0.6 * scale),
        grade(y0 - w / 2 - 2 * d / 3, 0.0, d * 1.4, 0.6 * scale),
    ])
    for p in board.planes:  # put a mesh line on each bridge edge
        for edge in (p.y_min_mm, p.y_max_mm):
            if 0 < edge < length:
                y[np.abs(y - edge).argmin()] = edge
    n_h = max(4, round(4 / scale))
    z = np.concatenate([np.linspace(0, h, n_h + 1), grade(h, h + margin, h / n_h, big), grade(0, -margin, h / n_h, big)])
    x = np.concatenate([x, grade(width, width + margin, fine, big), grade(0, -margin, fine, big)])
    y = np.concatenate([y, grade(length, length + margin, 0.6 * scale, big), grade(0, -margin, 0.6 * scale, big)])
    for axis, lines in zip("xyz", (x, y, z)):
        grid.AddLine(axis, np.unique(np.round(lines, 6)))

    csx.AddMaterial("substrate", epsilon=core.er).AddBox([0, 0, 0], [width, length, h], priority=1)
    sheet = csx.AddConductingSheet("copper", conductivity=5.8e7, thickness=copper.thickness_mm * 1e-3)
    for p in board.planes:
        sheet.AddBox([p.x_min_mm, p.y_min_mm, 0], [p.x_max_mm, p.y_max_mm, 0], priority=10)
    sheet.AddBox([trace.x1_mm, y0 - w / 2, h], [trace.x2_mm, y0 + w / 2, h], priority=10)

    ports = [
        fdtd.AddLumpedPort(n, 50, [px, y0 - w / 4, 0], [px, y0 + w / 4, h], "z", excite=float(n == excited), priority=5)
        for n, px in ((1, trace.x1_mm), (2, trace.x2_mm))
    ]
    dump = csx.AddDump("Hf", dump_type=11, dump_mode=2, file_type=1, frequency=[MAP_FREQ])
    dump.AddBox([0, 0, -h / n_h], [width, length, h / n_h])

    sim = Path(tempfile.mkdtemp(prefix=f"{case}_{excited}_", dir=work))
    cwd = os.getcwd()
    fdtd.Run(str(sim), cleanup=True, numThreads=3)
    os.chdir(cwd)

    for p in ports:
        p.CalcPort(str(sim), FREQ, ref_impedance=50)
    incident = ports[excited - 1].uf_inc
    out = {f"s{n}": p.uf_ref / incident for n, p in enumerate(ports, 1)}

    if excited == 1:  # surface current on the ground plane: K = z x (H_above - H_below)
        with h5py.File(sim / "Hf.h5", "r") as f:
            mx, my, mz = (np.array(f["Mesh"][k]) * 1e3 for k in "xyz")  # m to mm
            field = np.array(f["FieldData/FD/f0"])  # (Hx/Hy/Hz, x, y, z)
        above, below = np.flatnonzero(mz > 0)[0], np.flatnonzero(mz < 0)[-1]
        jump = field[..., above] - field[..., below]
        incident_v = np.interp(MAP_FREQ, FREQ, incident.real) + 1j * np.interp(MAP_FREQ, FREQ, incident.imag)
        out.update(map_x=mx, map_y=my, map_kx=-jump[1] / incident_v, map_ky=jump[0] / incident_v)
    np.savez(work / f"{case}_{excited}.npz", cells=np.array([len(np.unique(np.round(v, 6))) for v in (x, y, z)]), **out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", help="simulate one board of your own and store it under this name")
    parser.add_argument("--slot-mm", type=float, default=2.0, help="with --name: slot width (default: 2)")
    parser.add_argument("--bridge-y", type=float, help="with --name: height of a 2 mm ground bridge (the trace is at 5)")
    parser.add_argument("--only", nargs="+", choices=list(CASES), help="simulate only some of the stored boards")
    parser.add_argument("--quick", action="store_true", help="coarse mesh, a few minutes on a laptop")
    parser.add_argument("--out", type=Path, default=HERE / "data")
    parser.add_argument("--cell-scale", type=float, default=0.7, help="multiply every cell size (default: 0.7)")
    parser.add_argument("--margin-mm", type=float, default=32.0, help="air around the board, including the absorber")
    parser.add_argument("--one", nargs=2, metavar=("PORT", "WORK"), help=argparse.SUPPRESS)
    a = parser.parse_args()
    scale, margin = (1.5, 20.0) if a.quick else (a.cell_scale, a.margin_mm)
    if a.one:
        run_one(a.name, a.slot_mm, a.bridge_y, int(a.one[0]), scale, margin, Path(a.one[1]))
        return 0
    if a.name:
        if not a.name.isidentifier() or a.name in CASES:
            parser.error("--name must be letters, digits and underscores, and not one of the stored boards")
        if a.out.resolve() == (HERE / "data").resolve():
            parser.error("choose an --out folder for your own board")
        if not 0 <= a.slot_mm <= 6 or (a.bridge_y is not None and not 1 <= a.bridge_y <= 19):
            parser.error("--slot-mm must be 0 to 6 and --bridge-y 1 to 19")
        label = f"Mine: {a.slot_mm:g} mm slot" + (f", bridge {a.bridge_y:g}" if a.bridge_y is not None and a.slot_mm else "")
        cases = {a.name: {"label": label, "slot_mm": a.slot_mm, "bridge_y": a.bridge_y}}
    else:
        cases = {c: CASES[c] for c in a.only or CASES}

    import skrf

    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="return_path_") as tmp:
        def launch(job: tuple[str, int]) -> None:
            case, port = job
            board = cases[case]
            command = [sys.executable, __file__, "--one", str(port), tmp, "--name", case, "--slot-mm", str(board["slot_mm"]),
                       "--cell-scale", str(scale), "--margin-mm", str(margin)]
            if board["bridge_y"] is not None:
                command += ["--bridge-y", str(board["bridge_y"])]
            print(f"Simulating {board['label']}, signal into port {port} ...", flush=True)
            log = Path(tmp) / f"{case}_{port}.log"
            with log.open("w") as f:
                failed = subprocess.run(command, stdout=f, stderr=f).returncode
            if failed:
                raise RuntimeError(f"openEMS run failed for {case}, port {port}:\n" + log.read_text(errors="replace")[-3000:])
        with ThreadPoolExecutor(min(4, max(2, (os.cpu_count() or 4) // 3))) as pool:
            list(pool.map(launch, [(c, p) for c in cases for p in (1, 2)]))
        for case, board in cases.items():
            columns = []
            for port in (1, 2):
                with np.load(Path(tmp) / f"{case}_{port}.npz") as stored:  # Windows cannot delete open files
                    columns.append(dict(stored))
            one, two = columns
            s = np.array([[one["s1"], two["s1"]], [one["s2"], two["s2"]]]).transpose(2, 0, 1)
            net = skrf.Network(f=FREQ, f_unit="hz", s=s, z0=50, name=case)
            net.comments = f" openEMS {version('openEMS')} FDTD, {board['label']}, {one['cells'].prod()} cells"
            net.write_touchstone(case, dir=str(a.out), skrf_comment=False)
            np.savez_compressed(a.out / f"{case}_ground_current.npz", freq_hz=MAP_FREQ,
                                **{k[4:]: one[k].astype(np.complex64 if "k" in k[4:] else np.float32)
                                   for k in ("map_x", "map_y", "map_kx", "map_ky")})
    index = a.out / "boards.json"
    known = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
    index.write_text(json.dumps({**known, **cases}, indent=2) + "\n", encoding="utf-8")
    print(f"Stored in {a.out}. Next: python examples/return_path/analyze.py --data {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
