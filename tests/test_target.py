"""A rival begins at the body of a ship that is bought and has not left: it takes the body of another mission of the plan (company/target.py), with its own fuel and money."""
import copy
import types

import pytest

from company import evidence, fuel, orewatch, target
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_fleet_small import GRANTS, SPECS, World

A, B = "methane-97", "methane-98"
LISTS = {n: s["or"] for n, s in SPECS.items() if s.get("or")}


def sign(monkeypatch, names):
    books = copy.deepcopy(evidence.BOOK)
    for s in SPECS.values():
        for x in books["missions"][s["evidence"]].values():
            if "open" in x:
                x.update(accepted_by="test", accepted_for=list(names(s["name"])))
    monkeypatch.setattr(evidence, "BOOK", books)


def world(tmp_path, monkeypatch, names=(A, B), signed=lambda own: SPECS):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    sign(monkeypatch, signed)
    specs = [dict(copy.deepcopy(SPECS[n]), dug_ok=False) for n in names]
    w, c, led = M.service(tmp_path, SPECS[A]["not_before_tick"] - 290, dict(LIVE, expeditions=specs, approved_missions={n: GRANTS[n] for n in names}, mandate=None, trials=None))
    w.bps["bp-m"], w.cash = {"id": "bp-m", "name": fuel.METHANE_650.blueprint, "import_cost": 300_000.0}, 150_000_000.0
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    w.pace = 3
    return w, c, led


def dig(w, name, share=0.995):
    x = w.asteroids[SPECS[name]["body"]]
    w.asteroids[x["id"]] = dict(x, commodity_reserves_t={k: share * q for k, q in x["commodity_reserves_t"].items()})


def entry(led, name):
    return next((e for e in led.get("expeditions") if e["name"] == name), {})


def tankers(led, name):
    return ((led.get("mission_spend") or {}).get(name) or {}).get("tankers", 0)


@pytest.mark.parametrize("when", ["ship ordered", "half fuelled", "ship fuelled"])
def test_it_goes_to_the_other_body_and_the_other_mission_stays_home(tmp_path, monkeypatch, when):
    w, c, led = world(tmp_path, monkeypatch)
    ready = {"ship ordered": lambda: entry(led, A), "half fuelled": lambda: tankers(led, A) >= 4, "ship fuelled": lambda: any(a["label"] == "mx-97" and a["fuel_lox_t"] > 100.0 for a in w.asm.values())}[when]
    while not ready():
        run(c, 1)
        assert w.tick < 174_420
    at = w.tick
    dig(w, A)
    while w.tick < SPECS[B]["not_before_tick"] + 1_300 and not w.landings:
        run(c, 5)
    print("SWITCH", when, at, led.get("targets"), w.landings, led.get("mission_spend"))
    assert led.get("targets") == {A: B} and [x["body"] for x in w.landings] == [SPECS[B]["body"]] and w.landings[0]["burns_t"] >= 3.5
    assert not entry(led, B) and tankers(led, A) <= SPECS[A]["max_tankers"] and entry(led, A)["sent"] >= SPECS[B]["not_before_tick"] - 10
    run(c, 30)
    site = next(s for s in c.cfg["expeditions"] if s["name"] == A)                      # what the mine planner goes by after the landing
    assert site["mine"] == SPECS[B]["mine"] and site["labels"] == SPECS[A]["labels"] and site["max_tankers"] == SPECS[A]["max_tankers"]


def test_a_whole_body_changes_nothing(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch)
    while w.tick < SPECS[B]["not_before_tick"] + 100 and not (entry(led, A).get("sent") and entry(led, B)):
        run(c, 5)
    assert not led.get("targets") and entry(led, A)["sent"] < 174_440 and entry(led, B)


def test_after_the_departure_it_is_too_late(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch)
    while not entry(led, A).get("sent"):
        run(c, 1)
        assert w.tick < 174_440
    dig(w, A)
    run(c, 30)
    assert not led.get("targets") and next(s for s in c.cfg["expeditions"] if s["name"] == A)["body"] == SPECS[A]["body"]


# ---- the choice alone

def look(monkeypatch, dug, begun, signed=lambda own: SPECS, tick=174_200, kept=None, near=True, own=True, lists=None):
    sign(monkeypatch, signed)
    bodies_dug = {SPECS[n]["body"] for n in dug}
    monkeypatch.setattr(orewatch, "why_not", lambda v, led, s: "somebody digs" if orewatch.body(s) in bodies_dug else "")
    monkeypatch.setattr(target, "reach", lambda v, s, soon=60: near if soon > 1 else own)
    nodes = {s["body"]: M.KNOWN[s["body"]] for s in SPECS.values()}
    data = {"expeditions": begun, "targets": kept}
    led = types.SimpleNamespace(get=data.get, set=data.__setitem__, note=lambda *a: None)
    v = types.SimpleNamespace(tick=tick, nodes=nodes, cfg={"expeditions": [copy.deepcopy(s) for s in SPECS.values()]})
    for s in v.cfg["expeditions"]:
        s.update({"or": lists[s["name"]]} if s["name"] in (lists or {}) else {})
    target.choose(v, led)
    return data, {s["name"]: s for s in v.cfg["expeditions"]}


