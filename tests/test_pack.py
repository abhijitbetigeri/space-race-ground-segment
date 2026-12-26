"""Banks of a dug out mine are joined into few large assemblies: one join of a size first, the rest once it has kept, nothing lost, and an end at the first sign of trouble."""
import copy
import json
from pathlib import Path

import pytest

from company import mine as M, mining

RULE = {"sizes": [500, 2000]}


def bank(i, units=200, health=0.96, program="p1", stages=0):
    return {"assembly_id": f"b{i}", "label": f"mn-bank-f-{i}", "blueprint": M.blueprint_for("bank"), "unit_count": units, "health": health, "stages_expended": stages,
            "site_autonomy_program_id": program, "battery_kwh": 2550.0 * units, "policy": {"enabled": True}, "last_output_note": "nominal"}


class Site:
    """The server's join: units add up, health is weighted by units, the others vanish."""
    def __init__(self, rows, works=True, hurt=0.0, rule=RULE, lead=None):
        self.rule, self.lead, self.wait = rule, lead, False
        self.a, self.mem, self.tick, self.works, self.hurt, self.orders = {x["assembly_id"]: x for x in rows}, {}, 100, works, hurt, []

    def look(self):
        live = [{"a": a, "id": a["assembly_id"], "task": "bank", "bp": a["blueprint"], "units": a["unit_count"], "health": a["health"]} for a in copy.deepcopy(list(self.a.values()))]
        acts, _ = M._pack(self.rule, live, self.mem, self.tick, self.lead, self.wait)
        self.orders.append((self.tick, acts))
        for x in acts:
            assert x["kind"] == "consolidate_assemblies" and x["primary_assembly_id"] not in x["secondary_assembly_ids"] and x["secondary_assembly_ids"]
            if not self.works:
                continue
            p, rest = self.a[x["primary_assembly_id"]], [self.a.pop(i) for i in x["secondary_assembly_ids"]]
            assert all((r["blueprint"], r["stages_expended"], r["site_autonomy_program_id"]) == (p["blueprint"], p["stages_expended"], p["site_autonomy_program_id"]) for r in rest)
            n = sum(r["unit_count"] for r in [p, *rest])
            p["health"] = sum(r["health"] * r["unit_count"] for r in [p, *rest]) / n - self.hurt
            p["unit_count"] = n
        self.mem = json.loads(json.dumps(self.mem))          # as the ledger keeps it
        self.tick += 4
        for a in self.a.values():
            a["health"] -= 6e-5
        return acts

    def run(self, looks=400):
        for _ in range(looks):
            self.look()
        return self


@pytest.mark.parametrize("rows", [[bank(i, 200, 0.95 + i * 1e-4) for i in range(230)], [bank(i, 50 if i else 500, 0.735) for i in range(134)], [bank(i, 200 if i % 3 else 13, 0.9) for i in range(65)]], ids=["0119", "0167", "mixed"])
def test_nothing_is_lost_and_few_are_left(rows):
    units, worth = sum(x["unit_count"] for x in rows), sum(x["unit_count"] * x["health"] for x in rows)
    s = Site(copy.deepcopy(rows)).run()
    assert not s.mem["pack"].get("stopped") and s.mem["pack"]["passed"] == [500, 2000]
    assert sum(x["unit_count"] for x in s.a.values()) == units and max(x["unit_count"] for x in s.a.values()) <= 2000
    assert sum(x["unit_count"] * (x["health"] + 400 * 6e-5) for x in s.a.values()) == pytest.approx(worth)
    assert len(s.a) <= units / 2000 * 1.4 + 2, len(s.a)
    assert s.orders[-1][1] == [] and max(len(a) for _, a in s.orders) <= M.PACK_JOINS


def test_one_join_of_a_size_comes_first_and_is_watched():
    s = Site([bank(i) for i in range(230)])
    first = s.look()
    assert len(first) == 1
    while s.tick < 140:
        assert s.look() == []
    assert len(s.look()) == M.PACK_JOINS


def test_a_join_the_server_refuses_is_asked_for_once():
    s = Site([bank(i) for i in range(30)], works=False).run(40)
    assert sum(len(a) for _, a in s.orders) == 1 and "did not grow" in s.mem["pack"]["stopped"]


