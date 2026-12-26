"""What a supply flight brings for the stations is not the waiting ship's. On 24 December f1232 brought 54 t of oxygen to leo_freeflyer; methane-18's
ship counted them as its own, nothing seemed to be missing, its last tanker brought 0.8 t of silicon alone, and it missed ast_c_0081."""
from types import SimpleNamespace

import pytest

from company import depot, fuel
from company.ledger import Ledger
from tests.test_mission_methane34 import FIRST, FOURTH, entry, run, spent, world

NODE = "leo_freeflyer"


def stations(v, led, node):
    return depot.claims(v, led, node)[None]


def for_ship(v, led, spec, e, node):
    own, free = depot.for_ship(v, led, spec, e, node)
    return {c: own[c] + free[c] for c in own}


def view(tick, lox=60.0, lh2=0.0, n=100, ships=()):
    there, up = {"lox": lox, "lh2": lh2}, {s["label"]: s for s in ships}
    return SimpleNamespace(tick=tick, cfg={"propellant_per_station_tick": 0.0045}, at=lambda node, *a: [None] * n, asm=up.get, stock=lambda node, c: there.get(c, 0.0))


def flight(n=1, **more):
    return dict({"n": n, "name": f"f{n}", "rocket": f"lift-{n}", "dest": NODE, "supply": True, "cargo": {"lox": 54.0, "structural_parts": 0.3}}, **more)


@pytest.fixture
def led(tmp_path):
    return Ledger(tmp_path / "l.db")


def test_it_is_the_stations_and_shrinks_as_they_burn_it(led):
    depot.arrived(view(1000), led, flight())
    assert stations(view(1000), led, NODE)["lox"] == 54.0 and stations(view(1040), led, NODE)["lox"] == pytest.approx(36.0)
    assert stations(view(1120), led, NODE)["lox"] == 0.0 and stations(view(1000), led, "leo_return")["lox"] == 0.0
    depot.arrived(view(1040), led, flight(2))                                        # the second lies on top of what is left of the first
    assert stations(view(1040), led, NODE)["lox"] == pytest.approx(90.0) and stations(view(1140), led, NODE)["lox"] == pytest.approx(45.0)


def test_what_a_ship_shares_of_the_flight_stays_the_ships(led):
    depot.arrived(view(1000), led, flight(cargo={"lox": 50.0, "lh2": 4.0}, feeds={"id": "x", "cargo": {"lox": 20.0, "lh2": 4.0}}))
    assert stations(view(1000), led, NODE) == {"lh2": 0.0, "lox": 30.0}


def test_without_a_record_or_a_ship_that_waits_all_of_it_is_free(led):
    x = {"id": "x", "name": "m", "tankers": 1}
    assert depot.for_ship(view(1000), led, {"max_tankers": 7}, x, NODE)[1]["lox"] == 60.0
    depot.arrived(view(1000), led, flight(supply=False, feeds={"id": "gone", "cargo": {"lox": 54.0}}))          # its ship has left or was lost
    assert depot.for_ship(view(1000), led, {"max_tankers": 7}, x, NODE)[1]["lox"] == 60.0 and stations(view(1000), led, NODE)["lox"] == 0.0


def pair(led, tick=1000, lox=80.0, lch4=20.0, a=None, b=None, **more):
    """Two ships at the depot. The second one's tanker has just brought 40 t of oxygen and 11 t of methane."""
    rows = [dict({"id": "x", "name": "m1", "rocket": "r1", "label": "r1", "window": [5.5, 1100, 4000], "reserve": {"lox": 200.0, "lch4": 60.0}, "tankers": 2}, **(a or {})),
            dict({"id": "y", "name": "m2", "rocket": "r2", "label": "r2", "window": [5.5, 1200, 4000], "reserve": {"lox": 200.0, "lch4": 60.0}, "tankers": 2}, **(b or {}))]
    led.set("expeditions", rows)
    v = view(tick, ships=[{"label": "r1", "node_id": NODE, "fuel_lox_t": 0.0, "fuel_lch4_t": 0.0}, dict({"label": "r2", "node_id": NODE, "fuel_lox_t": 0.0, "fuel_lch4_t": 0.0}, **more)])
    v.cfg["expeditions"], there = [{"name": "m1", "max_tankers": 9}, {"name": "m2", "max_tankers": 9}], {"lox": lox, "lch4": lch4}
    v.stock = lambda node, c: there.get(c, 0.0)
    if not led.get("fuel_in"):
        depot.arrived(v, led, flight(supply=False, feeds={"id": "y", "cargo": {"lox": 40.0, "lch4": 11.0, "silicon": 0.8}}))
    return [depot.for_ship(v, led, {"max_tankers": 9}, e, NODE) for e in rows]


def test_a_tankers_load_is_its_ships_and_the_rest_is_free_for_all(led):
    (own1, free1), (own2, free2) = pair(led)
    assert own1["lox"] == own1["lch4"] == 0.0 and own2["lox"] == 40.0 and own2["lch4"] == 11.0
    assert free1 == free2 and free1["lox"] == 40.0 and free1["lch4"] == 9.0


