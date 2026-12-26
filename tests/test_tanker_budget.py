"""methane-18 was bought on 24 December for a flight its tankers could not fill: 364 t were needed, six loads and one of 0.8 t silicon gave 296 t."""
import pytest

from company import depot, fuel, routes
from tests.test_company import CFG as LIVE

SHIPS = {s["name"]: s for s in LIVE["expeditions"] if fuel.ship_of(s) is fuel.METHANE}
OLD = {"methane-1", "methane-2", "methane-3", "methane-4", "methane-5", "methane-7", "methane-19"}       # gone, too late, or their body is dug: planned before the rule


def test_every_ship_still_to_be_bought_has_a_spare_tanker():
    assert all(s.get("spare_tankers") == 1 for n, s in SHIPS.items() if n not in OLD) and not any("spare_tankers" in SHIPS[n] for n in OLD & set(SHIPS))


@pytest.mark.parametrize("name", [n for n in SHIPS if n not in OLD])
def test_no_flight_is_chosen_that_all_tankers_but_one_cannot_fill(name):
    s = SHIPS[name]; load = depot.payload(s)
    most = max((dv / 100 for dv in range(300, 700) if routes.fits(s, load, dv / 100)), default=0)
    need = fuel.departure_fuel(load, True, most, **routes.terms(s))
    assert most and need * depot.LOX_MARGIN <= (s["max_tankers"] - 1) * fuel.TANKER_LOAD and routes.CARRIED == depot.LOX_MARGIN


def test_a_flight_for_goods_alone_is_filled_up_with_propellant():
    have = {"lox": 250.0, "lch4": 69.0}
    got = depot.tanker({}, 150, {"silicon": 0.8}, have, last=True, ship=fuel.METHANE)
    assert got["silicon"] == 0.8 and fuel.TANKER_LOAD - 0.1 < sum(got.values()) <= fuel.TANKER_LOAD
    assert abs(got["lox"] / (got["lox"] + got["lch4"]) - dict(fuel.METHANE.mix)["lox"]) < 0.001


def test_tanks_that_are_full_get_no_more_than_the_goods():
    assert depot.tanker({}, 150, {"silicon": 0.8}, {"lox": 316.0, "lch4": 88.0}, last=True, ship=fuel.METHANE) == {"silicon": 0.8}
    assert depot.tanker({}, 150, {"silicon": 0.8}, {"lox": 100.0, "lh2": 20.0}, last=True) == {"silicon": 0.8}
