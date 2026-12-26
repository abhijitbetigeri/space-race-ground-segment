"""methane-17 to ast_c_0208 and methane-18 to ast_c_0081: carbon bodies without silicon or platinum metals. Seven tankers fill either ship; the mine starts the usual way."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_mission_methane34 as Two
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book
from tools import native_ore as N

SHIP = fuel.METHANE
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ("methane-17",)}
SEVENTH = next(x for x in LIVE["expeditions"] if x["name"] == "methane-7")
UP = [dict(Two.FIRST, sent=159_060), dict(Two.FIRST, id="f-4", name="methane-4", label="mx-4", sent=159_200)]
WINDOW = {"methane-17": (159_930, 160_120)}
KELVIN = {"methane-17": 354}
BOTH = pytest.mark.parametrize("name", list(SPECS))


@pytest.fixture
def world(tmp_path, monkeypatch):
    def go(name, start, **k):
        monkeypatch.setitem(Two.SPECS, name, SPECS[name])       # the helper lets only the missions it knows act
        return Two.world(tmp_path, monkeypatch, start, SPECS[name], **dict({"flown": UP}, **k))
    return go


def flights(spec):
    load, first = depot.payload(spec), spec["not_before_tick"]
    return [(dv, t, h) for dv, t, h in routes.flights(M.KNOWN, spec, spec["from"], first, first + 400)
            if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)]


@BOTH
def test_it_is_the_design_of_methane_7_with_another_body(name):
    spec, other = SPECS[name], {"name", "evidence", "vessel", "labels", "dest", "body", "tof_hours", "not_before_tick", "max_dv_km_s", "landing_share", "mine", "max_tankers", "spare_tankers"}
    assert {k: v for k, v in spec.items() if k not in other} == {k: v for k, v in SEVENTH.items() if k not in other}
    seventh = dict(SEVENTH["mine"], refit={k: v for k, v in SEVENTH["mine"]["refit"].items() if k != "last"})         # its mine is dug out and lives on its idle machines since tick 172,700; since 173,500 idle machines are also made into banks
    assert SEVENTH["mine"]["refit"]["last"]["from"] == 173_500 and "bank" not in SEVENTH["mine"]["refit"]["last"]["jobs"] and "last" not in spec["mine"]["refit"]
    assert {k: v for k, v in spec["mine"].items() if k not in ("grades", "least_ore_t", "silos_from", "night_units", "nozzle_start", "rare_metals", "pgm_stock")} == {k: v for k, v in seventh.items() if k not in ("grades", "least_ore_t", "silos_from", "night_units", "nozzle_start", "rare_metals", "pgm_stock")}
    assert spec["mine"]["night_units"] == 2000 and SEVENTH["mine"]["night_units"] == 500      # methane-7 was bought with the size seen live
    assert not {"nozzle_start", "silos_from"} & set(spec["mine"]) and spec["max_tankers"] == 9 and spec["beside"]["cleared"] == LIVE["mandate"]["cleared"]
    labels = [x["labels"]["mn_seed_v3"] for x in LIVE["expeditions"] if (x.get("labels") or {}).get("mn_seed_v3")] + [x["vessel"]["label"] for x in LIVE["expeditions"] if x.get("vessel")]
    assert len(labels) == len(set(labels))


@BOTH
def test_the_ground_stays_below_the_limit_and_missing_ore_or_open_guesses_hold_it(name):
    spec, node = SPECS[name], M.KNOWN[SPECS[name]["body"]]
    assert KELVIN[name] - 1 < bodies.hottest_k(node) < KELVIN[name] + 1 < evidence.HOT_K
    assert not evidence.ready(spec, node, book(False, spec))[0] and evidence.ready(spec, node, book(True, spec)) == (True, "")
    there = node["ore_left_t"]
    for ore, q in spec["mine"]["least_ore_t"].items():
        assert 0.44 * there[ore] < q < 0.47 * there[ore] and f"of {ore} are left" in evidence.ready(spec, dict(node, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, spec))[1]


@BOTH
def test_every_flight_it_may_choose_still_lands_when_things_go_worse(name):
    """Counted from the rocket equation, not with the planner's forecast: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    spec = SPECS[name]
    load, seen = depot.payload(spec), []
    for dv, t, h in flights(spec):
        q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
        assert q * depot.LOX_MARGIN <= 7 * fuel.TANKER_LOAD
        after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / SHIP.ve) - SHIP.dry - load
        seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    lo, hi = WINDOW[name]
    assert len(seen) >= 20 and min(seen)[0] >= 4.0 and {t for _, t in seen} == set(range(lo, hi + 1, 10)), (len(seen), min(seen), sorted({t for _, t in seen}))


