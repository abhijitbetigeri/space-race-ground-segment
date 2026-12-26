"""Can the idle machines of a mine make fuel? The two smallest of ast_c_0081 are lent to a trial, everything else of the mine stays as it is."""
import copy
import json
from pathlib import Path

import pytest

from company import mine as P, mining, trials as T
from tests.test_trials import ALL, World

Q = ALL["fuel_test"]
NODE, DRILL, STACK, BIG = f"site:{Q['body']}:0:0", Q["drill"], Q["stack"], "mn-smelt-f-33"
SITE = next(e["mine"] for e in json.loads((Path(T.__file__).parent / "config.json").read_text())["expeditions"] if e.get("body") == Q["body"] and e.get("mine"))
OWN = {DRILL: "mine_metal_v5", STACK: "mine_smelt_v14", BIG: "mine_smelt_v14"}


class Mine(World):
    """The planner binds what plan() says each tick; the machines make fuel; a smelter on its own program throws all oxygen out."""
    planner, makes = True, True

    def happen(self):
        for key, (state, acts) in list(self.sent.items()):
            for a in acts if state == "done" and key not in self.seen else ():
                if a["kind"] == "bind_site_autonomy":
                    self.asm(a["assembly_id"])["site_autonomy_program_id"] = a["program_id"]
                else:
                    self.asm(a["assembly_id"])["policy"] = {k: x for k, x in a.items() if k not in ("kind", "assembly_id")}
            self.seen.add(key)
        if self.planner:
            for a in plan(self):
                self.asm(a["assembly_id"])["site_autonomy_program_id"] = a["program_id"]
        run = lambda x, k, y: self.asm(x) is not None and self.asm(x)["site_autonomy_program_id"] == Q["keeper"] and (self.asm(x).get("policy") or {}).get(k) == y
        inv = self.inv[NODE]
        if run(DRILL, "extract_target", "water_ice"):
            inv["water_ice"] = inv.get("water_ice", 0.0) + 4.0
        if run(STACK, "recipe", "electrolyze_ice") and inv.get("water_ice", 0.0) >= 3.6 and self.makes:
            inv.update(water_ice=inv["water_ice"] - 3.6, lh2=inv.get("lh2", 0.0) + .4, lox=inv.get("lox", 0.0) + 3.2)
        if any((self.asm(x) or {}).get("site_autonomy_program_id") == "mine_smelt_v14" for x in (STACK, BIG)):
            inv["lox"] = 0.0

    def run(self, ticks, each=lambda w: None):
        return super().run(ticks, lambda w: (w.happen(), each(w)))


def plan(w, on=None):
    site = dict(SITE, node=NODE)
    if Q["body"] in T.oxygen_kept(w.cfg, w):
        site.update(keep_oxygen=True, lent=T.lent(w.cfg, w).get(Q["body"], []))
    machines = [dict(a, health=1.0, in_transit=False) for a in w.assemblies if a["node_id"] == NODE]
    view = {"tick": w.tick, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": {"structural_parts": 6_000.0, "avionics": 13_000.0},
            "assemblies": machines, "kits": [], "programs": {n: n for n in P.PROGRAMS}, "refusals": [], "designs": list(P.BLUEPRINTS)}
    return [a for acts, _ in P.plan(site, view, {})[0] for a in acts if a["kind"] == "bind_site_autonomy"]


def world(tick=171_360, **say):
    w = Mine({"body": "x", "fuel_test": copy.deepcopy(Q)}, say)
    w.tick, w.seen, w.inv[NODE], w.site_sw = tick, set(), {}, {Q["keeper"]: {"id": Q["keeper"]}} | {n: {"id": n} for n in P.PROGRAMS}
    w.assemblies = [{"assembly_id": x, "label": x, "node_id": NODE, "unit_count": n, "health": 1.0, "blueprint": b, "site_autonomy_program_id": OWN[x], "policy": {"enabled": True}, "hardware": {},
                     "last_output_note": "hibernating"} for x, n, b in ((DRILL, 1, "mn_miner_sun_s_v1"), (STACK, 1, "mn_refinery_sun_s_v1"), (BIG, 2319, "mn_refinery_sun_v1"))]
    return w


