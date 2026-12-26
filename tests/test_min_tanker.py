"""A ship that can already leave gets no lift for a few hundred kilos; one that cannot gets it, however small."""
import pytest

from company import depot, routes
from tests.test_company import run
from tests.test_mission_methane34 import FIRST, FOURTH, entry, spent, world

WINDOW = [5.577, 159_220, 4000]             # as methane-4 stood at tick 159,173 on 24 December, when $0.8M went for 0.1 t
ABOARD, ON_WAY = {"lox": 234.5, "lch4": 65.7}, {"lox": 27.0, "lch4": 7.6}


def small(short, aboard=ABOARD, on_way=ON_WAY, spec=FOURTH, window=WINDOW):
    return depot.needless(spec, {"window": window}, {f"fuel_{c}_t": q for c, q in aboard.items()}, short, on_way, 159_173)


def test_the_lift_of_24_december_is_not_bought_again():
    assert small({"lch4": 0.1}) and small({"lox": 3.0, "lch4": 1.9})
    assert not small({"lox": 3.0, "lch4": 2.0})                              # five tonnes are worth it


def test_a_ship_that_cannot_leave_gets_any_amount():
    assert not small({"lch4": 0.1}, on_way={})                               # what is aboard alone is not enough
    assert not small({"lch4": 0.1}, aboard=dict(ABOARD, lch4=60.0))
    assert not small({"lch4": 0.1}, window=None) and not small({"lch4": 0.1}, aboard={"lox": 234.5})        # unknown: as before


def test_the_line_is_the_landing_reserve_itself():
    """Just above what `refused` asks nothing is bought, just below it is."""
    seen = set()
    for i in range(60):
        fine = 70.0 + 0.1 * i
        tanks = {"lox": 262.0, "lch4": fine}
        free = not routes.refused(FOURTH, depot.payload(FOURTH), 5.577, 4000, {f"fuel_{c}_t": q * (depot.math.exp(-0.00002 * 47) if c == "lch4" else 1) for c, q in tanks.items()})
        assert small({"lch4": 0.1}, aboard=tanks, on_way={}) is free
        seen.add(free)
    assert seen == {True, False}


@pytest.mark.parametrize("short,fine,lift", [({"lch4": 0.1}, 73.3, False), ({"lch4": 0.1}, 66.0, True), ({"lox": 6.0, "lch4": 1.5}, 73.3, True)])
def test_the_planner_asks_it(tmp_path, monkeypatch, short, fine, lift):
    w, c, led = world(tmp_path, monkeypatch, 159_066, FOURTH, flown=[FIRST])
    while not entry(led, "methane-4") or not w._find("mx-4"):
        run(c, 1)
        assert w.tick < 159_150
    led.set("lifts", [])
    led.set("flight", None)
    ship = w._find("mx-4")
    ship.update(fuel_lox_t=261.5, fuel_lch4_t=fine)
    w.inv["leo_freeflyer"].update(avionics=70.0, structural_parts=2000.0, silicon=5.0)
    led.set("expeditions", [dict(e, short=short, fuel_tick=w.tick, window=[5.577, w.tick + 47, 4000], tankers=5) if e["name"] == "methane-4" else e for e in led.get("expeditions")])
    v = c.look()
    v.tick = w.tick
    led.set("expeditions", [dict(e, fuel_tick=v.tick, window=[5.577, v.tick + 47, 4000]) if e["name"] == "methane-4" else e for e in led.get("expeditions")])
    plan = c.growth._tanker(v)
    assert bool(plan) is lift, plan


@pytest.mark.parametrize("start,pace", [(159_066, 1), (159_066, 3)])
def test_no_lift_is_bought_for_a_ship_that_is_ready(tmp_path, monkeypatch, start, pace):
    w, c, led = world(tmp_path, monkeypatch, start, FOURTH, flown=[FIRST])
    w.pace, bought, real = pace, [], depot.tanker
    monkeypatch.setattr(depot, "tanker", lambda short, *a, **k: (lambda q: (bought.append((dict(short), q)) if q else None, q)[1])(real(short, *a, **k)))
    while w.tick < 160_100 and not w.landings:
        run(c, 5)
    print(bought, spent(led, "methane-4"))
    assert w.landings and w.landings[0]["burns_t"] >= 4.5 and spent(led, "methane-4")["tankers"] <= 8
