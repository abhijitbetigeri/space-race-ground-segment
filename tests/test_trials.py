"""The three one-shot questions: each asked once, each harmless when refused or when an answer is late."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company import trials as T  # noqa: E402

ALL = json.loads((ROOT / "company/config.json").read_text())["trials"]
SPEC = {k: x for k, x in ALL.items() if k not in ("nuclear_build", "materials", "replicate_belt", "replicate_foundry", "own_yard", "own_kit", "replicate_ice", "replicate_ice_2", "replicate_ice_3", "fuel_test", "designs", "cooler_stand_2", "take_off", "designs_2", "cold_pair", "take_off_2", "launch_site", "colony", "hull", "spare_parts", "replicate_grow")}
SITE = "site:ast_m_0119:0:0"


class R:
    def __init__(self, state):
        self.state, self.ok = state, state == "done"

    def summaries(self):
        return [self.state]


class World:
    """Just enough of a View, a ledger and a dispatcher. `say` maps an action kind to the state of its receipt."""
    def __init__(self, spec=SPEC, say=None):
        self.cfg, self.tick, self.say, self.sent, self.kv = {"trials": spec, "company_id": "c"}, 100, say or {}, {}, {}
        self.blueprints, self.kits, self.inv, self.contact = {}, [], {SITE: {"structural_parts": 24000.0, "avionics": 9.0, "refined_rare": 5.0, "pgms": 700000.0}}, True
        self.assemblies = [{"assembly_id": f"a{n}", "label": f"mn-{job}-f-{n}", "node_id": SITE, "unit_count": n, "health": h, "site_autonomy_program_id": p}
                           for n, job, h, p in ((1, "bank", 1.0, "e"), (2, "parts", 0.3, "e"), (3, "parts", 1.0, None), (40, "alloy", 0.99, "e"), (90, "parts", 1.0, "e"))]
        self.t = T.Trials(self, self, lambda *a, **k: json.dumps(k), self)

    get = lambda self, k: json.loads(self.kv[k]) if k in self.kv else None
    set = lambda self, k, x: self.kv.__setitem__(k, json.dumps(x))
    stock = lambda self, n, c: self.inv.get(n, {}).get(c, 0.0)
    asm = lambda self, x: next((a for a in self.assemblies if x in (a["label"], a["assembly_id"])), None)
    in_contact = lambda self, n: self.contact
    own_score = lambda self, c: 1.0

    def send(self, *, key, actions, **k):
        kind = actions[-1]["kind"] if actions[0]["kind"] != "register_blueprint" else "build_assembly"
        state = self.say.get(kind, "done")
        assert key not in self.sent or self.sent[key][0] == "unresolved", key     # a settled order never goes out again
        self.sent[key] = (state, actions)
        if kind == "build_assembly" and state == "done":
            self.assemblies.append({"assembly_id": "md", "label": T.LABEL, "node_id": SITE, "battery_kwh": 0.0})
        return R(state)

    def run(self, ticks, each=lambda w: None):
        for _ in range(ticks):
            each(self)
            self.t.step(self)
            self.tick += 1
        return self

    def acts(self, kind):
        return [a for _, acts in self.sent.values() for a in acts if a["kind"] == kind]


def test_each_question_is_asked_once_and_replication_is_switched_off():
    w = World().run(200)
    assert len(w.acts("design_parametric_vehicle")) == len(w.acts("fire_mass_driver")) == len(w.acts("build_assembly")) == 1
    on, off = w.acts("configure_von_neumann")
    assert (on["assembly_id"], on["enabled"], on["target_units"]) == ("a40", True, 40) and (off["assembly_id"], off["enabled"]) == ("a40", False)
    assert {w.get(f"trial:{n}")["phase"] for n in ("nuclear", "driver", "replicate")} == {"done"}
    assert w.acts("fire_mass_driver")[0]["cargo"] == {"pgms": 0.1}


def test_a_refusal_ends_a_question():
    w = World(say={"design_parametric_vehicle": "failed", "build_assembly": "failed", "configure_von_neumann": "failed"}).run(200)
    assert len(w.sent) == 3 and not w.acts("fire_mass_driver")


def test_nothing_goes_twice_while_an_answer_is_late():
    late = {k: "unresolved" for k in ("design_parametric_vehicle", "build_assembly", "configure_von_neumann")}
    w = World(say=late).run(20)
    assert len(w.sent) == 3
    w.say = {}
    w.run(200)
    assert len(w.acts("build_assembly")) == len(w.acts("fire_mass_driver")) == 1 and len(w.acts("configure_von_neumann")) == 2


def test_replication_ends_early_when_parts_run_down_and_off_is_repeated():
    w = World({"body": "ast_m_0119", "replicate": SPEC["replicate"]}).run(3)
    w.inv[SITE]["structural_parts"] -= 1001.0
    w.say = {"configure_von_neumann": "failed"}
    w.run(2)
    w.say = {}
    w.run(3)
    st = w.get("trial:replicate")
    assert st["phase"] == "done" and st["off"] and st["used_parts_t"] == 1001.0 and w.tick < 110


def test_the_shot_is_seen_to_arrive_and_waits_for_the_battery():
    def each(w):
        if (u := w.asm(T.LABEL)):
            u["battery_kwh"] += 500.0
        if w.acts("fire_mass_driver") and w.tick > 120:
            w.inv["leo_freeflyer"] = {"pgms": 0.1}
    w = World({"body": "ast_m_0119", "driver": SPEC["driver"]}).run(40, each)
    assert w.get("trial:driver")["arrived"] == {"pgms": 0.1}


def test_no_build_out_of_the_repair_stock_and_nothing_without_contact_or_configuration():
    w = World()
    w.inv[SITE]["structural_parts"] = 2005.0
    assert not w.run(5).acts("build_assembly")
    w = World()
    w.contact = False
    assert set(w.run(5).sent) == {"trial-nuclear-register"}
    assert not World({}).run(5).sent


def hub(**say):
    w = World({"body": "ast_m_0119", "nuclear_build": ALL["nuclear_build"]}, say)
    w.blueprints = {T.NUCLEAR["name"]: {}}
    w.inv["leo_freeflyer"] = {"structural_parts": 2600.0, "avionics": 79.0}
    w.assemblies.append({"assembly_id": "y", "label": "yd-3", "node_id": "leo_freeflyer"})
    return w


def test_the_nuclear_build_is_asked_once_and_a_refusal_is_the_answer():
    for state in ("failed", "done"):
        w = hub(build_assembly=state).run(30)
        assert [a["label"] for a in w.acts("build_assembly")] == [T.SHIP] and w.get("trial:nuclear_build")["built"] == (state == "done")


def test_the_nuclear_build_waits_for_design_yard_and_spare_stock():
    w = hub()
    w.blueprints = {}
    assert not w.run(5).sent
    w = hub()
    w.assemblies.pop()
    assert not w.run(5).sent
    for c, q in (("structural_parts", 1599.0), ("avionics", 69.0)):
        w = hub()
        w.inv["leo_freeflyer"][c] = q
        assert not w.run(5).sent
