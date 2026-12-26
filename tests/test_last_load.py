"""A full ship leaves in the round that filled it, and rounds as slow as the live ones do not lose a flight. On 25 December methane-104 took its last 246 t aboard at tick 174,633.
Its flight was at 174,640, the last one to that body, and the next look came at 174,657."""
import copy

import pytest

from company import evidence, expedition, fuel
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_fleet_small import GRANTS, SPECS, World

NAME = "methane-101"             # the same ship and body, under the name it was planned with


def world(tmp_path, monkeypatch, tick, aboard, there, window=(8.56, 174_640, 8_400)):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_970)
    books = copy.deepcopy(evidence.BOOK)
    for x in books["missions"][SPECS[NAME]["evidence"]].values():
        if "open" in x:
            x.update(accepted_by="test", accepted_for=[NAME])
    monkeypatch.setattr(evidence, "BOOK", books)
    spec = dict(copy.deepcopy(SPECS[NAME]), dug_ok=False)
    spec["beside"] = {"cleared": spec["beside"]["cleared"]}
    w, c, led = M.service(tmp_path, tick - 60, dict(LIVE, expeditions=[spec], approved_missions={NAME: GRANTS[NAME]}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": fuel.METHANE_970.blueprint, "import_cost": 300_000.0}
    c.cfg["approved_missions"] = {}
    run(c, 25)                                   # its designs and programs are registered; nothing is bought
    c.cfg["approved_missions"], w.tick = {NAME: GRANTS[NAME]}, tick
    carrier = next(k for k, x in w.ssw.items() if x["name"] == expedition.CARRIER)
    w.asm["asm-x"] = dict(w._asm("asm-x", "mx-101", "leo_return", fuel.METHANE_970.blueprint), fuel_lox_t=0.775 * aboard, fuel_lch4_t=0.225 * aboard,
                          flight_programs={"powered_descent": "descent_micro_v3"}, site_autonomy_program_id=carrier)
    w.kits["kit-x"] = {"kit_id": "kit-x", "label": "mn-parts-s-1101", "node_id": "leo_return", "blueprint_id": "mn_seed_v3"}
    w.inv["leo_return"].update(lox=0.775 * there + 20.0, lch4=0.225 * there + 1.0, silicon=5.0)
    e = {"id": "f-101", "name": NAME, "rocket": "mx-101", "label": "mx-101", "kits": ["mn-parts-s-1101"], "since": 174_300, "tries": {}, "bound": SPECS[NAME]["dest"], "payload": 36.55,
         "window": list(window), "tankers": 17, "quote": {"tick": 174_270, "ve_km_s": 3.86, "text": [], "tank_t": 970.0}, "built": 174_310}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}, e])
    led.set("stand_tries", {})
    led.set("mission_spend", {NAME: {"ships": 1, "tankers": 17, "usd": 13_214_295.0}})
    led.set("fuel_in", [{"flight": "f-x", "node": "leo_return", "tick": tick - 3, "for": "f-101", "cargo": {"lox": 0.775 * there, "lch4": 0.225 * there}}])
    return w, c, led


def entry(led):
    return next(e for e in led.get("expeditions") if e["name"] == NAME)


@pytest.mark.parametrize("before", [7, 9, 12])
def test_the_last_load_and_the_departure_are_one_round(tmp_path, monkeypatch, before):
    w, c, led = world(tmp_path, monkeypatch, 174_640 - before - 1, 655.0, 247.0)
    w.pace = 1
    run(c, 1)                                    # one look only: live, the next one came 24 ticks later
    print("LAST", before, w.tick, entry(led))
    assert entry(led).get("sent") in (174_639, 174_640)


def test_a_ship_that_is_still_too_light_stays(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 174_632, 500.0, 60.0)
    run(c, 1)
    assert not entry(led).get("sent")


@pytest.mark.parametrize("rounds,wait", [([3, 4], 8), ([10, 12], 13), ([20, 33, 24], 34), ([72], 40)])
def test_it_waits_as_long_as_a_round_takes_but_not_longer_than_forty_ticks(tmp_path, monkeypatch, rounds, wait):
    w, c, led = world(tmp_path, monkeypatch, 174_500, 655.0, 0.0)
    x = c.expedition
    x.seen, x.rounds = None, []
    monkeypatch.setattr(x, "_one", lambda v, e: None)
    v = c.look()
    t = v.tick
    for n in [0, *rounds]:
        t += n
        v.tick = t
        x.step(v)
    assert x.leave == wait


def test_a_full_ship_waits_for_a_flight_that_falls_between_two_slow_rounds(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 174_608, 900.0, 0.0)
    c.expedition.seen, c.expedition.rounds = 174_580, [28]
    w.pace = 1
    run(c, 1)
    print("WAITED", w.tick, entry(led))
    assert entry(led).get("sent")


def slow(w, c, monkeypatch, ticks):
    """The departures come so many ticks after the look, as in a round with many orders before them."""
    step = c.expedition.step

    def late(v):
        w.tick += ticks
        step(v)
    monkeypatch.setattr(c.expedition, "step", late)


@pytest.mark.parametrize("behind", [0, 8, 15, 22, 28])
def test_a_flight_that_passed_during_the_round_is_followed_by_the_next_one_at_once(tmp_path, monkeypatch, behind):
    """As methane-97 at ticks 174,969 and 174,982: full, in its window, and no flight was ever later than the round."""
    w, c, led = world(tmp_path, monkeypatch, 174_590, 901.0, 0.0, window=(8.4, 174_600, 8_400))
    w.pace = 1
    slow(w, c, monkeypatch, behind)
    run(c, 1)
    e = entry(led)
    print("BEHIND", behind, w.tick, e.get("sent"), e.get("leaving"))
    assert e.get("sent") and 174_590 + behind <= e["sent"] <= 174_590 + behind + 20


def test_no_flight_is_taken_that_its_tanks_cannot_pay_for(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 174_630, 901.0, 0.0, window=(8.56, 174_640, 8_400))
    w.pace = 1
    slow(w, c, monkeypatch, 60)
    run(c, 1)
    assert not entry(led).get("sent") and not entry(led).get("window")
