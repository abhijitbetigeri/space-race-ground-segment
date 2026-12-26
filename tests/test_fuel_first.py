"""Fuel first, ship last, for two ships at one depot, and lifts that a cloud holds on the pad."""
import copy
import json

import pytest

from company import answer, depot, evidence, fuel, planners
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_light_72 import World as Three
from tests.test_mission_0155 import book

GRANTS = {**LIVE["approved_missions"], **{'methane-72': {'ships': 1, 'tankers': 27, 'max_usd': 25000000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-73': {'ships': 1, 'tankers': 22, 'max_usd': 20000000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-74': {'ships': 1, 'tankers': 25, 'max_usd': 22000000, 'share_supply': False, 'kits': ['mn_seed_v3']}}}         # as they were until 25 December, 05:20
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ("methane-72", "methane-73")}
SPECS = {n: {**s, **s["either"]["leo_return"], "from": "leo_return", "either": {"leo_return": s["either"]["leo_return"]}} if s.get("either") else s for n, s in SPECS.items()}       # the other orbit: test_start_node.py
KIND = {s["vessel"]["label"]: fuel.ship_of(s) for s in SPECS.values()}


class World(Three):
    """Two kinds of ships from one yard: each order is judged by the ship it is for."""
    def _as(self, label):
        T.SHIP = KIND.get(label, T.SHIP)
        self.bom = {"structural_parts": 48.4 if T.SHIP.tank > 1_000 else 36.9, "avionics": 1.0}

    def _apply(self, a):
        x = self._find(a["assembly_id"]) if a.get("assembly_id") else None
        self._as(a.get("label") if a["kind"] == "build_assembly" else (x or {}).get("label"))
        return super()._apply(a)

    def _solar(self, r, a):
        self._as(r["label"])
        return super()._solar(r, a)


def world(tmp_path, monkeypatch, start, pace):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", T.SHIP)
    b = book(True, SPECS["methane-72"])
    for s in SPECS.values():
        other = book(True, s)
        b["missions"][s["evidence"]] = other["missions"][s["evidence"]]
        for k, v in b["missions"]["asteroid-mine"].items():
            if v and "accepted_for" in v:
                v["accepted_for"] = sorted({*v["accepted_for"], s["name"]})
    monkeypatch.setattr(evidence, "BOOK", b)
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[copy.deepcopy(s) for s in SPECS.values()], approved_missions={n: GRANTS[n] for n in SPECS}, mandate=None, trials=None))
    for i, s in enumerate(KIND.values()):
        w.bps[f"bp-m{i}"] = {"id": f"bp-m{i}", "name": s.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [])
    led.set("stand_tries", {})
    w.inv["leo_return"] = {"structural_parts": 681.0, "avionics": 6.74, "lox": 20.0, "silicon": 0.0, "metals": 12_583.0}
    w.dodging, w.pace = 0.0405, pace
    c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
    return w, c, led


@pytest.mark.parametrize("start,pace", [(164_950, 3), (165_100, 3), (164_950, 6)])
def test_two_ships_are_filled_from_one_depot_and_both_leave(tmp_path, monkeypatch, start, pace):
    w, c, led = world(tmp_path, monkeypatch, start, pace)
    while w.tick < 166_000:
        run(c, 1)
    es, used = {e["name"]: e for e in led.get("expeditions")}, led.get("mission_spend")
    print(start, pace, {n: (e.get("sent"), used[n]) for n, e in es.items()})
    assert 165_900 <= es["methane-72"]["sent"] <= 165_960 and 165_945 <= es["methane-73"]["sent"] <= 166_000
    for n, u in used.items():
        g = GRANTS[n]
        assert u["ships"] == 1 and u["tankers"] <= g["tankers"] and u["usd"] <= g["max_usd"]


@pytest.mark.parametrize("sky", ["clear", "caution"])
def test_lifts_held_by_a_cloud_do_not_stop_the_flights_to_the_other_node(tmp_path, monkeypatch, sky):
    """Six tankers for leo_freeflyer stood on the pad from tick 164,411, and nothing could go to leo_return."""
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    w.debris["leo_freeflyer"] = 25.0
    weather = planners.View.weather
    monkeypatch.setattr(planners.View, "weather", lambda self, port: sky if port == "earth_cape_canaveral" else weather(self, port))
    w.asm = {i: a for i, a in w.asm.items() if a["node_id"] != "leo_freeflyer"}                 # its stations are packed, the yard too
    row = lambda i: {"n": i, "name": f"f{i}", "rocket_bp": planners.D.HEAVY, "rocket": f"lift-{i}", "kits": [], "cargo": {"lox": 41.6, "lch4": 12.4}, "dest": "leo_freeflyer", "port": "earth_cape_canaveral",
                     "azimuth": 90.0, "tries": {}, "approved_tick": 164_300, "launched": False, "home": False, "expedition": None, "stowed": [], "supply": False, "feeds": {"id": "gone", "cargo": {"lox": 41.6, "lch4": 12.4}}}
    led.set("flight", row(1)); led.set("lifts", [row(i) for i in range(2, 7)]); led.set("next_flight", 7)
    for i in range(1, 7):
        led.commit(f"f{i}", 800_000.0, "a tanker", 164_300)
    run(c, 80)
    held = [f for f in planners.lifts(led) if f["dest"] == "leo_freeflyer"]
    assert len(held) == 6 and all(f.get("blocked") and not f["launched"] for f in held)
    assert (led.get("mission_spend") or {}).get("methane-72", {}).get("ships") == 1 and any(e["name"] == "methane-72" for e in led.get("expeditions"))
    monkeypatch.setattr(planners.View, "weather", weather)
    w.debris["leo_freeflyer"] = 0.0
    run(c, 40)
    assert not [f for f in planners.lifts(led) if f["dest"] == "leo_freeflyer" and not f["launched"]]


