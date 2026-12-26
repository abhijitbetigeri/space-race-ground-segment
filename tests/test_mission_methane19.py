"""methane-19 to ast_s_0116: a short flight, so that rivals have less time. At most seven tankers fill it, and it leaves only while no ore is missing."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, mandate, routes
from tests import measured_world as M, test_mission_methane34 as Two
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book
from tools import native_ore as N

SHIP, NAME, BODY = fuel.METHANE, "methane-19", "ast_s_0116"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)
NODE = M.KNOWN[BODY]
FOURTH = next(x for x in LIVE["expeditions"] if x["name"] == "methane-4")
STARTS = {"metals": 74_000, "pgms": 60_000, "rare_earths": 77_000, "regolith": 95_000, "silicon": 99_000}      # 45% of the ore: the mine starts on this much
GRADES = {"metals": 1.08, "pgms": 0.88, "rare_earths": 1.13, "regolith": 1.39, "silicon": 1.44}
UP = [dict(Two.FIRST, sent=159_060), dict(Two.FIRST, id="f-4", name="methane-4", label="mx-4", sent=159_200)]


@pytest.fixture
def world(tmp_path, monkeypatch):
    def go(start, **k):
        monkeypatch.setitem(Two.SPECS, NAME, SPEC)              # the helper lets only the missions it knows act
        return Two.world(tmp_path, monkeypatch, start, SPEC, **dict({"flown": UP}, **k))
    return go


def flights(spec, last=160_420):
    load = depot.payload(spec)
    return [(dv, t, h) for dv, t, h in routes.flights(M.KNOWN, spec, spec["from"], spec["not_before_tick"], last)
            if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)]


def test_it_is_the_design_of_methane_4_with_another_body():
    other = {"name", "evidence", "vessel", "labels", "dest", "body", "tof_hours", "not_before_tick", "max_dv_km_s", "landing_share", "mine", "max_tankers"}
    assert {k: v for k, v in SPEC.items() if k not in other} == {k: v for k, v in FOURTH.items() if k not in other}
    assert "nozzle_start" not in SPEC["mine"] and SPEC["max_tankers"] == 7 and SPEC["calendar"] == {"apart": 16} and SPEC["max_dv_km_s"] <= FOURTH["max_dv_km_s"] and "after" not in SPEC
    labels = [x["labels"]["mn_seed_v3"] for x in LIVE["expeditions"] if (x.get("labels") or {}).get("mn_seed_v3")] + [x["vessel"]["label"] for x in LIVE["expeditions"] if x.get("vessel")]
    assert len(labels) == len(set(labels)) and SPEC["beside"]["cleared"] == LIVE["mandate"]["cleared"]


def test_the_ground_stays_below_the_limit_and_missing_ore_or_open_guesses_hold_it():
    assert 338 < bodies.hottest_k(NODE) < 341 < evidence.HOT_K
    assert not evidence.ready(SPEC, NODE, book(False, SPEC))[0] and evidence.ready(SPEC, NODE, book(True, SPEC)) == (True, "")
    there = NODE["ore_left_t"]
    for ore, q in SPEC["mine"]["least_ore_t"].items():
        assert 0.44 * there[ore] < STARTS[ore] < 0.47 * there[ore] and there[ore] - 1 <= q <= there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(NODE, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, SPEC))[1]


def test_every_flight_it_may_choose_still_lands_when_things_go_worse():
    """Counted from the rocket equation, not with the planner's forecast: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    load, seen = depot.payload(SPEC), []
    for dv, t, h in flights(SPEC):
        q = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
        assert q * depot.LOX_MARGIN <= 7 * fuel.TANKER_LOAD
        after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / SHIP.ve) - SHIP.dry - load
        seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    assert len(seen) >= 30 and min(seen)[0] >= 4.0 and {t for _, t in seen} >= set(range(160_220, 160_301, 20)), (len(seen), min(seen), sorted({t for _, t in seen}))