def test_what_is_kept_and_what_is_held(monkeypatch):
    from company import depot
    data, now = look(monkeypatch, [A], [{"name": A}])
    assert data["targets"] == {A: B} and now[A]["body"] == SPECS[B]["body"] and now[B]["taken_by"] == A
    led = types.SimpleNamespace(get=lambda k: None)
    assert "goes to its body" in depot.before(led, now[B], "leave") and not depot.before(led, SPECS[B], "leave")
    again, now = look(monkeypatch, [A], [{"name": A, "sent": 174_980}], kept={A: B}, tick=175_500)           # started again, long after it left: the mine keeps its settings
    assert again["targets"] == {A: B} and now[A]["mine"] == SPECS[B]["mine"] and now[B]["taken_by"] == A


@pytest.mark.parametrize("change", [dict(begun=[]), dict(begun=[{"name": A}, {"name": B}]), dict(signed=lambda own: [own]), dict(dug=[A, B]), dict(near=False),
                                    dict(begun=[{"name": A, "sent": 174_199}]), dict(begun=[{"name": A, "leaving": [174_199, 6000]}])],
                         ids=["not bought", "the other is bought", "not signed for this ship", "the other is dug too", "out of reach", "it has left", "it is leaving"])
def test_when_it_stays_with_its_body(monkeypatch, change):
    data, now = look(monkeypatch, **{**dict(dug=[A], begun=[{"name": A}], lists={A: [B]}), **change})          # with this one body to go to
    assert not data["targets"] and now[A]["body"] == SPECS[A]["body"] and "taken_by" not in now[B]


@pytest.mark.parametrize("change", [dict(begun=[{"name": A}, {"name": B}]), dict(dug=[A, B])], ids=["the other is bought", "the other is dug too"])
def test_it_goes_on_to_the_next_body_of_its_list(monkeypatch, change):
    data, now = look(monkeypatch, **{**dict(dug=[A], begun=[{"name": A}]), **change})
    assert data["targets"] == {A: "methane-107"} and now[A]["body"] == SPECS["methane-107"]["body"] and now["methane-107"]["taken_by"] == A and "taken_by" not in now[B]


def test_a_ship_that_missed_its_last_flight_goes_elsewhere(monkeypatch):
    data, now = look(monkeypatch, [], [{"name": "methane-104"}], own=False)
    assert data["targets"] == {"methane-104": "methane-101"} and now["methane-104"]["body"] == SPECS["methane-101"]["body"] and now["methane-101"]["taken_by"] == "methane-104"


def test_methane_104_whose_tankers_come_late_leaves_for_the_next_body(tmp_path, monkeypatch):
    """As on 25 December: 12 of its tankers were bought by tick 174,373 and none had docked, its last flight left at 174,410. The next body needs less fuel."""
    first, second = "methane-104", "methane-101"
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_970)
    sign(monkeypatch, lambda own: SPECS)
    specs = [dict(copy.deepcopy(SPECS[n]), dug_ok=False) for n in (first, second)]
    specs[0]["start_by"] = 174_400
    w, c, led = M.service(tmp_path, 174_390, dict(LIVE, expeditions=specs, approved_missions={n: GRANTS[n] for n in (first, second)}, mandate=None, trials=None))
    w.bps["bp-m"], w.cash = {"id": "bp-m", "name": fuel.METHANE_970.blueprint, "import_cost": 300_000.0}, 150_000_000.0
    begun = {"id": "f-104", "name": first, "rocket": "mx-104", "label": "mx-104", "kits": ["mn-parts-s-1104"], "since": 174_210, "tries": {}, "quote": {"tick": 174_270, "ve_km_s": 3.86, "text": [], "tank_t": 970.0}}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}, begun])
    led.set("stand_tries", {})
    led.set("mission_spend", {first: {"ships": 1, "tankers": 0, "usd": 760_849.0}})
    w.kits["kit-104"] = {"kit_id": "kit-104", "label": "mn-parts-s-1104", "node_id": "leo_return", "blueprint_id": "mn_seed_v3"}
    w.pace = 3
    while w.tick < 175_800 and not w.landings:
        run(c, 5)
    print("MISSED", led.get("targets"), w.landings, led.get("mission_spend"), entry(led, first))
    assert led.get("targets") == {first: second} and [x["body"] for x in w.landings] == [SPECS[second]["body"]] and w.landings[0]["burns_t"] >= 3.5
    assert not entry(led, second) and tankers(led, first) <= SPECS[first]["max_tankers"] and w.landings[0]["sent"] <= 174_650


def test_two_ships_never_take_the_same_body(monkeypatch):
    data, now = look(monkeypatch, ["methane-99", "methane-100"], [{"name": "methane-99"}, {"name": "methane-100"}])
    assert data["targets"] == {"methane-99": "methane-102"} and now["methane-100"]["body"] == SPECS["methane-100"]["body"]


def test_every_listed_body_is_a_mission_with_the_same_cargo_and_fuel():
    assert LISTS
    for n, others in LISTS.items():
        for o in others:
            assert o in SPECS and o != n and all(SPECS[o].get(k) == SPECS[n].get(k) for k in target.SAME) and fuel.ship_of(SPECS[o]).burns == fuel.ship_of(SPECS[n]).burns, (n, o)
