"""A supply flight must not keep the next mission from its window. On 24 December f1223 stood 109 ticks for debris over leo_return and f1224 ten
more for weather; methane-17 was not bought in that time and missed its only window."""
import pytest

from company.ledger import Ledger
from company.planners import FlightPlanner, SLOTS, full
from tests.test_mission_methane34 import FIRST, FOURTH, run, spent, world


def lift(n, **more):
    return {"n": n, "name": f"f{n}", "rocket": f"lift-{n}", "dest": "leo_return", "launched": False, "supply": True, "tries": {}, "approved_tick": 100, **more}


def room(tmp_path, *rows):
    led = Ledger(tmp_path / "l.db")
    led.set("flight", rows[0] if rows else None)
    led.set("lifts", list(rows[1:]))
    return FlightPlanner(led, None, lambda *a, **k: None, lambda *a: True).room()


def test_who_leaves_room(tmp_path):
    assert room(tmp_path / "a", lift(1, held=105)) and not room(tmp_path / "b", lift(1)) and not room(tmp_path / "c", lift(1, held=105, launched=True))
    assert room(tmp_path / "d", *[lift(n, held=105) for n in range(1, SLOTS + 1)])                        # the other pad has its own places
    assert not room(tmp_path / "f", *[lift(n, held=105, dest=("leo_return", "leo_freeflyer")[n % 2]) for n in range(1, 2 * SLOTS + 1)])
    assert not room(tmp_path / "e", {k: x for k, x in lift(1, held=105).items() if k != "supply"})        # one of an old version flies alone


def test_every_pad_has_its_own_places(tmp_path):
    led = Ledger(tmp_path / "l.db")
    rows = [lift(n) for n in range(1, SLOTS + 1)] + [lift(50, dest="leo_freeflyer")]
    led.set("flight", rows[0])
    led.set("lifts", rows[1:])
    assert full(led, "leo_return") and not full(led, "leo_freeflyer")
    rows[3]["launched"] = True                               # one has left: there is a place again
    led.set("lifts", rows[1:])
    assert not full(led, "leo_return")
    rows[3].update(launched=False, blocked=True)
    led.set("lifts", rows[1:])
    assert not full(led, "leo_return")


@pytest.mark.parametrize("held_by", ["debris", "weather"])
def test_the_ship_is_bought_filled_and_lands_while_a_supply_flight_stands_on_the_pad(tmp_path, monkeypatch, held_by):
    w, c, led = world(tmp_path, monkeypatch, 159_000, FOURTH, flown=[FIRST])
    w.pace = 3
    c.flight.approve(c.look(), {"rocket": "lifter_heavy_v1", "kits": [], "cargo": {"lox": 54.3}, "dest": "leo_return", "port": "earth_jiuquan", "azimuth": 55.27,
                                "cost": 6e5, "reason": "Supply flight to leo_return: test", "repair_supply": True})
    if held_by == "weather":
        go = c.flight._send
        monkeypatch.setattr(c.flight, "_send", lambda v, f, step, *a, **k: c.flight._hold(v, f, "weather scrub") if f["name"] == "f1" and step == "launch" else go(v, f, step, *a, **k))
    while w.tick < 160_100 and not w.landings:
        if held_by == "debris":
            w.debris["leo_return"] = 72.0
        run(c, 5)
    assert [f["name"] for f in c.flight.flights()][0] == "f1" and not c.flight.flights()[0]["launched"]
    assert [x["body"] for x in w.landings] == [FOURTH["dest"]] and spent(led, "methane-4")["ships"] == 1
    assert sum(r[0].startswith("Expedition methane-4") for r in led.db.execute("select reason from commitments")) == 1
    assert sum(r[0].startswith("Supply flight to leo_return") for r in led.db.execute("select reason from commitments")) == 1       # the held one is not bought twice
