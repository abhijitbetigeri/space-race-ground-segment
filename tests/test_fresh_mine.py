"""A mine that has just landed is looked at between all other orders, also while it waits for its first avionics. ast_s_0234 was left alone from
30 to 96 ticks after its landing on 25 December and had 11 machines at +144 where the simulator has 58 with an order every 5 ticks."""
import pytest

from company.mining import FRESH, YOUNG
from tests.test_tend import FIX, GROW, World, round_with_orders


def land(w, node="s0", ago=0):
    w.l.set("expeditions", [dict({"name": s, "site": s}, **({"down": 1000 - ago} if s == node else {})) for s in w.sites])


def gap(ticks):
    return max(b - a for a, b in zip(ticks, ticks[1:]))


@pytest.mark.parametrize("other", [GROW, None])
def test_a_landed_mine_with_nothing_to_build_keeps_its_looks(tmp_path, monkeypatch, other):
    w = World(tmp_path, monkeypatch, units=(3, 100, 100), acts=(None, other, FIX))
    land(w)
    for _ in range(5):
        round_with_orders(w, 14)
    assert gap(w.looks("s0")) <= 5


def test_the_other_growing_mine_still_gets_its_turn(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, units=(3, 100, 100), acts=(GROW, GROW, FIX))
    land(w)
    for _ in range(4):
        round_with_orders(w, 14)
    assert gap(w.looks("s0")) <= 6 and gap(w.looks("s1")) <= 20


@pytest.mark.parametrize("units,ago", [(3, FRESH), (YOUNG, 0)])
def test_an_old_or_a_large_one_is_not_fresh(tmp_path, monkeypatch, units, ago):
    w = World(tmp_path, monkeypatch, units=(units, 100, 100), acts=(None,) * 3)
    land(w, ago=ago)
    w.p.step(w.look())
    w.s += 60
    w.p.tend(lambda: pytest.fail("not even a look"))
