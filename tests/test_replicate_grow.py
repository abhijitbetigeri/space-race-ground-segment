"""One factory may grow: one order on, one order off, nothing after that; the reading was fixed beforehand and the mine keeps its hands off."""
import copy
import types

import pytest

from company import mine as P, mining as M, trials as T
from tests.test_trials import ALL, R, World

Q = dict({k: x for k, x in ALL["replicate_grow"].items() if k != "off"})
NODE, FAR = f"site:{Q['body']}:0:0", "site:ast_c_9999:0:0"
BP = {"mn_factory_sun_s_v1": "bp-s", "mn_factory_sun_v1": "bp-f", Q["carrier"]: "bp-ship"}


class Answer(R):
    def __init__(self, state, tick, said):
        super().__init__(state)
        self.receipts, self.said = [{"tick": tick, "summary": x} for x in said], said

    def summaries(self):
        return self.said


class Game(World):
    """A server of which each habit can be set: `every` ticks a unit more, a foundry with each configure order, a carrier at the target."""
    every, foundry, target, carrier, flies, again = 0, True, 4, False, False, False

    def send(self, *, key, actions, **k):
        fresh = key not in self.sent or self.sent[key][0] == "unresolved"
        r = super().send(key=key, actions=actions, **k)
        if fresh and r.ok:
            for a in actions:
                if a["kind"] == "configure_von_neumann":
                    self.on = a["enabled"]
                    if self.foundry:
                        self.found()
                if a["kind"] == "scrap_assembly":
                    self.assemblies = [x for x in self.assemblies if x["assembly_id"] != a["assembly_id"]]
        return Answer(r.state, self.tick + 2, [f"configured Von Neumann mode={str(a.get('enabled')).lower()}" if a["kind"] == "configure_von_neumann" and r.ok else r.state for a in actions])

    def found(self):
        self.n = getattr(self, "n", 0) + 1
        self.assemblies.append({"assembly_id": f"vn{self.n}", "label": "VN-Foundry-" + NODE, "node_id": NODE, "unit_count": 4, "health": 1.0, "blueprint_id": "bp-f",
                                "policy": {"von_neumann_mode": True, "von_neumann_target_units": self.target}})

    def live(self):
        u = self.asm(Q["unit"])
        if getattr(self, "on", False) and u:
            if self.every and self.tick % self.every == 0 and u["unit_count"] < Q["target_units"]:
                u["unit_count"] += 1
            if self.again and self.tick % 20 == 0:
                self.found()
            if self.carrier and u["unit_count"] >= Q["target_units"] and self.asm("ship") is None:
                self.assemblies.append({"assembly_id": "ship", "label": "carrier", "node_id": NODE, "unit_count": 1, "blueprint_id": "bp-ship", "in_transit": False})
            if self.flies and self.asm("ship"):
                self.asm("ship")["in_transit"] = True


def game(habits=None, say=None, **q):
    w = Game({"body": ALL["body"], "replicate_grow": dict(copy.deepcopy(Q), **q)}, say=say)
    for k, x in (habits or {}).items():
        setattr(w, k, x)
    w.blueprints = {n: {"id": i, "name": n} for n, i in BP.items()}
    w.site_sw, w.nodes = {Q["keeper"]: {"id": "edge-1"}}, {NODE: {"solar_flux": 0.65}}
    w.inv[NODE] = {"structural_parts": 8384.0, "avionics": 913.0}
    w.assemblies = [{"assembly_id": "a7", "label": Q["unit"], "node_id": NODE, "unit_count": 1, "health": 0.98, "blueprint_id": "bp-s"},
                    {"assembly_id": "old", "label": "VN-Foundry-" + NODE, "node_id": NODE, "unit_count": 4, "health": 0.9, "blueprint_id": "bp-f"}]
    return w


def go(w, ticks=450, restart=False):
    def each(w):
        w.live()
        if restart:
            w.t = T.Trials(w, w, lambda *a, **k: None, w)
    return w.run(ticks, each)


state = lambda w: w.get("trial:replicate_grow")
orders = lambda w: [a["enabled"] for a in w.acts("configure_von_neumann")]


