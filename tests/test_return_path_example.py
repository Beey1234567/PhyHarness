"""The published return-path numbers must follow from the stored simulation files."""

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("skrf")

from examples.check_board import build_board
from examples.return_path.analyze import (
    bit_stream, current_at_high_frequency, load_boards, main, results_table, share_near_trace, solve_dc,
)
from examples.return_path.simulate import CASES

ROOT = Path(__file__).resolve().parents[1]
BOARDS = {b.name: b for b in load_boards()}


def test_stored_boards_match_the_simulation_cases():
    assert {n: {"label": b.label, "slot_mm": b.slot_mm, "bridge_y": b.bridge_y} for n, b in BOARDS.items()} == CASES


@pytest.mark.parametrize("folder", [".", "examples/return_path"])
@pytest.mark.parametrize("name", ["README.md", "README.zh-CN.md"])
def test_documents_show_the_computed_table(folder, name):
    assert results_table(list(BOARDS.values())) in (ROOT / folder / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", BOARDS)
def test_stored_s_parameters_are_physical(name):
    s = BOARDS[name].net.s
    assert np.linalg.svd(s, compute_uv=False).max() <= 1.001  # same passivity limit as the post-solver hook
    assert np.abs(s[:, 0, 1] - s[:, 1, 0]).max() < 1e-3


@pytest.mark.parametrize("name", ["README.md", "README.zh-CN.md"])
def test_trust_checks_in_the_tutorial_run(name, monkeypatch, capsys):
    page = (ROOT / "examples/return_path" / name).read_text(encoding="utf-8")
    code = page.split("```python\n")[1].split("```")[0]
    assert "my_run/my_board.s2p" in code
    monkeypatch.chdir(ROOT)
    for board in BOARDS:
        exec(code.replace("my_run/my_board.s2p", f"examples/return_path/data/{board}.s2p"), {})
        gain, difference, missing = (float(line.split(": ")[1].split()[0]) for line in capsys.readouterr().out.splitlines())
        assert gain <= 1.001 and difference <= 0.001 and 0 <= missing < 1


def test_numbers_quoted_in_the_tutorial():
    solid = BOARDS["solid"]
    _, *dc = solve_dc(solid.geometry)
    assert round(share_near_trace(*dc)) == 17
    assert round(share_near_trace(*current_at_high_frequency(solid))) == 87
    assert round(-np.degrees(np.angle(solid.s(5.5)[1]))) == 168
    assert [round(v) for v in BOARDS["slot"].power_split(5.5)] == [9, 62, 29]
    assert BOARDS["bridge_far"].power_split(2.45)[0] < BOARDS["slot"].power_split(2.45)[0]


def test_dc_solver():
    assert solve_dc(build_board(2.0))[0] == float("inf")
    ohm, x, y, k = solve_dc(build_board(0.0))
    coarse = solve_dc(build_board(0.0), cell=0.2)[0]
    assert ohm > 0 and abs(coarse / ohm - 1) < 0.35  # the contact size limits how closely the grids agree
    assert 0.95 < k[len(x) // 2].sum() * (y[1] - y[0]) * 1e-3 < 1.15  # 1 A crosses every section


def test_bit_stream_needs_an_unbroken_ground():
    peak = {n: bit_stream(b.net)[2].max() for n, b in BOARDS.items()}
    assert peak["solid"] > 0.95 and peak["bridge_near"] > 0.95 and peak["slot"] < 0.5


def test_report_is_self_contained(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    monkeypatch.setattr("sys.argv", ["analyze.py", "--out", str(tmp_path)])
    assert main() == 0
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert page.count("data:image/png;base64,") == 2 and all(b.label in page for b in BOARDS.values())