def test_what_is_aboard_or_beyond_its_need_is_no_longer_kept_for_it(led):
    assert pair(led, lox=40.0, fuel_lox_t=30.0)[1][0]["lox"] == pytest.approx(10.0)
    assert pair(led, b={"reserve": {}})[1][0]["lox"] == 0.0 and pair(led, b={"reserve": {}})[0][1]["lox"] == 80.0       # it is full
    assert pair(led, b={"reserve": {}, "window": None})[1][0]["lox"] == 40.0                                          # it looks for another flight: kept


def test_when_some_is_lost_nobody_is_promised_more_than_there_is(led):
    (own1, free1), (own2, free2) = pair(led, lox=30.0)
    assert own1["lox"] == 0.0 and own2["lox"] == 30.0 and free1["lox"] == free2["lox"] == 0.0


def test_ships_that_left_are_dropped_from_the_record(led):
    pair(led)
    led.set("expeditions", [dict(e, sent=1001) if e["id"] == "y" else e for e in led.get("expeditions")])
    depot.arrived(view(1010), led, flight(2, supply=False, feeds={"id": "x", "cargo": {"lox": 10.0}}))
    assert [r["for"] for r in led.get("fuel_in")] == ["x"]


def test_it_counts_in_the_very_look_in_which_it_is_seen_up_and_only_once(led):
    f, up = flight(), {"label": "lift-1", "node_id": NODE, "in_transit": False}
    led.set("flight", f)
    assert stations(view(1000, ships=[dict(up, in_transit=True, node_id=None)]), led, NODE)["lox"] == 0.0
    assert stations(view(1000, ships=[up]), led, NODE)["lox"] == 54.0
    led.set("flight", dict(f, **{"in": 1000}))
    depot.arrived(view(1000), led, f)
    assert stations(view(1000, ships=[up]), led, NODE)["lox"] == 54.0


@pytest.mark.parametrize("sent,on_way,mine", [(3, False, 6.0), (7, True, 6.0), (7, False, 60.0)])
def test_only_a_ship_that_gets_no_other_tanker_may_take_it(led, sent, on_way, mine):
    depot.arrived(view(1000), led, flight())
    if on_way:
        led.set("flight", flight(9, supply=False, feeds={"id": "x", "cargo": {"lch4": 12.0}}))
    got = for_ship(view(1000), led, {"max_tankers": 7}, {"id": "x", "name": "m", "tankers": sent}, NODE)
    assert got["lox"] == pytest.approx(mine) and set(got) == set(fuel.FUELS)


def asked(tmp_path, monkeypatch, theirs):
    """Tonnes of oxygen the ship says are missing, with 54 t in the depot that a supply flight brought (`theirs`) or that nobody claims."""
    w, c, led = world(tmp_path, monkeypatch, 159_000, FOURTH, flown=[FIRST])
    w.pace = 3
    while not (entry(led, "methane-4").get("window") and entry(led, "methane-4").get("fuel_tick")):
        run(c, 1)
        assert w.tick < 159_100
    monkeypatch.setattr(w, "dodging", 0.0)
    w.inv[NODE]["lox"] = 54.0
    if theirs:
        led.set("fuel_in", [{"for": None, "flight": "f1232", "node": NODE, "tick": w.tick, "cargo": {"lox": 54.0}}])
    run(c, 1)
    e = entry(led, "methane-4")
    return e["short"].get("lox", 0.0) + sum((f.get("feeds") or {}).get("cargo", {}).get("lox", 0.0) for f in c.flight.flights() if "in" not in f)


def test_the_ship_asks_for_the_oxygen_that_is_not_its_own(tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        without = asked(tmp_path / "a", m, False)
    with monkeypatch.context() as m:
        theirs = asked(tmp_path / "b", m, True)
    print("missing", without, "with the stations' oxygen left out", theirs)
    assert 45.0 < theirs - without <= 54.5


def test_a_ship_is_filled_by_its_own_tankers_although_a_supply_flight_comes_in_between(tmp_path, monkeypatch):
    """The service as it runs, with a supply flight of 54.3 t of oxygen bought once the ship has had two tankers."""
    w, c, led = world(tmp_path, monkeypatch, 159_000, FOURTH, flown=[FIRST])
    w.pace, bought, seen = 3, False, []
    while w.tick < 160_100 and not w.landings:
        if not bought and spent(led, "methane-4")["tankers"] >= 2:
            c.flight.approve(c.look(), {"rocket": "lifter_heavy_v1", "kits": [], "cargo": {"lox": 54.3}, "dest": NODE, "port": "earth_cape_canaveral", "azimuth": 90.0,
                                        "cost": 6e5, "reason": "Supply flight to leo_freeflyer: test", "repair_supply": True})
            bought = True
        run(c, 1)
        e = entry(led, "methane-4")
        if led.get("fuel_in") and not e.get("sent"):
            v = c.look()
            seen.append((v.tick, v.stock(NODE, "lox"), stations(v, led, NODE)["lox"], for_ship(v, led, FOURTH, e, NODE)["lox"]))
    print(w.landings, spent(led, "methane-4"), led.get("fuel_in"), seen[:3])
    assert bought and [r["cargo"]["lox"] for r in led.get("fuel_in")][:1] == [54.3] and any(s > 0 and mine < stock for _, stock, s, mine in seen)
    assert [x["body"] for x in w.landings] == [FOURTH["dest"]] and w.landings[0]["burns_t"] >= 4.5 and spent(led, "methane-4")["tankers"] <= 8 and spent(led, "methane-4")["usd"] <= 7_500_000
