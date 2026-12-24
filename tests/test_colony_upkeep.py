"""Made-up numbers throughout: nothing here comes from a real ledger."""
import json
import math

import pytest

from company import capital, designs as D
from tools import colony_upkeep as U

SIZES = [(1, D.HUB_COMPUTE), (1, D.HUB_POWER), (20, D.BANK)]
WEAR = dict(returned=.5, returned_error=.02, health_per_tick=3e-4)
MARKET = dict(base_prices=dict(structural_parts=4000., avionics=20000., metals=1000., refined_rare=10000., zblan_fiber=40000., silicon=2000.), price_elasticity=.005,
              earth_price_multipliers=dict(structural_parts=.8, avionics=1.2, metals=.75, refined_rare=3., zblan_fiber=4.))
SECTOR = dict(base_price_usd=600., tick_world_supply=1000., demand_capacity=600.)


def frame(**kw):
    stations = [["a", "compute", .85], ["b", "power", .9]]
    cost = dict(frame_static=10000., extractor=20000., solar_array=5000., radiator=3000., battery_bank=4000.)
    base = dict(tick=1000, end=1500, remaining=500, config=dict(hubs=[dict(node="hub", port="p"), dict(node="hub2", port="p")]), rfps=dict(rfps=[], next_scheduled_rfp_tick=1600),
                board=dict(income_per_tick=1000., hubs=[dict(node="hub", limit=100, stations=stations, parts_t=500., avionics_t=10.)]),
                hubs=[dict(node="hub", assets={D.BANK: dict(units=20, room=100)}, available=dict(structural_parts=400., metals=300.), buffer=8.)],
                site=dict(node="moon", inventory=dict(structural_parts=8., refined_rare=100.), assets=[dict(state="active", units=4, blueprint="mn_miner_v3"), dict(state="active", units=1, blueprint=None),
                                                                                                       dict(state="wrecked", units=1, blueprint=None)]),
                book=dict(orders=[]),
                catalog=dict(modules=[dict(kind=k, import_cost=v) for k, v in cost.items()], economy=dict(market=MARKET), spot_prices_by_hub=dict(p=dict(silicon=1500., avionics=25000.)),
                             earth_spaceports=[dict(id="p", manufacturing_cost_mult=.9)],
                             recipes=[dict(id="z", required_module="shipyard_core", inputs=dict(refined_rare=.45, silicon=.7), outputs=dict(zblan_fiber=.6))],
                             macro_economy=dict(sectors=dict(orbital_compute=SECTOR, beamed_energy=SECTOR, rare_metals=dict(SECTOR, tick_world_supply=0., demand_capacity=1e4),
                                                             zero_g_manufacturing=dict(SECTOR, tick_world_supply=0., demand_capacity=1e4)))))
    return dict(base, **kw)


FACTS = dict(flight_usd=600_000., flights=5, flights_ok=5)


def test_a_repair_receipt_tells_what_was_restored_and_of_which_station():
    ok = lambda who, up, parts: dict(ok=True, tick=5, summary=f"robotic repair restored {who} to 100% (+{up}%, 12.0 kWh, {parts}t parts)")
    rows = [("[]", json.dumps([ok("x", 20, .99), dict(ok=False, tick=5, summary="refused"), dict(ok=True, tick=5, summary="scrapped")])), ("[]", None)]
    assert U.repairs(rows) == [(5, "x", .2, .99)]
    assert U.owner(.2, .99, SIZES) == 256_000 and U.owner(.2, .62, SIZES) == 111_000 and U.owner(.21, 17.4, SIZES) == 20*148_000


def test_loss_and_return_are_told_apart():
    scores, done, p = [(0, 1e7)], [], 1e7
    for i in range(1, 30):
        n = i % 4
        done += [(i*20-3, f"s{i}-{j}", .2, .99) for j in range(n)]
        p += -20*100.+.5*n*.2*256_000
        scores.append((i*20, p))
    done += [(100, "again", .2, .99), (500, "again", .2, .99)]
    done.sort()
    w = U.wear([d for d in done if d[1] != "again"], scores, SIZES, last=10_000)
    assert w["loss_per_tick"] == pytest.approx(100) and w["returned"] == pytest.approx(.5) and w["preventable"] == 1 and w["health_per_tick"] is None
    assert U.wear(done, scores, SIZES, last=10_000)["health_per_tick"] == pytest.approx(.2/400)
    assert U.wear(done, scores, SIZES, last=10_000, recent=300)["health_per_tick"] is None      # the older of the two is out of view
    with pytest.raises(ValueError):
        U.wear(done, scores, SIZES, last=20)


