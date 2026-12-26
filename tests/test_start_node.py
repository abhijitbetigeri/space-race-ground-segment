"""A mission that may start from either orbit takes the one that is open when its first lift is approved, and stays with it."""
import copy

import pytest

from company import depot, evidence, fuel, planners, startnode
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_light_72 import World
from tests.test_mission_0155 import book

GRANTS = {**LIVE["approved_missions"], **{'methane-78': {'ships': 1, 'tankers': 9, 'max_usd': 8500000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-77': {'ships': 1, 'tankers': 9, 'max_usd': 8500000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-75': {'ships': 1, 'tankers': 9, 'max_usd': 8500000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-72': {'ships': 1, 'tankers': 27, 'max_usd': 25000000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-73': {'ships': 1, 'tankers': 22, 'max_usd': 20000000, 'share_supply': False, 'kits': ['mn_seed_v3']}, 'methane-74': {'ships': 1, 'tankers': 25, 'max_usd': 22000000, 'share_supply': False, 'kits': ['mn_seed_v3']}}}         # as they were until 25 December, 05:20
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x.get("either")}
WINDOWS = {"methane-78": (170020, 170330), "methane-77": (167_350, 167_470), "methane-75": (166_000, 166_500), "methane-73": (165_950, 165_990), "methane-74": (166_900, 166_930)}
A, B = "leo_return", "leo_freeflyer"


def world(tmp_path, monkeypatch, start, *names, pace=3, fuel_there=120.0):
    """leo_freeflyer as live at tick 165,090: a hundred stations that burn 0.43 t of the stored fuel per tick, 5,170 t of parts, and some of the 324 t that came for a lost ship."""
    ship = fuel.ship_of(SPECS[names[0]])
    monkeypatch.setattr(M, "MeasuredWorld", World if ship.tank > 900 else T.World)
    monkeypatch.setattr(T, "SHIP", ship)
    monkeypatch.setattr(World, "bom", {"structural_parts": 48.4 if ship.tank > 1_000 else 36.9, "avionics": 1.0})
    monkeypatch.setattr(evidence, "BOOK", book(True, SPECS[names[0]]))
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[copy.deepcopy(SPECS[n]) for n in names], approved_missions={n: GRANTS[n] for n in names}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": ship.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [])
    led.set("stand_tries", {})
    w.inv[B] = {"structural_parts": 5170.0, "avionics": 64.0, "lox": 0.78 * fuel_there, "lch4": 0.22 * fuel_there, "silicon": 0.7, "metals": 4100.0}
    w.inv[A] = {"structural_parts": 528.0, "avionics": 6.44, "lox": 0.0, "silicon": 0.0, "metals": 12_583.0}
    w.pace = pace
    return w, c, led


def test_these_missions_may_start_from_both():
    assert set(SPECS) == set(WINDOWS) and all(list(s["either"]) == [B, A] and s["from"] == B for s in SPECS.values())


@pytest.mark.parametrize("name", list(WINDOWS))
@pytest.mark.parametrize("node,ahead,pace,left", [(A, None, 3, 0.0), (A, None, 1, 0.0), (A, 700, 3, 0.0), (A, 200, 3, 0.0)])
def test_it_leaves_from_either_orbit_within_its_money(tmp_path, monkeypatch, name, node, ahead, pace, left):
    """`None`: at the last tick at which it may begin. From leo_freeflyer none may leave any more: test_where_a_hundred_stations_burn_its_fuel_it_does_not_start."""
    a, b = WINDOWS[name]
    way = SPECS[name]["either"][node]
    if ahead and a - ahead > way["start_by"]:
        pytest.skip("later than it may begin")
    begin = a - ahead if ahead else SPECS[name]["either"][node]["start_by"] - 15
    w, c, led = world(tmp_path, monkeypatch, begin - 90, name, pace=pace, fuel_there=left)
    grow = c.growth._expedition
    monkeypatch.setattr(c.growth, "_expedition", lambda v: grow(v) if v.tick >= begin else None)          # its landing on the stand was passed long ago
    w.debris[A if node == B else B] = 25.0
    if node == A:
        w.dodging = 0.0405
        c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
    while w.tick < b + 20:
        run(c, 1)
    e, used, g = led.get("expeditions")[0], led.get("mission_spend")[name], GRANTS[name]
    print(name, node, ahead, pace, left, "sent", e.get("sent"), used, "since", e["since"])
    assert led.get(startnode.KEY)[name] == node and begin <= e["since"] <= max(begin, a - way["ahead_ticks"][1]) + 75 and a - 15 <= e["sent"] <= b + 10
    assert used["ships"] == 1 and used["tankers"] <= g["tankers"] and used["usd"] <= g["max_usd"]


@pytest.mark.parametrize("name", ["methane-78", "methane-73"])
def test_where_a_hundred_stations_burn_its_fuel_it_does_not_start(tmp_path, monkeypatch, name):
    """leo_freeflyer comes first in the plan and is open. With leo_return shut as well nothing is bought at all."""
    begin = min(x["start_by"] for x in SPECS[name]["either"].values()) - 180
    w, c, led = world(tmp_path, monkeypatch, begin, name)
    c.cfg["propellant_per_station_tick"] = 0.0405            # one yard stands for nine stations, eleven for a hundred
    w.asm.update({f"more{i}": w._asm(f"more{i}", f"yd-8{i}", B, "a") for i in range(10)})
    w.debris[A] = 25.0
    run(c, 25)
    assert not led.get("mission_spend") and not led.get("expeditions")
    assert any("would burn 45 t of its fuel" in r for (r,) in led.db.execute("select reason from notes"))
    c.look()
    assert led.get(startnode.KEY)[name] == B                 # all shut: the first of the plan, and the planner holds it
    w.debris[A] = 0.0
    c.api._snap = (0.0, None); w.advance(6); c.look()
    assert led.get(startnode.KEY)[name] == A


@pytest.mark.parametrize("name", list(WINDOWS))
def test_too_late_for_its_fuel_nothing_is_bought(tmp_path, monkeypatch, name):
    w, c, led = world(tmp_path, monkeypatch, max(x["start_by"] for x in SPECS[name]["either"].values()) + 5, name)
    run(c, 60)
    assert not led.get("mission_spend") and not led.get("expeditions")


def test_the_choice_follows_the_debris_until_the_first_lift_and_then_stays(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 166_300, "methane-74")
    monkeypatch.setattr(c, "_grow", lambda *a, **k: None)
    at = lambda: (c.look(), c.cfg["expeditions"][0]["from"], c.cfg["expeditions"][0]["ahead_ticks"])[1:]
    ways = SPECS["methane-74"]["either"]
    c.cfg["propellant_per_station_tick"] = 0.0405           # few stations at either: else leo_freeflyer is never chosen
    assert at() == (B, ways[B]["ahead_ticks"])
    w.debris[B] = 16.0                                      # over the limit for a ship under a yard
    c.api._snap = (0.0, None); w.advance(6)
    assert at() == (A, ways[A]["ahead_ticks"])
    w.debris[A] = 16.0; w.advance(6)
    assert at()[0] == A                                     # both shut: the last choice stands, the gates hold it
    w.debris[B] = 0.0; w.advance(6)
    assert at()[0] == B                                     # the first one is preferred as soon as it is open
    led.set("expeditions", [{"id": "f1", "name": "methane-74", "rocket": "mx-74", "label": "mx-74", "kits": [], "since": w.tick, "tries": {}}])
    w.debris.update({B: 25.0, A: 0.0}); w.advance(6)
    assert at()[0] == B                                     # its kit is there
    led.set("expeditions", []); led.set("lifts", [{"name": "f9", "expedition": "methane-74"}])
    assert startnode.started(led, "methane-74")
    c.cfg["expeditions"][0]["from"] = A                     # a restart reads the plan afresh; the ledger knows better
    assert at()[0] == B


def test_a_mission_begun_by_the_version_before_stays_where_it_is(tmp_path, monkeypatch):
    """That version knew only leo_return and noted no choice. The new one goes live while the fuel is collected."""
    name = "methane-73"; a, b = WINDOWS[name]
    w, c, led = world(tmp_path, monkeypatch, 165_440, name)
    w.dodging = 0.0405
    c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
    way = SPECS[name]["either"][A]
    c.cfg["expeditions"][0].update(way, **{"from": A, "either": {A: way}})
    while w.tick < 165_600:
        run(c, 1)
    assert led.get("mission_spend")[name]["tankers"] >= 3
    led.set(startnode.KEY, {})
    c.cfg["expeditions"] = [copy.deepcopy(SPECS[name])]                 # the plan of this version: leo_freeflyer first, and it is open
    while w.tick < b + 20:
        run(c, 1)
    e = led.get("expeditions")[0]
    assert led.get(startnode.KEY)[name] == A and a - 15 <= e["sent"] <= b + 10 and led.get("mission_spend")[name]["tankers"] <= 22


@pytest.mark.parametrize("entry,lift,node", [({"storing": A}, None, A), ({"storing": B}, None, B), (None, {"dest": A}, A), (None, {"dest": B}, B), ({}, None, A)])
def test_where_it_was_begun(tmp_path, monkeypatch, entry, lift, node):
    w, c, led = world(tmp_path, monkeypatch, 165_440, "methane-73")
    if entry is not None:
        led.set("expeditions", [{"id": "f1", "name": "methane-73", "rocket": "mx-73", "label": "mx-73", "kits": [], "since": 165_400, "tries": {}, **entry}])
    if lift:
        led.set("lifts", [{"name": "f9", "expedition": "methane-73", **lift}])
    startnode.choose(c.look(), led)
    assert c.cfg["expeditions"][0]["from"] == node == led.get(startnode.KEY)["methane-73"]


@pytest.mark.parametrize("zero", [True, False])
def test_a_ship_without_an_approval_does_not_stand_in_the_way(tmp_path, monkeypatch, zero):
    """Tick 165,414: methane-56 had a window, an open node and no approval; it was refused every round, and the ship behind it was never offered."""
    w, c, led = world(tmp_path, monkeypatch, 165_440, "methane-73")
    c.review_growth, c.cfg["propellant_per_station_tick"] = True, 0.0405          # few stations: among a hundred its fuel may not be stored
    first = dict(copy.deepcopy(SPECS["methane-73"]), name="methane-56", labels={"mn_seed_v3": "mn-parts-s-1056"}, vessel=dict(SPECS["methane-73"]["vessel"], label="mx-56"))
    c.cfg["expeditions"].insert(0, first)
    grant = GRANTS["methane-56"]
    assert grant["ships"] == 0
    c.cfg["approved_missions"] = dict(c.cfg["approved_missions"], **{"methane-56": grant if zero else dict(GRANTS["methane-73"])})
    led.set("landing_proven", {"methane-56": True, "methane-73": True})
    monkeypatch.setattr(evidence, "ready", lambda *a, **k: (True, ""))
    run(c, 40)
    assert ("methane-56" in (led.get("mission_spend") or {})) is (not zero)
    assert not zero or led.get("mission_spend")["methane-73"]["ships"] == 1


FLOWN = {"moon-mine-3", "moon-mine-4", "moon-mine-5", *(f"ast-mine-{i}" for i in range(1, 7)), *(f"methane-{i}" for i in (1, 4, 5, 7, 9, 13, 14, 18, 25, 26, 38, 40, 41, 42, 44, 54, 67, 69, 70, 84, 92))}
OPEN = {"methane-100", "methane-102", "methane-103", "methane-104", "methane-106", "methane-107", "methane-95", "methane-97", "methane-98", "methane-99"}           # what may still be bought, each named to the operator; methane-57 stayed approved for hours because nobody kept this list


def test_only_these_ships_can_still_be_bought():
    can = {n for n, g in LIVE["approved_missions"].items() if g["ships"]}
    assert can - FLOWN == OPEN, can - FLOWN
    assert all(LIVE["mandate"]["max_usd"] >= sum(LIVE["approved_missions"][n]["max_usd"] for n in LIVE["mandate"]["counts"]) for _ in (0,))


@pytest.mark.parametrize("name", sorted(OPEN))
def test_every_guess_of_a_ship_that_may_be_bought_is_accepted_in_the_real_book(name):
    """methane-83 went live at tick 171,904 with nine guesses of the shared mission "asteroid-mine" still open, and was held until its window had passed. The flight tests accept every guess themselves and cannot see that."""
    spec = next(x for x in LIVE["expeditions"] if x["name"] == name)
    assert evidence.ready(spec, M.KNOWN[spec["dest"]], evidence.BOOK) == (True, "")


@pytest.mark.parametrize("node", [A])
@pytest.mark.parametrize("pace", [1, 3])
@pytest.mark.parametrize("begin", [167_100, 167_245])
def test_the_ship_to_the_carbon_body_lands_from_an_empty_depot(tmp_path, monkeypatch, node, pace, begin):
    w, c, led = world(tmp_path, monkeypatch, begin - 90, "methane-77", pace=pace, fuel_there=0.0)
    grow = c.growth._expedition
    monkeypatch.setattr(c.growth, "_expedition", lambda v: grow(v) if v.tick >= begin else None)
    w.debris[A if node == B else B] = 25.0
    if node == A:
        w.dodging = 0.0405
        c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
    while w.tick < 168_400 and not w.landings:
        run(c, 5)
    used = led.get("mission_spend")["methane-77"]
    print("carbon", node, pace, begin, w.landings, used)
    assert [x["body"] for x in w.landings] == ["ast_c_0200"] and 167_340 <= w.landings[0]["sent"] <= 167_480 and w.tick <= 168_250
    assert used["ships"] == 1 and used["tankers"] <= 9 and used["usd"] <= 8_500_000


@pytest.mark.parametrize("node", [A])
@pytest.mark.parametrize("pace", [1, 3])
@pytest.mark.parametrize("begin", [169_760, 170_085])
def test_the_ship_to_the_last_untouched_body_lands_from_an_empty_depot(tmp_path, monkeypatch, node, pace, begin):
    w, c, led = world(tmp_path, monkeypatch, begin - 90, "methane-78", pace=pace, fuel_there=0.0)
    grow = c.growth._expedition
    monkeypatch.setattr(c.growth, "_expedition", lambda v: grow(v) if v.tick >= begin else None)
    w.debris[A if node == B else B] = 25.0
    if node == A:
        w.dodging = 0.0405
        c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
    while w.tick < 171_700 and not w.landings:
        run(c, 5)
    used = led.get("mission_spend")["methane-78"]
    print("0208", node, pace, begin, w.landings, used)
    assert [x["body"] for x in w.landings] == ["ast_c_0208"] and 170_010 <= w.landings[0]["sent"] <= 170_340 and w.tick <= 171_330
    assert used["ships"] == 1 and used["tankers"] <= 9 and used["usd"] <= 8_500_000
