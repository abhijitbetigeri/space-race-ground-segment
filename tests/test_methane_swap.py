"""The first methane ship, already built and nearly full, goes to the other of the two bodies: from its true record of tick 158,590 to the landing."""
import copy
import json

import pytest

from company import depot, evidence, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run

SPEC = next(x for x in LIVE["expeditions"] if x["name"] == "methane-1")
SECOND = next(x for x in LIVE["expeditions"] if x["name"] == "methane-2")
WAITING = json.loads((M.HERE / "mx-1-waiting.json").read_text())
SPENT = {"ships": 1, "tankers": 5, "usd": 4_482_918.27}
PROVEN = "descent@methane_ship_450c/site:ast_m_0107:0.0:0.0/54:7a96eb0fdc02b1d1"


def world(tmp_path, monkeypatch, start, tanks=(246.08, 67.17), specs=(SPEC,), fade=0.00002, pace=1):
    monkeypatch.setattr(M, "MeasuredWorld", T.World)
    for body, record in (("ast_m_0065", T.OTHER), ("ast_m_0107", T.RECORD["ast_m_0107"])):
        monkeypatch.setitem(M.BODIES, body, record)
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=copy.deepcopy(list(specs)), mandate=None, trials=None,
                                              approved_missions={s["name"]: T.GRANTS[s["name"]] for s in specs}))
    w.bps["bp-m"] = {"id": "bp-m", "name": T.SHIP.blueprint, "import_cost": 300_000.0}
    w.pace, w.fade = pace, fade
    w.asm["asm-900"] = dict(w._asm("asm-900", "mx-1", "leo_freeflyer", T.SHIP.blueprint), fuel_lox_t=tanks[0], fuel_lch4_t=tanks[1], health=0.998)
    kit = WAITING["kits"][0]
    w.kits["kit-900"] = {"kit_id": "kit-900", "label": kit, "node_id": "leo_freeflyer", "blueprint_id": "mn_seed_v3", "in_transit": False, "status": "ready"}
    led.set("expeditions", [copy.deepcopy(WAITING)])
    led.set("mission_spend", {"methane-1": dict(SPENT)})
    led.set("landing_proven", {"methane-1": True, "methane-2": False})
    led.set("stand_tries", {PROVEN: 1})
    led.set("qualified", {PROVEN: True})
    return w, c, led


@pytest.mark.parametrize("start,fade,pace", [(158_700, 0.00002, 1), (158_760, 0.0002, 1), (158_800, 0.00002, 3), (158_900, 0.00002, 1)])
def test_the_waiting_ship_flies_to_the_other_body(tmp_path, monkeypatch, start, fade, pace):
    w, c, led = world(tmp_path, monkeypatch, start, fade=fade, pace=pace)
    e = T.finish(c, led, 40)
    used = led.get("mission_spend")["methane-1"]
    print(w.landings, used, e.get("window"), w.log[-3:])
    assert e.get("done") and not e.get("lost") and [x["body"] for x in w.landings] == ["ast_m_0065"], (e, w.landings, used)
    assert 159_040 <= w.landings[0]["sent"] <= 159_115 and w.landings[0]["burns_t"] >= 4.5
    assert used["ships"] == 1 and 5 <= used["tankers"] <= 7 and used["usd"] <= 7_500_000
    assert not T.orders(w, kind="build_assembly", label="mx-1")
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == ["site:ast_m_0065:0.0:0.0"]


def test_with_too_little_fuel_and_no_money_left_it_stays(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 158_760, tanks=(200.0, 56.4))
    led.set("mission_spend", {"methane-1": dict(SPENT, usd=7_499_000)})
    run(c, 400)
    assert not w.landings and not led.get("expeditions")[0].get("sent")


def test_a_failed_landing_test_at_the_new_body_keeps_it_home(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 158_760)
    w.answer = "crash"
    run(c, 400)
    assert not w.landings and not led.get("expeditions")[0].get("sent") and led.get("mission_spend")["methane-1"]["tankers"] == 5


def test_the_second_mission_buys_nothing_before_the_first_has_left(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 158_760, specs=(SPEC, SECOND))
    run(c, 200)
    assert not (led.get("mission_spend") or {}).get("methane-2") and len(led.get("expeditions")) == 1


def test_the_two_bodies_are_exchanged_and_covered():
    assert (SPEC["dest"], SECOND["dest"]) == ("ast_m_0065", "ast_m_0107") and SECOND["after"] == "methane-1" and dict(SPEC["cargo"], silicon=0.8) == SECOND["cargo"]
    assert (SPEC["vessel"]["stand_runs"] >= 2, depot.payload(SPEC) <= 56.0) == (True, True)
    for spec, record in ((SPEC, T.OTHER), (SECOND, T.RECORD["ast_m_0107"])):
        ok, why = evidence.ready(spec, M.bodies.node(record))
        assert ok, why


@pytest.mark.parametrize("tick,ok", [(159_060, False), (159_070, True), (159_080, True), (159_090, True), (159_100, False)])
def test_what_is_aboard_now_reaches_it_on_the_middle_days(tick, ok):
    known, tanks = {**M.KNOWN, "ast_m_0065": M.bodies.node(T.OTHER)}, {"fuel_lox_t": 246.0, "fuel_lch4_t": 67.1}
    fits = [h for dv, t, h in routes.flights(known, SPEC, "leo_freeflyer", tick, tick + 1) if t == tick and not routes.refused(SPEC, 54.45, dv, h, tanks)]
    assert bool(fits) == ok


@pytest.mark.parametrize("start,pace", [(158_940, 3), (158_980, 9), (159_020, 5)])
def test_the_silicon_in_orbit_is_enough_and_no_flight_is_flown_for_it(tmp_path, monkeypatch, start, pace):
    """0.5 t is there. With 0.8 t to load and 0.5 t to keep, a ship with full tanks waited for a flight of its own and missed the last departures."""
    w, c, led = world(tmp_path, monkeypatch, start, pace=pace)
    w.inv["leo_freeflyer"]["silicon"] = 0.5
    e = T.finish(c, led, 40)
    assert e.get("done") and [x["body"] for x in w.landings] == ["ast_m_0065"] and w.landings[0]["burns_t"] >= 4.5
    assert led.get("mission_spend")["methane-1"]["tankers"] <= 6
