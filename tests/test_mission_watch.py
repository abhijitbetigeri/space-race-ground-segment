from unittest.mock import Mock

import pytest

from flight_sw.site_carrier_v2 import step_site
from tools import industry, lint_vm, lunar_review, mission_watch as mw, seed_search


def test_cooling_limits():
    assert lint_vm.lint_vm_source("flight_sw/site_carrier_v2.py","step_site")==[]
    sensors=dict(bus_temp_k=311,battery_pct=.92,last_power_ratio=1,solar_gen_kw=80,
                 base_draw_kw=5,lh2_ullage_kpa=315,cryocooler_kw_cmd=7)
    command=step_site(sensors,{})
    assert command["cryocooler_kw"]==11
    for change in (dict(bus_temp_k=330),dict(battery_pct=.15),dict(last_power_ratio=.7),dict(sel_latched=True)):
        assert step_site(dict(sensors,**change),{})["cryocooler_kw"]==0
    assert step_site(dict(sensors,solar_gen_kw=5),{})["cryocooler_kw"]==7
    assert step_site({}, {})["cryocooler_kw"]==0


def test_samples():
    c=Mock()
    ship=dict(node_id="leo_freeflyer",fuel_lox_t=162,fuel_lh2_t=18,health=.7,
              hardware=dict(cryo_ullage_kpa=[315,315,110],bus_temp_k=311,cryocooler_kw_cmd=7),
              active_fault={"anomaly_code":"cryo_ullage"})
    page=dict(tick=10,company_id="us",has_more=False,inventories={"leo_freeflyer":{}},assemblies={"a":ship})
    c._request.return_value=page
    mission=dict(rocket="a")
    spec={"from":"leo_freeflyer","kits":[],"cargo":{"silicon":3}}
    row=mw.sample(c,"us",mission,spec)
    assert row["missing"]=={"silicon":3}
    assert "cryo_ullage" in str(mw.diagnose(row,mission,10))
    assert not mw.diagnose(row,mission,43)
    assert mw.sample(c,"other",mission,spec) is None
    page["has_more"]=True
    assert mw.sample(c,"us",mission,spec) is None
    assert all(call.args[0]=="GET" for call in c._request.call_args_list)


def test_interval_guards():
    a=dict(tick=1,node="leo_freeflyer",rocket="s",pressure=[315,315],temp=311,cooler=7,
           aboard=dict(lox=162.46262,lh2=18.10241))
    b=dict(a,tick=8,aboard=dict(lox=161.76537,lh2=17.64073))
    out=mw.interval(a,b)
    assert out["observed_loss_t_per_tick"]["lh2"]==pytest.approx(.06595,abs=.00001)
    assert 60 < out["cooling_kw_if_all_vented"] < 66
    for change in (dict(rocket="x"),dict(pressure=[220,315]),dict(tick=80),dict(aboard=dict(lox=180,lh2=15))):
        assert mw.interval(a,dict(b,**change)) is None
    surface=dict(node="malapert_ridge",tick=1,rocket="s",units=1,stock={"regolith":3})
    assert mw.interval(surface,dict(surface,tick=5,units=2,stock={"regolith":1}))==dict(
        ticks=4,unit_change=1,net_stock_t_per_tick={"regolith":-.5})


def test_bids_and_windows():
    row=dict(id="r",bid_deadline_tick=11,accepting_bids=True,payout=500)
    feed=dict(tick=10,rfps=[row,dict(row,accepting_bids=False)])
    assert mw.calls_for_bids(feed,10)["offers"][0]["bond_at_ceiling"]==50
    assert not mw.calls_for_bids(feed,11)["offers"]
    assert mw.calls_for_bids(feed,50)["status"]=="stale"
    spec=dict(kits=[],cargo={},land=True,not_before_tick=126740,orbit="llo_depot")
    spec["from"]="leo_freeflyer"
    assert lunar_review.scan(industry.mine.CAT,spec,126500)["first"]==126740


def test_split_and_slots():
    routes=[(99,20,200,4),(101,40,300,16)]
    assert not seed_search.choose(routes,15.9,False)
    assert seed_search.choose(routes,15.9,True)==(40,300,(20,200))
    assert not seed_search.choose(routes[1:],15.9,True)
    with pytest.raises(ValueError):
        industry.Scenario(stride=2,slot=2).check()
    with pytest.raises(ValueError):
        industry.Scenario(arrays=0).check()
    r=industry.simulate(industry.Scenario(max_units=8,stride=3,slot=1))
    assert r["units"]==8
    assert abs(r["mass_error_t"])<1e-5


def test_equal_repair_periods(tmp_path):
    from company.ledger import Ledger
    import json
    ledger=Ledger(tmp_path/"repairs.db")
    assert mw.repair_audit(ledger.db,150) is None
    ledger.commit("f1",1,"Supply flight to leo_return: propellant to dodge debris",100)
    ledger.close("f1")
    for tick in (49,50,99,100,101,150,151):
        key=str(tick)
        ledger.open_order(key,"maintenance",None,"repair",0,[{"kind":"repair_assembly"}],0,tick)
        ledger.update_order(key,"done",[dict(ok=tick!=101,tick=tick,summary="robotic repair restored a (1.03t parts)")])
    audit=mw.repair_audit(ledger.db,150)
    assert audit["span"]==50 and audit["before"]["parts_t"]==2.06
    assert audit["after"]["repairs"]==1 and audit["after"]["parts_t"]==1.03


def test_late_lift():
    observation=dict(tick=126576,aboard=dict(lox=156.301,lh2=14.288),missing=dict(silicon=2.854),
                     interval=dict(observed_loss_t_per_tick=dict(lox=.07835,lh2=.04567)))
    result=mw.last_lift(observation,dict(tick=126755,required=191.049))
    assert result["latest_nominal_dispatch"]==126738
    assert [r["lifts"] for r in result["cases"]]==[2,2]
    assert result["cases"][0]["tonnes"]==pytest.approx(55.338)
    protected=mw.last_lift(dict(observation, missing={}), dict(tick=126755,required=191.049))
    assert [r["lifts"] for r in protected["cases"]]==[1,2]
    assert mw.last_lift(observation,dict(tick=126580)) is None
