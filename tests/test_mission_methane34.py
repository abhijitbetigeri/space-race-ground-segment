"""methane-3 to ast_s_0202 and methane-4 to ast_m_0181: two methane ships that may go while the first one is still on its way."""
import copy
import json
import math

import pytest

from company import answer, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book
from tools import native_ore as N

SHIP = fuel.METHANE
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ("methane-3", "methane-4")}
THIRD, FOURTH = SPECS["methane-3"], SPECS["methane-4"]
BOTH = pytest.mark.parametrize("spec", [THIRD, FOURTH], ids=list(SPECS))
GRANT = {"ships": 1, "tankers": 8, "max_usd": 7_500_000, "share_supply": False, "kits": ["mn_seed_v3"]}
GRADES = {"ast_s_0202": {"metals": 1.11, "pgms": 0.90, "rare_earths": 1.17, "regolith": 1.43, "silicon": 1.49},
          "ast_m_0181": {"metals": 2.48, "pgms": 2.65, "rare_earths": 2.04, "regolith": 0.83}}
FIRST = {"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_930, "tries": {}, "sent": 159_070}
OLD = [{"id": "o-1", "name": "moon-mine-2", "rocket": "o1", "label": "o1", "kits": [], "since": 1, "tries": {}, "done": True, "worn": True},
       {"id": "o-2", "name": "ast-mine-3", "rocket": "o2", "label": "o2", "kits": [], "since": 1, "tries": {}, "done": True, "lost": True}]


def world(tmp_path, monkeypatch, start, *specs, flown=(), granted=True, accepted=True):
    monkeypatch.setattr(M, "MeasuredWorld", T.World)
    out = evidence.BOOK
    for s in specs:
        monkeypatch.setattr(evidence, "BOOK", out)
        out = book(accepted, s)
    monkeypatch.setattr(evidence, "BOOK", out)
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=copy.deepcopy(list(specs)), approved_missions={s["name"]: GRANT for s in specs} if granted else {}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    real = c.expedition._one
    monkeypatch.setattr(c.expedition, "_one", lambda v, e: real(v, e) if e["name"] in SPECS else None)       # the others are only entries here
    led.set("expeditions", copy.deepcopy([*OLD, *flown]))
    led.set("stand_tries", {})
    old = tmp_path / "ship_answer.json"         # the worn ship in OLD was answered for long ago; a new one is not
    old.write_text(json.dumps({"covers": ["moon-mine-2"], "words": "a test", "at": "tick 1"}))
    monkeypatch.setattr(answer, "FILE", old)
    return w, c, led


def entry(led, name):
    return next((e for e in led.get("expeditions") or [] if e["name"] == name), {})


def spent(led, name):
    return (led.get("mission_spend") or {}).get(name) or {"ships": 0, "tankers": 0, "usd": 0.0}


def lose(led, name="methane-1"):
    """A ship of any kind is written off."""
    led.set("expeditions", [dict(e, lost=True, done=True) if e["name"] == name else e for e in led.get("expeditions")])


@BOTH
def test_guesses_hold_it_until_a_person_takes_them_and_missing_ore_always(spec):
    node = M.KNOWN[spec["dest"]]
    ok, why = evidence.ready(spec, node, book(False, spec))
    assert not ok and "rosier" not in why and "(guessed)" in why and evidence.ready(spec, node, book(True, spec)) == (True, "")
    there = node["ore_left_t"]
    for ore, q in spec["mine"]["least_ore_t"].items():
        assert 0.3 * there[ore] < q < 0.6 * there[ore] and f"of {ore} are left" in evidence.ready(spec, dict(node, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, spec))[1]


@BOTH
@pytest.mark.parametrize("granted,accepted", [(False, True), (True, False)])
def test_without_the_money_or_the_guesses_nothing_is_bought(tmp_path, monkeypatch, spec, granted, accepted):
    w, c, led = world(tmp_path, monkeypatch, 158_760, spec, flown=[FIRST], granted=granted, accepted=accepted)
    run(c, 40)
    assert not entry(led, spec["name"]) and not led.get("mission_spend") and not getattr(w, "asked", [])


@BOTH
def test_every_flight_it_may_choose_still_lands_when_things_go_worse(spec):
    """Counted from the rocket equation, not with the planner's forecast: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    load, seen, last = depot.payload(spec), [], {"methane-3": 159_110, "methane-4": 159_230}[spec["name"]]
    for dv, t, h in routes.flights(M.KNOWN, spec, spec["from"], spec["not_before_tick"], 159_300):
        if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h):
            q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
            assert q * depot.LOX_MARGIN <= 7 * fuel.TANKER_LOAD                  # one tanker of the eight is left over
            after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / (378 * 1.04 * 9.80665e-3)) - SHIP.dry - load
            seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    assert len(seen) >= 60 and min(seen)[0] >= 4.0 and max(t for _, t in seen) == last, (len(seen), min(seen), max(t for _, t in seen))


@BOTH
@pytest.mark.parametrize("start,pace", [(158_700, 1), (158_760, 3), (158_800, 3)])
def test_it_lands_within_its_limits_while_the_first_is_still_on_its_way(tmp_path, monkeypatch, spec, start, pace):
    w, c, led = world(tmp_path, monkeypatch, start, spec, flown=[FIRST])
    w.pace = pace
    while w.tick < 160_100 and not w.landings:
        run(c, 5)
    used = spent(led, spec["name"])
    print(w.landings, used)
    assert [x["body"] for x in w.landings] == [spec["dest"]] and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 159_240
    assert used["ships"] == 1 and used["tankers"] <= 8 and used["usd"] <= 7_500_000 and entry(led, "methane-1").get("down") is None
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == [f"site:{spec['dest']}:0.0:0.0"]          # its own landing test, once


@BOTH
def test_a_landing_that_fails_on_the_stand_buys_nothing(tmp_path, monkeypatch, spec):
    w, c, led = world(tmp_path, monkeypatch, 158_760, spec, flown=[FIRST])
    w.answer = "crash"
    run(c, 60)
    assert len(w.asked) == 1 and not entry(led, spec["name"]) and not spent(led, spec["name"])["ships"]


@BOTH
@pytest.mark.parametrize("which", ["methane-1", "ast-mine-7"])
def test_a_lost_ship_of_any_kind_stops_it_before_it_is_bought(tmp_path, monkeypatch, spec, which):
    w, c, led = world(tmp_path, monkeypatch, 158_760, spec, flown=[dict(FIRST, name=which, lost=True, done=True)])
    run(c, 60)
    assert not entry(led, spec["name"]) and not led.get("mission_spend") and not getattr(w, "asked", [])


@BOTH
@pytest.mark.parametrize("which", ["methane-1", "ast-mine-7"])
@pytest.mark.parametrize("when", ["bought", "fuelled"])
def test_a_lost_ship_of_any_kind_stops_it_with_its_kit_already_bought(tmp_path, monkeypatch, spec, which, when):
    w, c, led = world(tmp_path, monkeypatch, 158_760, spec, flown=[dict(FIRST, name=which)])
    ready = (lambda: spent(led, spec["name"])["ships"]) if when == "bought" else (lambda: spent(led, spec["name"])["tankers"] >= 6)
    while not ready():
        run(c, 1)
        assert w.tick < 159_200 and not entry(led, spec["name"]).get("sent")
    lose(led, which)
    run(c, 1)
    before = spent(led, spec["name"])["tankers"]
    while w.tick < 159_400:
        run(c, 5)
    assert not w.landings and not entry(led, spec["name"]).get("sent") and spent(led, spec["name"])["tankers"] <= before + 1
    asked = [k for k, acts in w.keys.items() for a in acts if a["kind"] == "launch_transit" and a.get("target_body")]
    assert all("-price-" in k for k in asked) and w._find(spec["vessel"]["label"])["node_id"] == "leo_freeflyer"             # the empty ship's question, refused by design


@BOTH
@pytest.mark.parametrize("when", ["before", "bought"])
def test_ore_that_others_took_stops_it_at_the_purchase_and_at_the_departure(tmp_path, monkeypatch, spec, when):
    w, c, led = world(tmp_path, monkeypatch, 158_760, spec, flown=[FIRST])
    while when == "bought" and not spent(led, spec["name"])["ships"]:
        run(c, 1)
        assert w.tick < 159_100
    body = w.asteroids[spec["dest"]]
    w.asteroids[spec["dest"]] = dict(body, commodity_reserves_t=dict(body["commodity_reserves_t"], metals=1000.0))
    while w.tick < 159_300:
        run(c, 5)
    assert not w.landings and not entry(led, spec["name"]).get("sent") and spent(led, spec["name"])["ships"] == (when == "bought")


def test_the_lost_ships_that_are_cleared_are_the_operators_own_list():
    assert all(s["beside"]["cleared"] == LIVE["mandate"]["cleared"] and "after" not in s for s in SPECS.values())
    assert [x["name"] for x in LIVE["expeditions"] if x.get("beside")] == ["methane-3", "methane-4", "methane-5", "methane-7", "methane-17", "methane-18", "methane-19", "methane-67", "methane-9", "methane-10", "methane-14", "methane-16", "methane-25", "methane-26", "methane-38", "methane-40", "methane-42", "methane-41", "methane-54", "methane-44", "methane-43", "methane-46", "methane-57", "methane-55", "methane-56", "methane-39", "methane-45", "methane-58", "methane-73", "methane-72", "methane-71", "methane-74", "methane-75", "methane-77", "methane-78", "methane-83", "methane-84", "methane-85", "methane-92", "methane-93", "methane-89", "methane-86", "methane-88", "methane-91", "methane-95", "methane-98", "methane-99", "methane-100", "methane-102", "methane-103", "methane-97", "methane-101", "methane-104", "methane-105", "methane-106", "methane-107"]            # each by name


SLOW = dict(FOURTH, calendar={"apart": 28})                    # one lift at a time, as it was planned first


class View:
    def __init__(self, tick):
        self.tick, self.cfg, self.nodes = tick, LIVE, M.KNOWN


@pytest.mark.parametrize("tick,others,holds", [(158_700, [("methane-1", 1), ("methane-3", 7)], False), (158_720, [("methane-3", 5)], True), (158_760, [("methane-3", 7)], False), (158_860, [("methane-3", 7)], False), (158_860, [("methane-3", 3)], True),
                                               (158_950, [("methane-3", 1)], True), (158_950, [("methane-3", 3)], False), (158_990, [], True), (159_020, [], False)])
def test_the_fourth_is_bought_only_while_the_tankers_can_still_come(tick, others, holds):
    led = {"expeditions": [{"name": n, "window": [5.5, 159_100, 3000], "short": {"lox": q * 50.0 - 4.0}} for n, q in others]}
    why = depot.calendar(View(tick), led, SLOW)
    assert (why == "") is holds, why
    assert depot.calendar(View(tick), led, THIRD) == ""                       # the first of the two asks nobody


def test_a_ship_bought_but_not_yet_seen_counts_with_all_its_tankers():
    assert depot.calendar(View(158_960), {"expeditions": [{"name": "methane-3"}]}, SLOW) and not depot.calendar(View(158_960), {"expeditions": [{"name": "methane-3", "sent": 158_959}]}, SLOW)


def test_both_land_side_by_side_at_the_pace_of_the_live_service(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 158_720, THIRD, FOURTH, flown=[FIRST])
    w.pace = 3
    while w.tick < 160_100 and len(w.landings) < 2:
        run(c, 5)
    print(w.landings, led.get("mission_spend"))
    assert THIRD["dest"] in [x["body"] for x in w.landings] and all(x["burns_t"] >= 4.5 for x in w.landings)
    for n in SPECS:
        assert spent(led, n)["tankers"] <= 8 and spent(led, n)["usd"] <= 7_500_000
    assert len(w.landings) == 2 and max(x["sent"] for x in w.landings) <= 159_235       # each with cargo of its own, although both load at one depot


@pytest.mark.parametrize("spec,land", [(THIRD, 159_302), (FOURTH, 159_646)], ids=list(SPECS))
@pytest.mark.parametrize("hull", [0.12, 0.6])
def test_the_mine_starts_with_the_least_ore_under_the_light_of_its_true_orbit(monkeypatch, spec, land, hull):
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != spec["dest"]), M.KNOWN[spec["dest"]]]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(spec["dest"], 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * hull, "structural_parts": 24.3 * hull})
    monkeypatch.setattr(N, "CARGO", spec["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    more = {k: spec["mine"][k] for k in ("sun", "preserve", "nozzle_start") if k in spec["mine"]}
    out, _ = N.run({c: float(q) for c, q in spec["mine"]["least_ore_t"].items()}, GRADES[spec["dest"]], 0.8, ticks=400, units=200, switch=8000, nozzles=True, dark=28, orbit=light, more=more, stop=lambda i, o: o[-1][0] >= 300)
    N.A._FLUX.clear()
    assert out[-1][0] >= 300, (hull, out[-1])


def test_labels_and_money_are_their_own():
    labels = [x["labels"]["mn_seed_v3"] for x in LIVE["expeditions"] if (x.get("labels") or {}).get("mn_seed_v3")] + [x["vessel"]["label"] for x in LIVE["expeditions"] if x.get("vessel")]
    assert len(labels) == len(set(labels)) and all(s["max_tankers"] <= 8 and s["cargo"] == T.SPEC["cargo"] and s["ship"] == T.SPEC["ship"] for s in SPECS.values())
    assert json.dumps(FOURTH["mine"]["direct"]) == '["metals", "pgms"]' and FOURTH["mine"]["nozzle_start"] is True and "nozzle_start" not in THIRD["mine"]


@pytest.mark.parametrize("tick,buys", [(159_060, True), (159_080, True), (159_100, False), (159_130, False)])
def test_with_lifts_side_by_side_it_is_bought_until_the_tankers_would_be_late(tick, buys):
    """Tankers of 24 December, after the service had been made faster: 11, 12, 10 ticks from approval to done, two at a time. Planned with 16, one after the other."""
    assert (depot.calendar(View(tick), {"expeditions": []}, FOURTH) == "") is buys


def test_the_file_as_it_stands_lets_the_fourth_go_and_holds_the_third():
    """The guesses every mine shares are accepted mission by mission: without them the live service bought neither. methane-3 has missed its window and stays held."""
    assert evidence.ready(FOURTH, M.KNOWN[FOURTH["dest"]]) == (True, "")
    assert not evidence.ready(THIRD, M.KNOWN[THIRD["dest"]])[0]


@pytest.mark.parametrize("start,pace", [(159_066, 1), (159_066, 3), (159_080, 3)])
def test_a_late_start_still_makes_the_window(tmp_path, monkeypatch, start, pace):
    w, c, led = world(tmp_path, monkeypatch, start, FOURTH, flown=[FIRST])
    w.pace = pace
    while w.tick < 160_100 and not w.landings:
        run(c, 5)
    used = spent(led, "methane-4")
    assert [x["body"] for x in w.landings] == [FOURTH["dest"]] and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 159_235
    assert used["tankers"] <= 8 and used["usd"] <= 7_500_000
