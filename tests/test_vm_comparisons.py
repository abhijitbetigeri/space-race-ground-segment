"""The VM on board seems to read `a <= n < b` as `(a <= n) < b`, which is nearly always true: seen on the stand at tick 169,577, where a cooler
that should have been off ran for 72 ticks. The published grammar lists single comparisons only and lint_vm lets a chain pass."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company import mine  # noqa: E402

SOURCES = {p.name: p.read_text() for p in sorted((ROOT / "flight_sw").glob("*.py"))} | {f"mine.PROGRAMS[{k}]": x for k, x in mine.PROGRAMS.items()}


def chains(source):
    return [(n.lineno, ast.unparse(n)) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Compare) and len(n.ops) > 1]


def test_the_search_finds_one():
    assert chains("def f(n):\n    return 24 <= n < 48") == [(2, "24 <= n < 48")] and not chains("a = n >= 24 and n < 48")
    assert len(SOURCES) > 30


@pytest.mark.parametrize("name", SOURCES)
def test_no_program_on_board_chains_comparisons(name):
    assert chains(SOURCES[name]) == []