@pytest.mark.parametrize("debris,shut", [(14.0, ""), (16.0, "debris")])
def test_a_ship_may_stand_under_a_yard_with_a_little_debris(tmp_path, monkeypatch, debris, shut):
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    w.debris["leo_return"] = debris
    v = c.look()
    assert not depot.gate(v, "leo_return") and depot.gate(v, "leo_return", ship=True) == shut
    monkeypatch.setattr(type(v), "at", lambda self, node, bp=None: [])                              # no yard: the rule of a launch, 5 t
    assert depot.gate(v, "leo_return", ship=True) == "debris"
    monkeypatch.undo()
    if shut:
        run(c, 40)
        assert not led.get("mission_spend")


WRECKS = [{"id": f"f{i}", "name": n, "rocket": f"mx-{n}", "label": f"mx-{n}", "kits": [], "since": 164_252, "tries": {}, "done": True, "worn": True, "abandoned": True}
          for i, n in enumerate(("methane-9", "methane-13", "methane-69", "methane-70"))]


@pytest.mark.parametrize("text", [None, "", "[]", "{", '{"covers": ["methane-9", "methane-13", "methane-69", "methane-70"]}', '{"covers": "all", "words": "yes"}',
                                  '{"covers": ["methane-9", "methane-13", "methane-69"], "words": "yes"}'])
def test_after_a_wreck_nothing_is_bought_without_an_answer(tmp_path, monkeypatch, text):
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    f = tmp_path / "ship_answer.json"
    monkeypatch.setattr(answer, "FILE", f)
    if text is not None:
        f.write_text(text)
    led.set("expeditions", copy.deepcopy(WRECKS))
    run(c, 60)
    assert not led.get("mission_spend") and len(led.get("expeditions")) == 4 and "methane-70 lost" in answer.held(led)


def test_the_answer_starts_the_missions_and_the_next_loss_asks_again(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    monkeypatch.setattr(answer, "FILE", tmp_path / "ship_answer.json")
    led.set("expeditions", copy.deepcopy(WRECKS))
    run(c, 5)
    assert not led.get("mission_spend")
    answer.FILE.write_text(json.dumps({"covers": [e["name"] for e in WRECKS], "words": "yes"}))      # no restart in between
    run(c, 40)
    assert led.get("mission_spend")["methane-72"]["ships"] == 1
    led.set("expeditions", led.get("expeditions") + [dict(WRECKS[0], name="methane-99")])
    assert answer.held(led).startswith("methane-99 lost")
    assert not answer.held(led, 164_253)                                 # answered for before the present approval


def test_a_price_the_server_has_named_is_not_asked_again(tmp_path, monkeypatch):
    """mx-69 and mx-70 were priced with 970 t; a ship built only for that costs the depot 37 t of parts."""
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    led.set("expeditions", [{"id": "f1391", "name": "methane-70", "rocket": "mx-70", "label": "mx-70", "kits": [], "since": 164_252, "tries": {}, "done": True, "worn": True, "abandoned": True,
                             "quote": {"tick": 164_286, "ve_km_s": 3.857, "text": [], "tank_t": 970.0}}])
    monkeypatch.setattr(answer, "covered", lambda: {"methane-70"})
    seen = {}
    while w.tick < 166_000:
        run(c, 1)
        for label in KIND:
            if w._find(label) and not w._find(label).get("in_transit"):
                seen.setdefault(label, w.tick)
    es = {e["name"]: e for e in led.get("expeditions")}
    assert seen["mx-73"] >= es["methane-73"]["sent"] - depot.STAND - 5 and seen["mx-72"] < 165_300 and es["methane-72"]["sent"]


def test_the_fuel_of_a_ship_not_built_yet_is_asked_for_by_the_tick_it_must_be_there(tmp_path, monkeypatch):
    """Else its last part load may leave so late that the ship is not begun any more, see depot.HURRY."""
    w, c, led = world(tmp_path, monkeypatch, 164_950, 3)
    asked, real = [], depot.tanker
    monkeypatch.setattr(depot, "tanker", lambda *a, **k: (asked.append(k.get("by")), real(*a, **k))[1])
    while not asked and w.tick < 165_200:
        run(c, 1)
    assert asked and set(asked) == {depot.HURRY}


def test_there_are_three_looks_to_begin_a_ship():
    """A round takes 8 ticks live. With less room one cloud or one slow round costs the window."""
    assert depot.BEGIN - depot.HURRY >= 3 * 8 and depot.BEGIN < depot.STAND
