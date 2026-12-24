import copy
import json
import math
from pathlib import Path

import pytest

from tools import colony_resources as cr, mine_calibration

ROOT = Path(__file__).resolve().parents[1]
CELLS = {"moon:-85.0:0.0": dict(g=dict(regolith=.83, rare_earths=.16), slope=6.), "moon:-89.5:0.0": dict(g=dict(regolith=.94, rare_earths=.2), slope=5.9),
         "moon:75.0:144.0": dict(g=dict(regolith=1.25, rare_earths=1.33), slope=14.1)}
PLAIN = dict(poor=[0.]*300, **{"moon-like": [6e4*i for i in range(300)]})


@pytest.fixture(scope="module")
def frame():
    """A synthetic frame on the fixture catalog: the rim is lit for 13 more ticks, 540 ticks are left."""
    nodes = json.loads((ROOT/"tests/fixtures/nodes.json").read_text())["nodes"]
    nodes = copy.deepcopy(nodes)
    next(n for n in nodes if n["id"] == "shackleton_rim").update(solar_flux=.68, ticks_to_lighting_change=13)
    run = json.loads((ROOT/"tests/fixtures/malapert-run.json").read_text())
    ore = dict(regolith_from_metals_t=2004., regolith_from_silicon_t=2104.1, rare_earths_t=1668.)
    start = mine_calibration.start(run)
    cal = dict(input="x", credit=dict(value=.99, low=.89, high=1.09), measured=dict(ore=ore),
               ground=dict(start, ore_yield=2., rare_yield=12., regolith_t=2100., rare_t=None, shared_t=None, cycle=1))
    mission = dict(name="moon-mine-5", cargo=dict(structural_parts=5., avionics=7., silicon=3.))
    scan = dict(name="nea-low", node="leo_freeflyer", scans=5, gap_ticks=8)
    prices = dict(structural_parts=8000., avionics=60000.)
    return dict(tick=140_580, end=141_120, remaining=540, gap=5e9, calibration=cal, config=dict(expeditions=[mission], belt_scan=scan),
                catalog=dict(tick=140_580, nodes=nodes, economy=dict(market=dict(base_prices=prices))))


@pytest.fixture(scope="module")
def moon(frame):
    return {o["id"]: o for o in cr.lunar(frame, CELLS, workers=2)}


def test_measured_published_and_inferred_ore_stay_apart(frame, moon):
    assert moon["site:malapert_ridge"]["detail"]["ore"]["status"] == "measured"
    for name in ("site:shackleton_rim", "site:moon-lowland", "site:moon-polar-cell", "site:shackleton_crater"):
        ore = moon[name]["detail"]["ore"]
        assert ore["status"] == "inferred" and ore["regolith_t"] is None          # a grade is not a reserve
    seen = {o["id"]: o for o in cr.bodies(frame, {"ast-1": dict(remaining_reserves_t=2.5e6)}, look=1, grown=PLAIN)}
    assert seen["found:ast-1"]["detail"]["ore"] == dict(status="published", total_t=2.5e6, by_ore=None)
    assert seen["body:comet_234"]["feasible"] is None and seen["body:comet_234"]["detail"]["ore"]["total_t"] is None


def test_the_rim_pays_from_a_small_deposit_and_never_closes_the_gap(moon):
    rim = moon["site:shackleton_rim"]
    values = rim["detail"]["values"]["measured credit, booked cost"]
    assert rim["feasible"] is None and rim["detail"]["committed"]
    few = values[:cr.RESERVES.index(20_000.)+1]                   # a larger mine that runs out ends on banks, which score more per tonne: no order there
    assert few == sorted(few) and max(values) == rim["delta"]["high"]
    pay = rim["break_even"]["measured credit, booked cost"]
    assert values[0] < 0 and 0 < pay < rim["break_even"]["half credit, cost cap"] < 5_000
    assert rim["delta"]["low"] < 0 < rim["delta"]["base"] < rim["delta"]["high"] and rim["detail"]["share_of_gap_with_unlimited_ore"] < .5


def test_deposits_look_alike_until_they_run_out(moon):
    shows = list(moon["site:shackleton_rim"]["detail"]["deposit_shows_in_machine_count_after_ticks"].values())
    assert shows == sorted(shows) and shows[2] > 100 > moon["site:shackleton_rim"]["detail"]["first_drill_note_after_ticks"]


def test_break_even_and_divergence():
    assert cr.break_even((0, 100, 200), (-10, -5, 5)) == 150 and cr.break_even((0, 100), (1, 2)) == 0 and cr.break_even((0, 100), (-2, -1)) is None
    runs = [dict(series=s) for s in ([1, 2, 2, 2], [1, 2, 4, 5], [1, 2, 4, 9])]
    assert cr.telling((1, 2, 3), runs) == {1: 3, 2: 4}