def test_the_hydrogen_mission_to_the_same_body_can_no_longer_buy_a_ship():
    """ast-mine-7 had a passed check and accepted guesses, so the standing approval would have paid for a second ship to this body."""
    old = next(x for x in LIVE["expeditions"] if x["name"] == "ast-mine-7")
    assert old["body"] == BODY and LIVE["approved_missions"]["ast-mine-7"]["ships"] == 0
    open_ = {k: v for k, v in LIVE["approved_missions"].items() if k != "ast-mine-7"}
    book_ = {"ast-mine-7": {"passed": True, "spec": mandate.digest(old), "tick": 157_226}}
    assert mandate.grant({}, dict(LIVE, approved_missions=open_), "ast-mine-7", 160_000, book=book_)[0]             # what it would get without the line
    assert mandate.grant({}, LIVE, "ast-mine-7", 160_000, book=book_)[0] is None


@pytest.mark.parametrize("start,pace,tankers", [(159_720, 3, 7), (159_860, 1, 7), (159_920, 1, 7), (159_960, 3, 7), (159_980, 1, 7), (159_960, 1, 6)])
def test_it_lands_within_its_limits_even_a_tanker_short(world, monkeypatch, start, pace, tankers):
    monkeypatch.setitem(SPEC, "max_tankers", tankers)
    w, c, led = world(start)
    w.pace = pace
    while w.tick < 160_900 and not w.landings:
        run(c, 5)
    used = Two.spent(led, NAME)
    print(w.landings, used)
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["burns_t"] >= 4.5 and 160_195 <= w.landings[0]["sent"] <= 160_325 and w.landings[0]["down"] <= 160_540
    assert used["ships"] == 1 and used["tankers"] <= 7 and used["usd"] <= 7_500_000
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == [f"site:{BODY}:0.0:0.0"]          # its own landing test, once


def test_too_late_for_its_tankers_it_is_not_bought(world):
    w, c, led = world(160_250)
    run(c, 120)
    assert not Two.spent(led, NAME)["ships"]


@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(flown=[dict(UP[0], lost=True, done=True)])], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(world, change):
    w, c, led = world(159_900, **change)
    run(c, 60)
    assert not Two.entry(led, NAME) and not led.get("mission_spend") and not getattr(w, "asked", [])


def test_a_landing_that_fails_on_the_stand_buys_nothing(world):
    w, c, led = world(159_900)
    w.answer = "crash"
    run(c, 60)
    assert len(w.asked) == 1 and not Two.entry(led, NAME) and not Two.spent(led, NAME)["ships"]


@pytest.mark.parametrize("what", ["ore", "ship"])
def test_a_body_dug_out_or_a_ship_lost_after_the_purchase_stops_it(world, what):
    w, c, led = world(159_900)
    while not Two.spent(led, NAME)["ships"]:
        run(c, 1)
        assert w.tick < 160_100
    if what == "ore":
        body = w.asteroids[BODY]
        w.asteroids[BODY] = dict(body, commodity_reserves_t=dict(body["commodity_reserves_t"], metals=body["commodity_reserves_t"]["metals"] - 5.0))      # five tonnes are enough
    else:
        Two.lose(led, "methane-4")
    while w.tick < 160_450:
        run(c, 5)
    assert not w.landings and not Two.entry(led, NAME).get("sent")


@pytest.mark.parametrize("land", [160_450, 160_540])
@pytest.mark.parametrize("hull", [0.01, 0.6])
def test_the_mine_starts_with_the_least_ore_under_the_light_of_its_true_orbit(monkeypatch, land, hull):
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != BODY), NODE]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(BODY, 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    more, grades = {k: SPEC["mine"][k] for k in ("sun", "preserve", "spare")}, {o: GRADES.get(o, 0.0) for o in N.ORES}
    out, _ = N.run({o: float(STARTS.get(o, 0.0)) for o in N.ORES}, grades, ticks=420, units=500, switch=8000, nozzles=True, dark=28, look=3, orbit=light, more=more, stop=lambda i, o: o[-1][0] >= 300)
    N.A._FLUX.clear()
    assert out[-1][0] >= 300, out[-1]