@pytest.mark.parametrize("name,start,pace", [("methane-17", 159_640, 3), ("methane-17", 159_760, 1), ("methane-17", 159_860, 3)])
def test_it_lands_within_its_limits(world, name, start, pace):
    w, c, led = world(name, start)
    w.pace = pace
    while w.tick < 161_400 and not w.landings:
        run(c, 5)
    used, (lo, hi) = Two.spent(led, name), WINDOW[name]
    print(w.landings, used)
    assert [x["body"] for x in w.landings] == [SPECS[name]["body"]] and w.landings[0]["burns_t"] >= 4.5 and lo - 5 <= w.landings[0]["sent"] <= hi + 5
    assert used["ships"] == 1 and used["tankers"] <= 9 and used["usd"] <= 8_500_000
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == [f"site:{SPECS[name]['body']}:0.0:0.0"]          # its own landing test, once


@BOTH
def test_too_late_for_its_tankers_it_is_not_bought(world, name):
    w, c, led = world(name, WINDOW[name][1] - 100)
    run(c, 120)
    assert not Two.spent(led, name)["ships"]


@BOTH
@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(flown=[dict(UP[0], lost=True, done=True)])], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(world, name, change):
    w, c, led = world(name, WINDOW[name][1] - 250, **change)
    run(c, 60)
    assert not Two.entry(led, name) and not led.get("mission_spend") and not getattr(w, "asked", [])


@BOTH
def test_a_landing_that_fails_on_the_stand_buys_nothing(world, name):
    w, c, led = world(name, WINDOW[name][1] - 250)
    w.answer = "crash"
    run(c, 60)
    assert len(w.asked) == 1 and not Two.entry(led, name) and not Two.spent(led, name)["ships"]


@BOTH
@pytest.mark.parametrize("what", ["ore", "ship"])
def test_a_body_dug_out_or_a_ship_lost_after_the_purchase_stops_it(world, name, what):
    last = WINDOW[name][1]
    w, c, led = world(name, last - 250)
    while not Two.spent(led, name)["ships"]:
        run(c, 1)
        assert w.tick < last - 140
    if what == "ore":
        body = w.asteroids[SPECS[name]["body"]]
        w.asteroids[SPECS[name]["body"]] = dict(body, commodity_reserves_t=dict(body["commodity_reserves_t"], metals=1000.0))
    else:
        Two.lose(led, "methane-4")
    while w.tick < last + 40:
        run(c, 5)
    assert not w.landings and not Two.entry(led, name).get("sent")


@pytest.mark.parametrize("name,land", [("methane-17", 160_816), ("methane-17", 160_978)])
@pytest.mark.parametrize("hull", [0.01, 0.6])
def test_the_mine_starts_with_the_least_ore_under_the_light_of_its_true_orbit(monkeypatch, name, land, hull):
    spec = SPECS[name]
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != spec["body"]), M.KNOWN[spec["body"]]]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(spec["body"], 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull})
    monkeypatch.setattr(N, "CARGO", spec["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    more, grades = {k: spec["mine"][k] for k in ("sun", "preserve", "spare")}, {o: spec["mine"]["grades"].get(o, 0.0) for o in N.ORES}
    out, _ = N.run({o: float(spec["mine"]["least_ore_t"].get(o, 0.0)) for o in N.ORES}, grades, ticks=420, units=spec["mine"]["night_units"], switch=8000, nozzles=True, dark=28, look=3, orbit=light, more=more, stop=lambda i, o: o[-1][0] >= 300)
    N.A._FLUX.clear()
    assert out[-1][0] >= 300, out[-1]