def test_only_a_late_repair_round_counts():
    o = U.preserve(frame(), WEAR)
    missing = 256_000*.15+111_000*.1
    slip = .5*U.LEAD*3e-4*367_000
    assert o["delta"]["base"] == round(.5*(missing-slip)) and o["spend_usd"] == 0 and o["feasible"] is True
    assert o["consumes"]["hub"]["structural_parts"] == pytest.approx(9.9*.5*.15+6.2*.5*.1, abs=.06)
    assert o["detail"]["gain_if_done_now"] == 0             # .15 is worn again within 500 ticks
    assert U.preserve(frame(hubs=[dict(node="hub", assets={}, available=dict(structural_parts=.1), buffer=8.)]), WEAR)["feasible"] is False


def test_idle_machines_are_watched_not_scrapped():
    repair, off, scrap = U.site(frame(), WEAR)
    unit = 10000+5*20000+3*5000+3000+3*4000
    assert repair["detail"]["units"] == 5 and repair["detail"]["unknown"] == 1 and repair["detail"]["list_usd"] == 5*unit     # the wreck is not counted
    assert repair["feasible"] is None and repair["delta"]["low"] == repair["delta"]["base"] == 0 < repair["delta"]["high"]
    assert repair["consumes"]["moon"]["structural_parts"] <= 8 and off["feasible"] is False
    assert scrap["delta"]["high"] < 0 and scrap["stresses"]["credit .5"] < 0


def test_surplus_parts_cost_little_in_a_full_store():
    assert U.tail(4000, 2000, 100, .005) < 0.01*U.tail(4000, 100, 100, .005)
    assert U.bought(100, 10, .005) > 10*100*U.ASK


def test_banks_from_flown_avionics_stop_at_the_parts_we_hold(monkeypatch):
    monkeypatch.setattr(U.orbital_p0, "appraise", lambda cat: ({D.BANK: dict(bom=dict(structural_parts=8.3, avionics=1.67))}, {}))
    o, = U.flown_banks(frame(), FACTS)
    n = o["detail"]["banks"]
    assert n == math.floor(400/16.3) and o["consumes"]["hub"]["structural_parts"] <= 400
    assert o["stresses"]["credit .5"] < o["delta"]["low"] < o["delta"]["base"] <= o["delta"]["high"]
    poor = frame(hubs=[dict(node="hub", assets={D.BANK: dict(units=20, room=100)}, available=dict(structural_parts=10.), buffer=8.)])
    assert U.flown_banks(poor, FACTS) == []


def test_exports_state_a_price_not_a_gain():
    fiber, rare = U.exports(frame(), FACTS)
    assert fiber["delta"] is None and fiber["feasible"] is None and set(fiber["uses"]) & set(rare["uses"])
    be = fiber["break_even"]
    assert be["at_prices_down_20"] < be["usd_per_t_refined_rare_at_hub"] and fiber["consumes"]["moon"]["refined_rare"] == 37.5
    icy = frame()
    icy["catalog"]["recipes"][0]["inputs"]["water_ice"] = .8
    assert U.exports(icy, FACTS)[0]["feasible"] is False


def test_surplus_does_not_pay_its_ride_home():
    assert U.surplus(frame(), FACTS)["delta"]["high"] < 0


def test_a_new_station_lowers_the_price_of_the_old():
    small, large = U.marginal(SECTOR, 0, 5), U.marginal(SECTOR, 900, 5)
    assert small == pytest.approx(5*capital.price(SECTOR, 5)) and large < 0 < small
    compute, power, tender = U.services(frame(), FACTS)
    assert compute["feasible"] is True and compute["delta"]["base"] > 0 and tender["feasible"] is False      # two stations hardly move the price
    many = frame()
    many["board"].update(income_per_tick=100_000.)
    many["board"]["hubs"][0].update(limit=999, stations=[["a", "compute", .85]]*100)
    assert U.services(many, FACTS)[0]["delta"]["base"] < 0                                                   # a hundred do
    full = frame()
    full["board"]["hubs"][0]["limit"] = 2
    assert U.services(full, FACTS)[0]["feasible"] is False