def test_it_can_be_switched_off():
    w = game(off=True)
    assert not go(w, 50).sent and state(w) is None


def test_one_order_on_with_three_actions_and_one_off_and_then_nothing():
    w = go(game({"every": 4}))
    (_, on), (_, off) = w.sent.values()
    assert [a["kind"] for a in on] == ["bind_site_autonomy", "set_policy", "configure_von_neumann"] and {a["assembly_id"] for a in on + off} == {"a7"}
    assert on[1]["duty_cycle"] == 1.0 and on[2]["target_units"] == 40 and on[2]["daughter_carrier_blueprint_id"] == "bp-ship"
    assert orders(w) == [True, False] and state(w)["phase"] == "done" and state(w)["verdict"].startswith("only grows") and state(w)["end"].startswith("it is at its target")
    assert state(w)["took"]["structural_parts"] == pytest.approx(39 * 12.4 + 2 * 4 * 20.1, abs=0.5)
    n = len(w.sent)
    assert len(go(w, 300, restart=True).sent) == n


@pytest.mark.parametrize("habits,verdict,end", [
    ({}, "nothing", "its time is over"), ({"foundry": False}, "nothing", "its time is over"),
    ({"every": 3, "carrier": True}, "prepares", "a carrier was built"), ({"every": 3, "carrier": True, "flies": True}, "launches", "something left"),
    ({"again": True}, "only grows", "6 new machines")])
def test_each_result_has_its_reading(habits, verdict, end):
    st = state(go(game(habits)))
    assert st["verdict"].startswith(verdict) and st["end"].startswith(end), st


def test_a_foundry_that_an_order_brought_is_no_copy():
    st = state(go(game()))
    assert [x["near"] for x in st["new"].values()] == ["yes", "yes"] and "old" not in st["new"]
    assert {x["near"] for i, x in state(go(game({"again": True})))["new"].items() if i not in ("vn1",)} >= {"no"}


def test_after_a_long_gap_nobody_says_it_was_no_copy():
    w = go(game({"foundry": False}), 4)
    w.found()
    w.tick += 40
    w.t.step(w)
    assert [x["near"] for x in state(w)["new"].values()] == ["not sure"] and T.grow_verdict(state(w)).startswith("nothing")


@pytest.mark.parametrize("limit,end", [({"most_parts_t": 300.0}, "it took"), ({"most_avionics_t": 60.0}, "it took"), ({"most_new": 1}, "1 new")])
def test_each_limit_ends_it(limit, end):
    w = go(game({"every": 4}, **limit))
    assert state(w)["end"].startswith(end) and orders(w) == [True, False] and w.asm("a7")["unit_count"] < 40


def test_it_ends_when_the_store_runs_down_or_growth_stops():
    w = go(game(), 20)
    w.inv[NODE]["structural_parts"] = 3999.0
    assert state(go(w, 3))["end"] == "the store runs down"
    w = go(game({"every": 4}), 40)
    w.every = 0
    assert state(go(w, 150))["end"] == "it has stopped growing"


def test_a_late_answer_and_a_restart_bring_no_second_order():
    w = game({"every": 4}, say={"configure_von_neumann": "unresolved"})
    go(w, 30, restart=True)
    assert list(w.sent) == ["trial-replicate_grow-on"] and state(w)["phase"] == "go"
    w.say = {}
    go(w, 450, restart=True)
    assert list(w.sent) == ["trial-replicate_grow-on", "trial-replicate_grow-off"] and state(w)["phase"] == "done"


def test_a_refused_on_ends_it_and_a_refused_off_is_not_repeated():
    w = go(game(say={"configure_von_neumann": "failed"}))
    assert len(w.sent) == 1 and state(w)["verdict"].startswith("refused")
    w = go(game({"every": 4}), 20)
    w.say = {"configure_von_neumann": "failed"}
    go(w, 450)
    assert orders(w) == [True, False] and state(w)["off"] is False and state(w)["phase"] == "done"


