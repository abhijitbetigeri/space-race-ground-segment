"""ast_m_0119 is behind the Sun from about tick 181,240 to 181,380, so its last repairs before the count at 181,440 come before that."""
import copy

from company import longevity as L, mine as P
from tests.test_company import CFG
from tests.test_recast import END, Yard

MINES = {x["name"]: x["mine"] for x in CFG["expeditions"] if x.get("mine")}


def test_only_this_mine_closes_early():
    assert {n: m["preserve"]["closing"] for n, m in MINES.items() if (m.get("preserve") or {}).get("closing")} == {"ast-mine-4": 280}


def test_from_when_every_machine_is_brought_up():
    assert [L.due_below(0.94, END - k, END, 280) for k in (281, 280, 100, 0, -1)] == [0.94, 0.99, 0.99, 0.99, 0.94]
    assert [L.due_below(0.94, END - k, END) for k in (101, 100, 0)] == [0.94, 0.99, 0.99]
    assert L.due_below(0.94, END - 50, END, 10) == 0.99 and L.due_below(0.94, 5, None, 280) == 0.94      # never later than the others


def worn(tick):
    m = Yard("ast_m_0119", sizes={"alloy": [400, 400]}, banks=(4, 1000, 0.96), health=0.96, tick=tick, last=False,
             stock={"avionics": 5000.0, "pgms": 100_000.0, "refined_rare": 5000.0, "silicon": 1000.0, "structural_parts": 6000.0})
    m.look()
    return m


def test_the_mine_is_mended_before_the_gap_and_not_long_before():
    health = lambda m: min(a["health"] for a in m.asm.values())
    assert health(worn(END - 300)) < 0.97 and health(worn(END - 260)) > 0.99
