"""methane-5 to ast_s_0092: no regolith, so the mine opens with the nozzle recipe. It may go while others are on their way."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T, test_mission_methane34 as Two
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book
from tools import native_ore as N

SHIP, NAME, BODY = fuel.METHANE, "methane-5", "ast_s_0092"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)
SCAN = {"metals": 341_263, "pgms": 369_639, "rare_earths": 409_242}      # tick 158,173, before a rival took 18,115 t
STARTS = {"metals": 153_000, "pgms": 166_000, "rare_earths": 184_000}  # the mine starts on this much
FOURTH = next(x for x in LIVE["expeditions"] if x["name"] == "methane-4")


@pytest.fixture
def world(tmp_path, monkeypatch):
    def go(start, **k):
        monkeypatch.setitem(Two.SPECS, NAME, SPEC)              # the helper lets only the missions it knows act
        return Two.world(tmp_path, monkeypatch, start, SPEC, **dict({"flown": [Two.FIRST]}, **k))
    return go


def test_it_is_the_design_of_methane_4_with_another_body():
    other = {"name", "evidence", "vessel", "labels", "dest", "body", "tof_hours", "not_before_tick", "mine"}
    assert {k: v for k, v in SPEC.items() if k not in other} == {k: v for k, v in FOURTH.items() if k not in other}
    assert SPEC["mine"]["nozzle_start"] and SPEC["mine"]["night_units"] == 500 and SPEC["max_tankers"] == 8 and SPEC["calendar"] == {"apart": 16}
    labels = [x["labels"]["mn_seed_v3"] for x in LIVE["expeditions"] if (x.get("labels") or {}).get("mn_seed_v3")] + [x["vessel"]["label"] for x in LIVE["expeditions"] if x.get("vessel")]
    assert len(labels) == len(set(labels))


def test_the_ground_stays_below_the_limit_and_missing_ore_or_open_guesses_hold_it():
    node = M.KNOWN[BODY]
    assert 344 < bodies.hottest_k(node) < 346 < evidence.HOT_K
    assert not evidence.ready(SPEC, node, book(False, SPEC))[0] and evidence.ready(SPEC, node, book(True, SPEC)) == (True, "")
    for ore, q in SPEC["mine"]["least_ore_t"].items():
        assert 0.4 * SCAN[ore] < STARTS[ore] <= 0.46 * SCAN[ore] and STARTS[ore] <= q < node["ore_left_t"][ore]
        assert f"of {ore} are left" in evidence.ready(SPEC, dict(node, ore_left_t=dict(node["ore_left_t"], **{ore: q - 1.0})), book(True, SPEC))[1]


def test_every_flight_it_may_choose_still_lands_when_things_go_worse():
    """Counted from the rocket equation, not with the planner's forecast: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    load, seen = depot.payload(SPEC), []
    for dv, t, h in routes.flights(M.KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], 159_900):
        if dv <= SPEC["max_dv_km_s"] and routes.lands(SPEC, load, h) and routes.fits(SPEC, load, dv) and routes.keeps(SPEC, load, dv, h):
            q = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
            assert q * depot.LOX_MARGIN <= 7 * fuel.TANKER_LOAD                  # one tanker of the eight is left over
            after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / SHIP.ve) - SHIP.dry - load
            seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    assert len(seen) > 500 and min(seen)[0] >= 4.0 and max(t for _, t in seen) >= 159_870, (len(seen), min(seen), max(t for _, t in seen))


@pytest.mark.parametrize("start,pace", [(159_240, 1), (159_260, 3), (159_400, 3)])
def test_it_lands_within_its_limits_while_others_are_on_their_way(world, start, pace):
    w, c, led = world(start)
    w.pace = pace
    while w.tick < 160_500 and not w.landings:
        run(c, 5)
    used = Two.spent(led, NAME)
    print(w.landings, used)
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= start + 330
    assert used["ships"] == 1 and used["tankers"] <= 8 and used["usd"] <= 7_500_000
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == [f"site:{BODY}:0.0:0.0"]          # its own landing test, once


@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(flown=[dict(Two.FIRST, lost=True, done=True)])], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(world, change):
    w, c, led = world(159_260, **change)
    run(c, 60)
    assert not Two.entry(led, NAME) and not led.get("mission_spend") and not getattr(w, "asked", [])


def test_a_landing_that_fails_on_the_stand_buys_nothing(world):
    w, c, led = world(159_260)
    w.answer = "crash"
    run(c, 60)
    assert len(w.asked) == 1 and not Two.entry(led, NAME) and not Two.spent(led, NAME)["ships"]


def test_a_rival_who_empties_the_body_stops_it_before_it_leaves(world):
    w, c, led = world(159_260)
    while not Two.spent(led, NAME)["ships"]:
        run(c, 1)
        assert w.tick < 159_500
    body = w.asteroids[BODY]
    w.asteroids[BODY] = dict(body, commodity_reserves_t=dict(body["commodity_reserves_t"], metals=1000.0))
    while w.tick < 159_950:
        run(c, 5)
    assert not w.landings and not Two.entry(led, NAME).get("sent")


@pytest.mark.parametrize("land,ticks", [(159_720, 330), (159_950, 420), (160_170, 330)])
@pytest.mark.parametrize("hull,opens", [(0.12, True), (0.6, True), (0.12, False)])
def test_the_mine_starts_with_the_least_ore_on_its_true_orbit_and_the_usual_start_would_not(monkeypatch, land, ticks, hull, opens):
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != BODY), M.KNOWN[BODY]]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(BODY, 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    more = {k: SPEC["mine"][k] for k in ("sun", "preserve", "spare", "nozzle_start") if opens or k != "nozzle_start"}
    grades = {o: SPEC["mine"]["grades"].get(o, 0.0) for o in N.ORES}
    out, _ = N.run({o: float(STARTS.get(o, 0.0)) for o in N.ORES}, grades, ticks=ticks, units=500, switch=8000, nozzles=True, dark=28, look=3, orbit=light, more=more, stop=lambda i, o: o[-1][0] >= 300)
    N.A._FLUX.clear()
    assert out[-1][0] >= 300 if opens else out[-1][0] < 10, out[-1]