def test_foundries_with_room_to_grow_are_named_and_taken_apart_only_if_allowed():
    w = go(game({"target": 40}, take_apart=False))
    assert not w.acts("scrap_assembly") and state(w)["still_growing"] == ["vn1", "vn2"]
    w = go(game({"target": 40}, take_apart=True))
    assert [a["assembly_id"] for a in w.acts("scrap_assembly")] == ["vn1", "vn2"] and not state(w)["still_growing"] and w.asm("old") and w.asm("a7") and orders(w) == [True, False]
    assert not go(game({"target": 4}, take_apart=True)).acts("scrap_assembly")


@pytest.mark.parametrize("spoil,why", [
    (lambda w: w.inv[NODE].update(avionics=499.0), "too little"), (lambda w: w.nodes[NODE].update(solar_flux=1.5), "too much"), (lambda w: w.asm("a7").update(health=0.7), "the factory is worn"),
    (lambda w: w.blueprints.pop(Q["carrier"]), "the program"), (lambda w: setattr(w, "tick", 180_001), "it is too late"), (lambda w: setattr(w, "contact", False), "no contact")])
def test_it_waits_and_sends_nothing_while_something_is_missing(spoil, why):
    w = game()
    spoil(w)
    assert not go(w, 20).sent and state(w)["waits"].startswith(why)


def test_the_mine_planner_lets_go_before_the_order_and_takes_it_back():
    w, seen = game({"every": 4}), []
    for _ in range(450):
        w.live()
        held, n = T.spared(w.cfg, w), len(w.sent)
        w.t.step(w)
        seen.append((bool(held), len(w.sent) - n))
        w.tick += 1
    assert all(held for held, new in seen if new) and seen[0][0] is False and not T.spared(w.cfg, w)
    assert T.lent(w.cfg, w) == {} and T.oxygen_kept(w.cfg, w) == set()


def test_no_order_of_the_mine_touches_it():
    acts = [{"kind": "repair_assembly", "assembly_id": "a7"}, {"kind": "repair_assembly", "assembly_id": "b"}]
    join = [{"kind": "consolidate_assemblies", "primary_assembly_id": "b", "secondary_assembly_ids": ["a7"]}]
    assert M.hands_off([(acts, "x"), (join, "y"), ([{"kind": "build_assembly", "label": "z"}], "z")], {"a7", Q["unit"]}) == [([acts[1]], "x"), ([{"kind": "build_assembly", "label": "z"}], "z")]


@pytest.mark.parametrize("phase,free", [("watch", False), ("done", True)])
def test_the_real_planner_binds_its_own_program_only_after_the_trial(phase, free):
    """Through MiningPlanner.step with the configuration of the live mine: the factory runs the trial's program, which the planner would replace."""
    w = game()
    w.set("trial:replicate_grow", {"phase": phase, "at": 0, "log": []})
    spec = copy.deepcopy(next(e for e in __import__("json").loads((T.ROOT / "company/config.json").read_text())["expeditions"] if e.get("body") == Q["body"] and e.get("mine")))
    w.cfg["expeditions"] = [spec]
    w.set("expeditions", [{"name": spec["name"], "site": NODE, "down": 0}])
    w.set(f"mine:{NODE}:memory", {"alloy": True, "spent": True, "gone": ["metals", "pgms", "rare_earths", "regolith", "silicon"]})
    w.asm("a7").update(site_autonomy_program_id="edge-1", policy={"enabled": True}, health=0.5)
    w.assemblies.append({"assembly_id": "b", "label": "mn-parts-f-36", "node_id": NODE, "unit_count": 200, "health": 0.6, "blueprint_id": "bp-f", "site_autonomy_program_id": "edge-1"})
    w.kits, w.intel, w.inventories = [], {}, w.inv
    w.nodes[NODE].update(ticks_to_lighting_change=None)
    w.site_sw.update({n: {"id": n} for n in P.PROGRAMS})
    got, w.note = [], lambda *a: False
    m = M.MiningPlanner(w, types.SimpleNamespace(send=lambda **o: got.append(o) or types.SimpleNamespace(state="done", ok=True, refusals=lambda: []), clock=lambda: 0.0), lambda *a, **k: None)
    m.setup = lambda v: None
    m._watch = lambda *a: None
    w.tick = 173_500
    m.step(w)
    hit = {a.get("assembly_id") for o in got for a in o["actions"]}
    assert "b" in hit and ("a7" in hit) is free, got
