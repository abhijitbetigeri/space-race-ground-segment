"""A ship is ready when the check at its departure would let it go, not before. Seen on mx-54 at tick 162,980: 545 t aboard, called ready, refused with 4.03 t left for
the landing of the 4.55 t needed, while a tanker's load came into the depot."""
import pytest

from company import depot, fuel, routes
from tests import test_light_67 as L
from tests.test_company import run

SPEC = dict(L.SPECS["methane-67"], tof_hours=[5600, 7200, 200], not_before_tick=163_760, max_dv_km_s=8.3)          # its first flight
WINDOW = (163_770, 163_900)


def nearly_full(tmp_path, monkeypatch, miss, there):
    """The world some ticks before the departure: the ship `miss` tonnes short of what the check asks for, `there` tonnes in the depot."""
    a, b = WINDOW
    w, c, led = L.world(tmp_path, monkeypatch, a - 480, SPEC)
    ship = lambda: next((x for x in w.asm.values() if x["label"] == "mx-67"), None)
    for _ in range(400):
        run(c, 1)
        e = L.entry(led, "methane-67")
        if ship() and e.get("window") and e["window"][1] - w.tick <= 30 and ship()["fuel_lox_t"] > 300:
            break
    dv, tick, hours = e["window"]
    load, mix = depot.payload(SPEC), dict(L.SHIP.mix)
    q = next(q for q in range(300, 650) if not routes.refused(SPEC, load, dv, hours, {f"fuel_{c}_t": q * mix[c] for c in mix}))
    ship().update({f"fuel_{c}_t": (q - miss) * mix[c] for c in mix})
    w.inv["leo_freeflyer"].update({c: there * mix[c] for c in mix})
    while w.tick < tick - 12:
        w.advance(1)
    return w, c, led, ship, tick


def test_what_is_in_the_depot_still_goes_aboard_and_it_leaves_in_time(tmp_path, monkeypatch):
    w, c, led, ship, tick = nearly_full(tmp_path, monkeypatch, 4.0, 0.0)
    w.advance(2)
    w.inv["leo_freeflyer"].update(lox=110.0, lch4=14.0)          # a tanker's load arrives in the last ticks; the stations keep some 40 t of the oxygen
    while w.tick < tick + 2 and not L.entry(led, "methane-67").get("sent"):
        run(c, 1)
    assert L.entry(led, "methane-67").get("sent") in (tick - 1, tick)


def test_without_more_fuel_it_does_not_leave_for_a_landing_it_cannot_make(tmp_path, monkeypatch):
    w, c, led, ship, tick = nearly_full(tmp_path, monkeypatch, 4.0, 0.0)
    while w.tick < tick + 2:
        w.inv["leo_freeflyer"].update(lox=0.0, lch4=0.0)
        run(c, 1)
    assert not L.entry(led, "methane-67").get("sent")


@pytest.mark.parametrize("miss", [0.0, -5.0])
def test_a_ship_the_check_lets_go_leaves_although_the_plan_wanted_more(tmp_path, monkeypatch, miss):
    w, c, led, ship, tick = nearly_full(tmp_path, monkeypatch, miss - 0.6, 0.0)
    while w.tick < tick + 2 and not L.entry(led, "methane-67").get("sent"):
        w.inv["leo_freeflyer"].update(lox=0.0, lch4=0.0)
        run(c, 1)
    assert L.entry(led, "methane-67").get("sent") in (tick - 1, tick)