def test_a_ship_comes_down_after_a_sunrise():
    lit, dark = dict(solar_flux=.5, ticks_to_lighting_change=10), dict(solar_flux=0., ticks_to_lighting_change=10)
    assert cr.landing(dark, 1000, 0) == 1017 and cr.landing(dark, 1000, 20) == 1099 and cr.landing(lit, 1000, 20) == 1045
    assert cr.landing(dict(solar_flux=None), 1000) is None


def test_long_nights_are_out(moon):
    assert cr.longest_night() == 28 and moon["site:moon-lowland"]["feasible"] is False and moon["site:shackleton_crater"]["feasible"] is False


def test_an_arrival_after_the_horizon_is_out_and_says_when_it_pays(frame, monkeypatch):
    trip = lambda left: dict(doc=dict(depart=1, hours=1, arrive=frame["end"]-left, dv=5., fuel_t=200., left=left))
    monkeypatch.setattr(cr.flight, "TARGETS", ("nea_bennu",))
    def first(left):
        monkeypatch.setattr(cr, "reach", lambda *a: trip(left))
        return cr.bodies(frame, {}, grown=PLAIN)[0]
    late = first(-30)
    assert late["feasible"] is False and late["delta"] is None and late["break_even"]["pays with a moon-like deposit from tick"] > frame["end"]+30
    short, long = first(5), first(250)
    assert short["feasible"] is False and short["delta"]["high"] < 0
    assert long["feasible"] is None and long["delta"]["high"] > 0                 # unproven flight and landing: never a yes
    monkeypatch.setattr(cr, "reach", lambda *a: {})
    assert cr.bodies(frame, {}, grown=PLAIN)[0]["feasible"] is False


def test_no_flight_beyond_the_tank(frame):
    for case, trip in cr.reach("nea_ryugu", frame["tick"]+cr.PREPARE, frame["end"], 600).items():
        assert trip["fuel_t"] <= 240 and trip["depart"] >= frame["tick"]+cr.PREPARE and trip["left"] == frame["end"]-trip["arrive"], case


def test_the_scan_spends_stock_and_no_cash(frame):
    row, = cr.scan(frame, {})
    assert row["spend_usd"] == 0 and row["consumes"] == {"leo_freeflyer": cr.SCOUT_BOM} and row["delta"]["low"] < 0 and row["detail"]["committed"]
    assert cr.scan(dict(frame, config={}), {}) == []


def test_the_ranking_puts_the_impossible_last(frame, moon):
    rows = cr.ranking([*moon.values(), *cr.scan(frame, {})])
    assert len(rows) == len(moon) and rows[0]["id"] == "site:shackleton_rim" and rows[-1]["feasible"] is False
    assert all(r["base"] is None or math.isfinite(r["base"]) for r in rows)


def test_offline(frame, monkeypatch):
    import socket
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("network"))
    assert cr.scan(frame, {}) and cr.reach("nea_apophis", frame["tick"], frame["end"], 100) is not None


def test_a_site_without_a_factory_is_lost_and_not_a_prospect(tmp_path):
    import json, sqlite3
    from tools.colony_resources import lost
    path = tmp_path/"l.db"
    db = sqlite3.connect(path)
    db.execute("create table notes(tick,planner,reason)"); db.execute("create table orders(key,tick,state,actions,receipts)")
    def order(tick, act, new):
        db.execute("insert into orders values(?,?,?,?,?)", (f"mine-rim-{tick}-0", tick, "done", json.dumps([act]), json.dumps([dict(ok=True, tick=tick+1, created_id=new, summary=f"{new} {tick}")])))
    build = dict(kind="build_assembly", blueprint_id="mn_miner_s_v3", use_local_fabrication=True, label="mn-ore-s-1", node_id="rim")
    order(10, dict(kind="deploy_kit", kit_id="k", label="mn-parts-s-1"), "a1"); order(20, build, "a2"); db.commit()
    assert lost(path, "rim") is None                                            # alive
    db.execute("insert into notes values(50,'mine','rim: no fabricator at the site: send a factory kit')"); db.commit()
    assert lost(path, "rim") == dict(landed=11, last_build=21, reported=50, machines=2)
    assert lost(path, "ridge") is None
    order(60, dict(kind="deploy_kit", kit_id="k2", label="mn-parts-s-2"), "a3"); db.commit()
    assert lost(path, "rim") is None                                            # a new kit is at work
