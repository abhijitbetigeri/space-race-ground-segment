import json
from unittest.mock import patch

import pytest

from tools import orbital_p0 as p


@pytest.fixture
def data():
    return json.loads((p.ROOT/"plan/orbital-p0-input.json").read_text())


def test_offline_replay(data):
    with patch("socket.socket.connect",side_effect=AssertionError("network")):
        r=p.analyze(**data)
    assert r==json.loads((p.ROOT/"plan/orbital-p0.json").read_text())
    assert r["decision"]=="hold" and r["approved_usd"]==0
    assert r["designs"][p.D.BANK]["basis"]==148000
    assert r["designs"][p.D.YARD]["basis"]==161000
    assert r["ranked_per_tonne"][0]==p.D.HUB_COMPUTE
    a,b=r["hubs"]
    assert a["full"]["banks"]==29 and b["full"]["yards"]==21
    assert b["half"]["yards"]==0
    assert sum(h["full_plan_stress"]["after_upkeep"]["50"] for h in (a,b))==-1131329
    assert a["market"]["metal_cost_with_fee"]==287028
    assert all(h["zero"]["net"]==0 for h in (a,b))
    assert all(x["best"] is None and x["local_batches"]==0 for h in (a,b) for x in h["market"]["recipes"])


def test_credit_follows_the_receipts(data):
    designs,_=p.appraise(data["cat"])
    assert p.CREDIT[p.D.BANK]*148000==pytest.approx(118400) and p.CREDIT[p.D.YARD]==.88
    for d in designs.values():
        assert d["net_full"]==pytest.approx(d["credit"]*d["basis"]-d["stock_credit_lost"])
    assert designs[p.D.BANK]["net_full"]==54701


def test_conservation_and_tick_capacity(data):
    designs,_=p.appraise(data["cat"])
    for h in data["hubs"]:
        for rate in (1,3):
            result=p.expand(h,designs,throughput=rate)
            yards=h["assets"][p.D.YARD]["units"]
            for step in result["schedule"]:
                assert step["capacity"]==yards*rate
                assert step["banks"]+step["yards"]<=step["capacity"]
                yards+=step["yards"]
            for k,v in result["consumed"].items():
                assert v+(result["extra_reserve"] if k=="structural_parts" else 0)<=h["available"][k]
            assert result["elapsed"]<=40


def test_missing_resources_and_limits(data):
    designs,_=p.appraise(data["cat"])
    h=data["hubs"][0]
    h["assets"][p.D.BANK]["room"]=1
    assert p.expand(h,designs)["banks"]<=1
    assert p.expand(dict(h,reserve_short=True),designs)["blocked"]
    h["assets"].pop(p.D.YARD)
    assert p.expand(h,designs)["blocked"]
    data["book"]["tick"]-=4
    with pytest.raises(ValueError):
        p.analyze(**data)


def test_matching_and_fee(data):
    hub=data["hubs"][0]
    orders=data["book"]["orders"]
    template=orders[0]
    stamp=data["book"]["tick"]
    for change in (dict(company_id="us"),dict(expires_tick=stamp),dict(node_id="other")):
        orders.append(dict(template,commodity="silicon",limit_price=1,**change))
    assert p.analyze(**data)["hubs"][0]["market"]["recipes"][0]["missing"]["silicon"]==.3
    orders.extend([dict(template,commodity="silicon",limit_price=100,remaining_qty=.3),
                   dict(template,side="buy",commodity="structural_parts",limit_price=3000,remaining_qty=1.25)])
    routes=p.analyze(**data)["hubs"][0]["market"]["recipes"]
    best=next(r for r in routes if r["recipe"]=="fabricate_parts")["best"]
    assert best["batches"]==1
    assert best["quoted_margin"]==pytest.approx(1.25*3000*.995-(1.4*300+.3*100)*1.005)
    assert best["cash_required"]==pytest.approx(452.25)


def test_protect_mission():
    cfg=dict(repair_below=.8,parts_per_station_tick=.04,supply_horizon_ticks=170,
             avionics_target_t=2.5,expeditions=[dict(name="lunar",cargo={"silicon":3},**{"from":"leo"})])
    h=p.hub_snapshot("leo",10,[],dict(silicon=5,avionics=21),cfg)
    assert h["available"]["silicon"]==2
    with pytest.raises(ValueError):
        p.hub_snapshot("leo",10,[],dict(metals=float("nan")),cfg)


def test_appraisal_requires_control():
    r=dict(receipt="one",confirmed=True,isolated=True,units=2,start=1,end=2,
           before=100,after=150,control_before=100,control_after=120)
    assert p.matched_appraisal(r)==dict(net=30,per_unit=15)
    assert p.matched_appraisal(dict(r,isolated=False)) is None
    assert p.matched_appraisal(dict(r,units=0)) is None


def test_same_quote_not_counted_twice(data):
    order=data["book"]["orders"][0]
    order["id"]="order"
    data["book"]["orders"].append(order)
    with pytest.raises(ValueError,match="duplicate"):
        p.analyze(**data)
    assert p.matched_appraisal(dict(confirmed=True,isolated=True,receipt="partial")) is None


def test_partial_depth_and_local_substitution():
    orders=[dict(side="sell",commodity="metals",remaining_qty=1,limit_price=2),
            dict(side="sell",commodity="metals",remaining_qty=1,limit_price=8),
            dict(side="buy",commodity="parts",remaining_qty=1,limit_price=20)]
    q=p.quote({"metals":2},{"parts":1},{"metals":1},orders,{"metals":4},0,1)
    assert q["input_cost"]==6 and q["cash_required"]==2 and q["quoted_margin"]==14
    q=p.quote({"metals":2},{"parts":1},{"metals":1},orders,{"metals":4},0,2)
    assert q["quoted_margin"] is None
    assert q["missing"]=={"metals":1} and q["unsold"]=={"parts":1}
