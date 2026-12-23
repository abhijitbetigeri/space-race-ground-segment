"""What the server charged for leaving orbit, against the planner's figure."""
import json
import math
from pathlib import Path

import pytest

from company import astro, designs as D, fuel

CAT = json.loads((Path(__file__).parent / "fixtures/nodes.json").read_text())
LEO, LLO, RIDGE = "leo_freeflyer", "llo_depot", "malapert_ridge"
STAGE_T, PAYLOAD_T = 27.4, 26.2          # the stage as the departure receipts count it

# route, receipt tick, flight hours, m/s charged
CHARGED = [
    ("leo_equatorial", "geo_ring", 5874, 5.27, 3867),
    ("leo_equatorial", "geo_ring", 5935, 5.27, 3867),
    ("leo_equatorial", "geo_ring", 5958, 5.27, 3867),
    (LEO, LLO, 120835, 120, 4569),
    (LEO, RIDGE, 135790, 84, 5831),      # refused for lack of tank
    (LEO, RIDGE, 135823, 108, 4891),
]


@pytest.mark.parametrize("origin,dest,tick,hours,charged", CHARGED)
def test_charge(origin, dest, tick, hours, charged):
    assert 1000 * astro.transfer(CAT, origin, dest, tick, hours).dv_total == pytest.approx(charged, rel=0.001)


def test_charge_behind_an_oxygen_refusal():
    """Receipt at 119928: 24.48 t of oxygen missing with about 42.1 t aboard, 96 h, 7.65 t of payload."""
    burn = (24.48 + 42.1) / D.HYDROLOX["lox"]
    dv = D.STAGE_VE * math.log(1 + burn / (STAGE_T + 7.65))
    assert astro.transfer(CAT, LEO, LLO, 119928, 96).dv_total == pytest.approx(dv, rel=0.01)


def test_the_tick_does_not_matter_but_the_hours_do():
    cost = lambda tick, hours: astro.transfer(CAT, LEO, RIDGE, tick, hours).dv_total
    assert len({cost(t, 120) for t in range(136600, 136700)}) == 1
    assert cost(0, 84) > cost(0, 108) > cost(0, 120) == cost(0, 132)


def test_search_over_a_flat_cost():
    w = astro.best_windows(CAT, LEO, RIDGE, 136600, 200, (60, 160))
    assert w.best[0].dv_total == pytest.approx(4.5674, abs=1e-3) and w.best[0].tof_hours >= 119.6


def test_fuel_covers_what_the_server_asks(monkeypatch):
    monkeypatch.setattr(D, "DV_FACTOR", 1.01)
    for hours, cruise, reserve in ((84, 226.8, 33.5), (108, 172.16, 35.5)):
        need = fuel.departure_fuel(PAYLOAD_T, True, astro.transfer(CAT, LEO, RIDGE, 0, hours).dv_total)
        assert cruise + reserve < need < 1.08 * (cruise + reserve)


# ---- daylight at the landing
def test_the_light_forecast_agrees_with_every_reading_of_the_site():
    """Published at ticks 136466 (lit, 20 left) and 135849 (dark, sunrise at 135858); later sunrises follow at 82 ticks."""
    from company import depot
    now = {"solar_flux": 0.87, "ticks_to_lighting_change": 20}
    assert depot.light_at(now, 0, 28) == ("lit", 20) and depot.light_at(now, 19, 28) == ("lit", 1)
    assert depot.light_at(now, 20, 28) == ("dark", 0) and depot.light_at(now, 47, 28) == ("dark", 0)
    assert depot.light_at(now, 48, 28) == ("lit", 54)
    then = {"solar_flux": 0.0, "ticks_to_lighting_change": 9}
    assert depot.light_at(then, 8, 28) == ("dark", 0) and depot.light_at(then, 9, 28) == ("lit", 54)
    assert all(depot.light_at(then, 617 + k, 28) == depot.light_at(now, k, 28) for k in range(200))


def test_what_is_not_known_about_the_light_is_never_a_landing():
    from types import SimpleNamespace as N
    from company import depot
    spec = {"dest": "x", "mine": {"dark_ticks": 28, "arrival_light_ticks": 40}}
    see = lambda node, s=spec: depot.lands_in_light(N(tick=0, nodes={"x": node}), s, 10, 120.0)
    assert not see({}) and not see(None) and not see({"solar_flux": 0.0})
    assert not see({"solar_flux": 0.5, "ticks_to_lighting_change": 9}, {"dest": "x", "mine": {"arrival_light_ticks": 40}})
    assert see({"solar_flux": 0.5})                       # a place without nights
    lands = [a for a in range(1, 83) if see({"solar_flux": 0.0, "ticks_to_lighting_change": a})]
    assert lands == list(range(10, 20))                   # it arrives at tick 24: 5 to 14 ticks after sunrise, 49 to 40 before dusk
