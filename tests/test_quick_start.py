"""The board example: a broken ground fails, and only a repair under the trace passes."""

import pytest

from examples.check_board import main


@pytest.mark.parametrize(
    ("args", "exit_code"),
    [([], 1), (["--slot-mm", "0"], 0), (["--bridge-y", "15"], 1), (["--bridge-y", "5"], 0)],
)
def test_check_result_and_exit_code(args, exit_code, capsys):
    assert main(args) == exit_code
    output = capsys.readouterr().out
    assert output.startswith("FAIL\n" if exit_code else "PASS\n")
    assert ("SPLIT_PLANE_CROSS" in output) == bool(exit_code)


@pytest.mark.parametrize("bad", [["--slot-mm", "-1"], ["--slot-mm", "11"], ["--bridge-y", "20"]])
def test_values_outside_the_board_are_rejected(bad):
    with pytest.raises(SystemExit):
        main(bad)
