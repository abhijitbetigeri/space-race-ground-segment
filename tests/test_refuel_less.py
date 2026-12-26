"""Tick 161,888: a tanker had brought 9.8 t of methane, mx-9 asked for 10.44 t, was refused, and 25 ticks later the stations had burnt it all. Now it asks again at once."""
from types import SimpleNamespace as NS

import pytest

from company.expedition import ExpeditionPlanner


class Depot:
    def __init__(self, burn=0.1, settled=True, **stock):
        self.stock, self.burn, self.asked, self.got, self.settled = stock, burn, [], {}, settled
        self.p = object.__new__(ExpeditionPlanner)
        self.p.l, self.p.log, self.p._save, self.p._send = NS(note=lambda *a: True), lambda *a, **k: None, lambda e: None, self.send

    def send(self, v, e, step, actions, reason, verified=None):
        load = {k[:-7]: q for k, q in actions[0].items() if k.endswith("_tonnes")}
        self.asked.append(load)
        if not self.settled:
            return NS(state="unresolved", summaries=lambda: [])
        self.stock = {c: max(0.0, q - self.burn) for c, q in self.stock.items()}
        for c, q in load.items():
            if q > self.stock[c]:
                have = self.stock[c]
                return NS(state="failed", summaries=lambda: [f"insufficient {c} at 'leo_freeflyer': need {q:.2f}t, have {have:.2f}t"])
        for c, q in load.items():
            self.stock[c] -= q
            self.got[c] = self.got.get(c, 0.0) + q
        return NS(state="done", summaries=lambda: ["refueled"])

    def fill(self, **load):
        plan = NS(short={}, reserve={}, state="load", load=load, departure_t=400.0)
        self.p._fuelled(NS(tick=161_888, in_contact=lambda n: True), {"name": "methane-9", "tries": {}}, {"id": "a", "assembly_id": "a", "node_id": "leo_freeflyer"}, plan, [6.1, 161_910, 4300])
        return self


def test_enough_there_is_one_order():
    d = Depot(lox=60.0, lch4=15.0).fill(lox=37.3, lch4=10.44)
    assert len(d.asked) == 1 and d.got == {"lox": 37.3, "lch4": 10.44}


@pytest.mark.parametrize("burn", [0.0, 0.1, 0.35])
def test_a_little_less_goes_aboard_at_once(burn):
    d = Depot(burn, lox=40.0, lch4=9.9).fill(lox=37.3, lch4=10.44)
    assert len(d.asked) == 2 and d.got["lox"] == 37.3 and 8.5 < d.got["lch4"] < 9.9


def test_both_fuels_may_be_short():
    d = Depot(0.1, lox=30.0, lch4=9.9).fill(lox=37.3, lch4=10.44)
    assert d.got["lox"] > 28.0 and d.got["lch4"] > 8.5 and len(d.asked) <= 4


def test_an_empty_tank_and_an_open_order_end_it():
    assert len(Depot(0.1, lox=40.0, lch4=0.0).fill(lox=37.3, lch4=10.44).asked) <= 2
    d = Depot(settled=False, lox=40.0, lch4=9.0).fill(lox=37.3, lch4=10.44)
    assert len(d.asked) == 1 and not d.got