state = lambda w: w.get("trial:fuel_test") or {"phase": "start"}
bound = lambda w, x: w.asm(x)["site_autonomy_program_id"]


def test_it_works_and_the_planner_takes_its_machines_back():
    w = world()
    w.happen()
    own = {x: bound(w, x) for x in OWN}
    w.run(40)
    st = state(w)
    assert st["phase"] == "done" and st["verdict"].startswith("works") and len(w.sent) == 1
    assert {x: bound(w, x) for x in OWN} == own and T.oxygen_kept(w.cfg, w) == set() and T.lent(w.cfg, w) == {}
    assert {a["assembly_id"] for _, acts in w.sent.values() for a in acts} == {DRILL, STACK}
    assert len(w.run(100).sent) == 1


def test_the_planner_leaves_only_the_two_alone():
    w = world()
    w.run(8)
    assert state(w)["phase"] == "run" and bound(w, DRILL) == bound(w, STACK) == Q["keeper"] and bound(w, BIG) == "mine_refine_v14" and not plan(w)
    w.asm(BIG)["site_autonomy_program_id"] = "x"
    assert [a["assembly_id"] for a in plan(w)] == [BIG]


def test_nothing_before_its_tick_and_no_mine_is_lent_from():
    w = world(tick=Q["from_tick"] - 30).run(29)
    assert not w.sent and T.lent(w.cfg, w) == {} and T.oxygen_kept(w.cfg, w) == set()


def test_failures_are_named():
    w = world()
    w.planner = False                                          # the smelters never rest
    st = state(w.run(90))
    assert not w.sent and "still throws oxygen out" in st["verdict"]
    w = world()
    w.makes = False
    assert state(w.run(40))["verdict"].startswith("does not work: 0.000")
    w = world(set_policy="failed").run(40)
    assert "refused" in state(w)["verdict"] and len(w.sent) == 1 and T.lent(w.cfg, w) == {}
    w = world()
    w.assemblies.pop(0)
    assert "missing" in state(w.run(5))["verdict"] and not w.sent


def row(n, h, o, a=Q["keeper"], b=Q["keeper"]):
    return [n, h, o, 5.0, a, b, "", "", 0.0]


def test_the_limits_of_the_verdict():
    v = lambda *r: T.fuel_verdict(list(r), Q["keeper"])
    assert v(row(0, 0, 0), row(4, .4, 3.2), row(8, .8, 6.4)).startswith("works")
    assert "oxygen is lost" in v(row(0, 0, 0), row(4, .4, 3.2), row(8, .8, 3.9))
    assert "did not keep" in v(row(0, 0, 0), row(4, .4, 3.2, b="mine_smelt_v14"), row(8, .8, 6.4)) and v(row(0, 0, 0)).startswith("not shown")


def test_only_this_mine_is_told(monkeypatch):
    seen, m = {}, mining.MiningPlanner.__new__(mining.MiningPlanner)
    led = {"expeditions": [{"name": n, "site": f"site:{b}:0:0"} for n, b in (("a", Q["body"]), ("b", "ast_c_0038"))], "trial:fuel_test": {"phase": "run"}}
    m.l, m.d = type("L", (), {"get": lambda self, k, d=None: led.get(k, d)})(), None
    monkeypatch.setattr(mining, "send_all", lambda d, orders: [])
    monkeypatch.setattr(m, "setup", lambda v: None, raising=False)
    monkeypatch.setattr(m, "_orders", lambda v, site: seen.update({site["node"]: (site.get("keep_oxygen"), site.get("lent"))}), raising=False)
    m.step(type("V", (), {"cfg": {"trials": {"fuel_test": Q}, "expeditions": [{"name": n, "mine": {"grades": {"metals": 1.0}}} for n in "ab"]}, "nodes": {}, "intel": {}})())
    assert seen == {NODE: (True, [DRILL, STACK]), "site:ast_c_0038:0:0": (None, None)}
