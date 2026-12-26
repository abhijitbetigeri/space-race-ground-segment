"""An approval rests on a complete test run: a failure, a missing half or a cut-off run never counts as passed."""
import pytest

from tools.auto_approve import read_suite

GOOD = "1258 passed, 7 subtests passed in 84.50s\nJob 1 completed\nLOCAL 69 passed in 22.21s\nTREE " + "a" * 40


def test_a_complete_run_passes():
    assert read_suite(0, GOOD) == (True, "1327 tests passed, 0 failures")


@pytest.mark.parametrize("code,text", [
    (1, GOOD), (0, ""), (0, GOOD.replace("1258 passed", "1 failed, 1257 passed")), (0, GOOD.replace("LOCAL 69 passed", "LOCAL 1 failed, 68 passed")),
    (0, GOOD.replace("LOCAL 69 passed in 22.21s", "LOCAL ")), (0, GOOD.replace("1258 passed, 7 subtests passed in 84.50s\n", "")), (0, GOOD.rsplit("\n", 1)[0]),
    (0, GOOD.replace("1258", "12")), (0, GOOD.replace("\nTREE", "\nFAILED tests/x.py::y\nTREE")), (0, GOOD.replace("1258 passed", "1258 passed, 2 errors"))])
def test_anything_else_fails(code, text):
    assert not read_suite(code, text)[0]
