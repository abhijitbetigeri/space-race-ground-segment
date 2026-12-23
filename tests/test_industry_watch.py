import json
import sqlite3

import pytest

from company.capital import choose
from company.fuel import supply_schedule
from tools import industry_watch as watch


def test_schedule():
    assert supply_schedule({"lox":54,"lh2":1},10,41,2)[1] == [10,24]
    assert not supply_schedule({"lox":54,"lh2":1},11,41,2)[1]
    assert not supply_schedule({"lox":54,"lh2":1},10,41,1)[1]
    assert not supply_schedule({"lh2":5},42,41,1)[1]
    with pytest.raises(ValueError):
        supply_schedule({"lh2":-1},10,41,2)


def test_rate_and_reserves():
    case = dict(name="mining",ticks=10,cost=100,delta=200,low=50,blocks=[])
    rows = [case, dict(case,name="export",ticks=1,delta=21,low=5),
            dict(case,name="orbital",delta=1000,low=-10)]
    assert choose(rows,200,50,50,[])["pick"]=="export"
    assert choose(rows,199,50,50,[])["pick"]=="Hold cash"
    assert choose(rows,200,50,50,["stale"])["pick"]=="Hold cash"
    rows[1]["blocks"]=["blocked"]
    assert choose(rows,200,50,50,[])["pick"]=="mining"


def test_profit_and_receipt_coverage():
    line = dict(line=1,product="metal",output_t=2)
    events = [dict(line=1,flight="a",product="metal",tonnes=2,confirmed=True,
                   kind=k,receipt=k,tick=1,usd=100) for k in ("produced","returned","sold")]
    mined = dict(receipt="ore",kind="extracted",tonnes=4,product="ore",tick=1,confirmed=True)
    cost = dict(receipt="cost",kind="expense",usd=110,tick=1,confirmed=True)
    campaign = dict(plan=dict(lines=[line]), records=[mined,mined,cost,*events])
    assert watch.actuals(campaign,1)["profit"] is None
    campaign["costs_complete"]=True
    result=watch.actuals(campaign,1)
    assert (result["mined"],result["made"],result["profit"])==({"ore":4},2,-10)
    events[-1]["confirmed"]=False
    assert watch.actuals(campaign,1)["profit"] is None
    campaign["records"].append(dict(cost,usd=1))
    with pytest.raises(ValueError):
        watch.actuals(campaign,1)


def test_snapshot_and_journal(tmp_path,monkeypatch):
    cfg=watch.read(watch.ROOT/"company/config.json")
    hub=dict(node=cfg["hubs"][0]["node"],stations=[],limit=100,risk_pct=100,
             debris_t=0,parts_t=100,avionics_t=19,contact=True,stowed=0)
    board=dict(tick=10,at=0,held=False,unresolved=0,orders=dict(open=0),
               cash=1e8,promised=0,hubs=[hub])
    sector=dict(tick_world_supply=100,demand_capacity=200,base_price_usd=1000)
    cat=dict(tick=10,earth_spaceports=[dict(id=cfg["hubs"][0]["port"],
             manufacturing_cost_mult=1,propellant_cost_mult=1)],
             macro_economy=dict(sectors=dict(orbital_compute=sector,beamed_energy=sector)))
    score=dict(company_id=cfg["company_id"],net_economic_value=20,belt_tonnage_extracted=0)
    ranks=dict(tick=10,leaderboard=[dict(rank=1,score=score)])
    for name,obj in dict(board=board,catalog=cat,ranks=ranks).items():
        (tmp_path/(name+".json")).write_text(json.dumps(obj))
    monkeypatch.setattr(watch,"ledger",lambda path: ([(10,20,15,3)],{},0))
    state=watch.snapshot(tmp_path)
    assert state["holds"] and state["pick"]=="Hold cash"
    assert state["hubs"][0]["gaps"]["avionics"]==-1
    assert "Collision or debris gate" in state["hubs"][0]["blocks"]
    for _ in range(2):
        watch.publish(tmp_path,state)
    with sqlite3.connect(tmp_path/"decisions.db") as db:
        assert db.execute("select count(*) from decisions").fetchone()[0]==1
    assert "__STATE__" not in (tmp_path/"index.html").read_text()


def test_search_rejects_unobserved_stock():
    spec = dict(name="replay",kits=["mn_factory_s_v1"],land=True,orbit="llo_depot",**{"from":"leo_freeflyer"})
    # The historical 121676 ledger used a 36 t payload, before the cargo reduction.
    spec = dict(spec, cargo={"structural_parts":15.2, "avionics":5.1})
    flight = dict(window=[4.064647437859439,121821,132], fuel_state="supply",
                  fuel_tick=121676,short=dict(lox=14.624,lh2=42.191))
    cat = watch.read(watch.ROOT/"tests/fixtures/nodes.json")
    # Its deficits were priced by the old rules and imply more oxygen than the flight needs now: no stock may be inferred.
    assert watch.alternatives(cat,spec,flight,121694) is None
    # The same stock, 183.866 t oxygen and 4.040 t hydrogen, against today's price of the flight.
    flight.update(window=[4.5673969601688995,121821,132],short=dict(lox=11.948,lh2=41.569))
    result = watch.alternatives(cat,spec,flight,121694)
    assert result["best"]==result["start"]==121697 and result["covered"]==0      # every departure costs the same, so the first loses least hydrogen
    assert result["total"]==pytest.approx(40.969,abs=.005)
    del flight["short"]["lh2"]
    assert watch.alternatives(cat,spec,flight,121694) is None