def test_one_that_wears_faster_ends_it():
    s = Site([bank(i) for i in range(30)], hurt=0.01).run(40)
    assert sum(len(a) for _, a in s.orders) == 1 and "wore faster" in s.mem["pack"]["stopped"]


def test_other_controllers_designs_and_flown_ones_are_left_alone():
    rows = [bank(0), bank(1), bank(2), bank(3), bank(4, program="old"), bank(5, stages=1), dict(bank(6), blueprint="mn_silo_v1")]
    s = Site(rows).run()
    assert {"b4", "b5", "b6"} <= set(s.a) and [s.a[i]["unit_count"] for i in ("b4", "b5", "b6")] == [200] * 3


def view(rows, tick, note="nominal"):
    return {"tick": tick, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": {}, "assemblies": [dict(x, last_output_note=note) for x in rows], "kits": [], "programs": {}, "refusals": []}


@pytest.mark.parametrize("over,joins", [({}, 1), ({"pack": None}, 0), ({"spent": False}, 0), ({"dark": True}, 0)])
def test_only_at_a_dug_out_mine_that_asks_for_it_and_in_contact(over, joins):
    gone = ["regolith", "metals", "silicon", "rare_earths", "pgms"] if over.get("spent", True) else []
    site = {"node": "site", "grades": {o: 1.0 for o in ("regolith", "metals", "silicon", "rare_earths", "pgms")}, "dark_ticks": 28, "direct": ["metals", "silicon", "pgms"], "spare": 0.0,
            "refit": {"groups": {}}, "pack": over.get("pack", RULE)}
    rows = [bank(i, program=M.program_for("bank")) for i in range(20)]
    batches, _ = M.plan(site, dict(view(rows, 100), in_contact=not over.get("dark")), {"gone": gone, "alloy": True})
    assert sum(a["kind"] == "consolidate_assemblies" for b, _ in batches for a in b) == joins


def test_repairs_during_the_trial_do_not_look_like_wear():
    s = Site([bank(i, health=0.90) for i in range(30)])
    s.look()
    for i, a in s.a.items():
        if a["unit_count"] == 200:
            a["health"] = 0.99
    s.run()
    assert not s.mem["pack"].get("stopped") and s.mem["pack"]["passed"] == [500, 2000]


def test_more_machines_than_were_joined_end_it():
    s = Site([bank(i) for i in range(30)])
    s.look()
    next(a for a in s.a.values() if a["unit_count"] > 200)["unit_count"] += 50
    s.run(40)
    assert sum(len(a) for _, a in s.orders) == 1 and "more machines" in s.mem["pack"]["stopped"]


def test_a_joined_one_that_vanishes_ends_it():
    s = Site([bank(i) for i in range(30)])
    s.look()
    s.a = {i: a for i, a in s.a.items() if a["unit_count"] == 200}
    s.run(40)
    assert sum(len(a) for _, a in s.orders) == 1 and "gone" in s.mem["pack"]["stopped"]


@pytest.mark.parametrize("lead,joins", [(None, 0), ({}, 0), ({"passed": [500]}, 0), ({"passed": [500, 2000], "stopped": "x"}, 0), ({"passed": [500, 2000]}, 1)])
def test_the_richer_mines_wait_for_the_poorest_to_pass(lead, joins):
    s = Site([bank(i) for i in range(30)], rule={"sizes": [2000], "after": "site:x"}, lead=lead)
    assert len(s.look()) == joins


def test_no_order_while_a_ship_is_about_to_leave_and_it_goes_on_afterwards():
    s = Site([bank(i) for i in range(230)])
    s.wait = True
    assert not any(s.look() for _ in range(20))
    s.wait = False
    assert len(s.look()) == 1


@pytest.mark.parametrize("e,want", [({"window": [6, 1029, 1]}, True), ({"window": [6, 1030, 1]}, False), ({"window": [6, 995, 1]}, True), ({"window": [6, 1010, 1], "sent": 1}, False), ({"window": None}, False), ({}, False)])
def test_what_about_to_leave_means(e, want):
    assert mining.leaving([e], 1000) is want


def test_only_old_mines_are_packed_and_never_the_one_that_is_laid_up():
    cfg = json.loads((Path(M.__file__).parent / "config.json").read_text())
    got = {x["body"]: x["mine"]["pack"] for x in cfg["expeditions"] if (x.get("mine") or {}).get("pack")}
    assert set(got) == {"ast_c_0167", "ast_m_0119", "ast_s_0034", "ast_m_0155"} and "after" not in got["ast_c_0167"]
    assert all(r == {"sizes": [2000], "after": "site:ast_c_0167:0.0:0.0"} for b, r in got.items() if b != "ast_c_0167")


class Ledger(dict):
    def set(self, k, x):
        self[k] = json.loads(json.dumps(x))

    def note(self, *a):
        return True


def test_one_mine_a_round_and_the_lead_is_read_from_the_ledger(monkeypatch):
    from types import SimpleNamespace as NS
    sent = []
    lead = {"node": "site:ast_c_0167:0.0:0.0", "pack": RULE}
    others = [{"node": f"site:{b}:0.0:0.0", "pack": {"sizes": [2000], "after": lead["node"]}} for b in ("ast_m_0119", "ast_s_0034")]
    led = Ledger({f"mine:{lead['node']}:memory": {"pack": {"passed": [500, 2000]}}})
    d = NS(clock=lambda: 0.0, send=lambda **k: sent.append(k) or NS(refusals=lambda: []))
    p = mining.MiningPlanner(led, d, lambda *a, **k: None)
    monkeypatch.setattr(mining.mine, "plan", lambda site, view, mem: (seen.append((site["node"], view["pack_wait"], view["pack_lead"])) or ([] if view["pack_wait"] else [([{"kind": "consolidate_assemblies"}], "x")]), {}))
    monkeypatch.setattr(p, "_watch", lambda *a: None)
    seen = []
    v = NS(tick=500, blueprints={}, assemblies=[], kits=[], nodes={}, inventories={}, site_sw={}, in_contact=lambda n: True)
    for x in others:
        p._site(v, x)
    assert [s[1] for s in seen] == [False, True] and all(s[2] == {"passed": [500, 2000]} for s in seen) and len(sent) == 1


def test_the_lead_is_asked_only_when_no_ship_is_about_to_leave():
    from types import SimpleNamespace as NS
    views = []
    led = Ledger(expeditions=[{"name": "methane-9", "window": [6.0, 510, 3000]}])
    p = mining.MiningPlanner(led, NS(clock=lambda: 0.0, send=None), lambda *a, **k: None)
    keep, mining.mine.plan = mining.mine.plan, lambda site, view, mem: (views.append(view["pack_wait"]) or [], {})
    p._watch = lambda *a: None
    try:
        for tick in (500, 560):
            p._site(NS(tick=tick, blueprints={}, assemblies=[], kits=[], nodes={}, inventories={}, site_sw={}, in_contact=lambda n: True), {"node": "site:ast_c_0167:0.0:0.0", "pack": RULE})
    finally:
        mining.mine.plan = keep
    assert views == [True, False]


def test_an_end_stays_an_end():
    s = Site([bank(i) for i in range(30)])
    s.mem = {"pack": {"stopped": "b0 is gone after a join", "passed": [500, 2000], "tick": 1}}
    assert not any(s.look() for _ in range(40))


def test_one_that_vanishes_while_it_is_watched_ends_it():
    s = Site([bank(i) for i in range(30)])
    s.look(), s.look()                                       # joined, and seen to be joined
    assert not s.mem["pack"].get("sent") and s.mem["pack"]["trial"]
    del s.a[s.mem["pack"]["trial"]["id"]]
    s.run(40)
    assert sum(len(a) for _, a in s.orders) == 1 and "gone" in s.mem["pack"]["stopped"]


def test_one_that_vanishes_after_the_trial_ends_it_too():
    s = Site([bank(i) for i in range(230)])
    while len(s.orders) < 3 or len(s.orders[-1][1]) < 2:
        s.look()
    del s.a[s.mem["pack"]["sent"][0][0]]
    n = sum(len(a) for _, a in s.orders)
    s.run(40)
    assert sum(len(a) for _, a in s.orders) == n and "gone" in s.mem["pack"]["stopped"]
