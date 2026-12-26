"""A growing mine is served between the orders of other planners. On 24 December ast_m_0007 got a look every 60 to 80 s while six tankers were
being launched, although its parts would have paid for more machines on every one of them."""
from types import SimpleNamespace

import pytest

from company import mine
from company.ledger import Ledger
from company.mining import REST_S, STILL, YOUNG, MiningPlanner
from company.planners import FlightPlanner

GROW, FIX = {"kind": "build_assembly", "label": "mn-ore-f-1"}, {"kind": "repair_assembly", "assembly_id": "a"}


class World:
    """Three landed mines; every order costs `order` seconds, a tick is five."""

    def __init__(self, tmp_path, monkeypatch, units=(100, 100, 100), acts=(GROW, GROW, FIX)):
        self.s, self.sent, self.seen, self.sites = 0.0, [], [], ["s0", "s1", "s2"]
        self.units, self.acts = dict(zip(self.sites, units)), dict(zip(self.sites, acts))
        self.l = Ledger(tmp_path / "l.db")
        self.l.set("expeditions", [{"name": s, "site": s} for s in self.sites])
        self.p = MiningPlanner(self.l, SimpleNamespace(send=self.send, clock=lambda: self.s), lambda *a, **k: None)
        self.p.setup = lambda v: None
        self.p._watch = lambda *a: None
        monkeypatch.setattr(mine, "plan", self.plan)

    def plan(self, site, view, memory):
        self.seen.append((site["node"], view["tick"]))
        return [([dict(self.acts[site["node"]])], "work")] if self.acts[site["node"]] else [], {}

    def send(self, key, tick, **k):
        assert key not in [x[0] for x in self.sent], "one key, two orders"
        self.s += 6.0
        self.sent.append((key, tick))
        return SimpleNamespace(refusals=lambda: [], state="done")

    def look(self):
        t = 1000 + int(self.s // 5)
        return SimpleNamespace(tick=t, cfg={"expeditions": [{"name": s, "mine": {"grades": {"metals": 1.0}}} for s in self.sites]}, nodes={}, intel={}, blueprints={}, kits=[], site_sw={},
                               assemblies=[{"node_id": s, "label": "mn-ore-f-1", "unit_count": n} for s, n in self.units.items()], inventories={}, in_contact=lambda node: True)

    def looks(self, node):
        return [t for n, t in self.seen if n == node]


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def round_with_orders(w, n, tend=True):
    """The mines first, then `n` orders of other planners, as while tankers are launched."""
    w.p.step(w.look())
    for _ in range(n):
        w.s += 6.0
        if tend:
            w.p.tend(w.look)


def test_growing_mines_take_turns_between_other_orders(w):
    round_with_orders(w, 14)
    a, b = w.looks("s0"), w.looks("s1")
    assert len(a) >= 3 and abs(len(a) - len(b)) <= 1 and max(y - x for x, y in zip(a, a[1:])) <= 12
    assert len(w.looks("s2")) == 1                                         # nothing to build there: its repairs keep to the normal round
    old = len(w.sent)
    round_with_orders(w, 14, tend=False)
    assert len(w.sent) == old + 3


@pytest.mark.parametrize("orders", [8, 12, 16])
def test_three_growing_mines_never_wait_long(tmp_path, monkeypatch, orders):
    w = World(tmp_path, monkeypatch, acts=(GROW,) * 3)                     # with 12 ticks instead of 24 in STILL the third was dropped and waited 30
    for _ in range(4):
        round_with_orders(w, orders)
    for s in w.sites:
        at = w.looks(s)
        assert max(y - x for x, y in zip(at, at[1:])) <= 16, (s, at)


def test_other_orders_get_at_least_half_of_the_time(w):
    w.p.step(w.look())
    start, sent, other = w.s, len(w.sent), 0
    while w.s < start + 600:
        w.s += 6.0
        other += 6.0
        w.p.tend(w.look)
    assert len(w.sent) - sent >= 20 and other >= 0.5 * (w.s - start)


def test_the_older_view_of_the_round_is_not_used_after_a_newer_look(w):
    old = w.look()
    w.p.step(old)
    w.s += 60
    w.p.tend(w.look)
    n = len(w.seen)
    w.p.step(old)
    assert len(w.seen) == n                                                # it would build the same machines twice
    w.s += 5
    w.p.step(w.look())
    assert len(w.seen) == n + 3


def test_it_rests_between_two_looks_and_while_an_order_is_open(w, monkeypatch):
    round_with_orders(w, 0)
    w.s += 20
    w.p.tend(w.look)
    n = len(w.seen)
    w.s += REST_S - 1
    w.p.tend(w.look)
    assert len(w.seen) == n
    w.s += 10
    monkeypatch.setattr(w.l, "unresolved", lambda: ["x"])
    w.p.tend(w.look)
    assert len(w.seen) == n


@pytest.mark.parametrize("units,acts", [((YOUNG,) * 3, (GROW,) * 3), ((100,) * 3, (FIX,) * 3), ((100,) * 3, (None,) * 3)])
def test_large_or_idle_mines_cost_nothing(tmp_path, monkeypatch, units, acts):
    w = World(tmp_path, monkeypatch, units, acts)
    w.p.step(w.look())
    w.s += 60
    w.p.tend(lambda: pytest.fail("not even a look"))


def test_a_mine_that_stopped_growing_is_dropped(w):
    w.p.step(w.look())
    w.acts = dict.fromkeys(w.sites)
    w.s += 5 * (STILL + 1)
    w.p.tend(w.look)
    assert len(w.seen) == 3
    w.p.step(w.look())
    assert not w.l.get("mine:young")


def test_the_flight_planner_gives_way_after_every_lift(tmp_path):
    f = FlightPlanner(Ledger(tmp_path / "f.db"), None, None, None)
    did = []
    f.flights, f._one, f.between = lambda: [{"name": "a"}, {"name": "b"}], lambda v, x: did.append(x["name"]), lambda: did.append("-")
    f.step(None)
    f.start(None, {"a"})
    assert did == ["a", "-", "b", "-", "b", "-"]
