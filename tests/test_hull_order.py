"""The hull of a landed ship feeds the first machines of a light mine: mx-38 brings 18 t of parts and stands still without it. Its order is repeated."""
from types import SimpleNamespace as NS

import pytest

from company.expedition import ExpeditionPlanner

SITE = "site:ast_s_0234:0.0:0.0"


class Ground:
    """A landed ship. `answers`: what becomes of each order to take it apart, the last one again and again."""

    def __init__(self, answers, contact=lambda t: True, machines=lambda t: 3):
        self.p = object.__new__(ExpeditionPlanner)
        self.p.l, self.p.d, self.p.log = NS(note=lambda *a: True), NS(send=self.send), lambda *a, **k: None
        self.p.name, self.p._save = "expedition", lambda e: None
        self.e = {"id": "f-1", "since": 161_640, "name": "methane-38", "tries": {}}
        self.answers, self.contact, self.machines, self.asked, self.ship, self.tick = answers, contact, machines, [], {"id": "asm-1", "assembly_id": "asm-1", "node_id": SITE}, 0

    def send(self, key, **k):
        assert key not in [x[1] for x in self.asked] or self.asked[-1][2] == "unresolved"      # a new key only after a definite answer
        a = self.answers[min(len(self.asked), len(self.answers) - 1)]
        self.asked.append((self.tick, key, a))
        if a in ("done", "lost receipt"):
            self.ship = None
        return NS(state="failed" if a in ("refused", "lost receipt") else a, reason="")

    def run(self, ticks=200, step=2):
        for self.tick in range(0, ticks, step):
            v = NS(tick=self.tick, kit=lambda n: None, asm=lambda n: None, in_contact=lambda n: self.contact(self.tick),
                   assemblies=[{"label": f"mn-ore-s-{i}", "node_id": SITE} for i in range(self.machines(self.tick))])
            self.p._landed(v, self.e, {"dest": SITE}, self.ship)
            if self.e.get("done"):
                break
        return self


def test_one_order_when_all_is_well():
    g = Ground(["done"]).run()
    assert g.ship is None and g.e["done"] and len(g.asked) == 1


def test_it_does_not_wait_for_ever_for_three_machines():
    g = Ground(["done"], machines=lambda t: 1).run()
    assert g.ship is None and g.asked[0][0] <= 16


@pytest.mark.parametrize("answers", [["refused"] * 3 + ["done"], ["refused"] * 7 + ["done"], ["unresolved"] * 9 + ["done"], ["lost receipt"]])
def test_the_order_is_repeated_until_the_hull_is_gone(answers):
    g = Ground(answers).run()
    assert g.ship is None and g.e["done"]


def test_out_of_contact_costs_no_attempt():
    g = Ground(["done"], contact=lambda t: t > 60).run()
    assert g.ship is None and len(g.asked) == 1


def test_a_hull_that_can_never_be_taken_apart_does_not_hold_the_next_ship_for_long():
    g = Ground(["refused"]).run(400)
    assert g.e["done"] and g.tick < 100 and len(g.asked) == 12
