import json
import socket

import pytest

from tools import solar as s


@pytest.fixture
def data():
    return s.read(s.ROOT/"plan/solar-input.json")


def test_replay(data, monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *args: pytest.fail("offline only"))
    result=s.study(data)
    assert not result["dispatch"] and not result["approved_usd"]
    assert all(f["blocks"] for f in result["farms"])
    assert result["commercial"]["credited_income"]==0
    assert json.loads(json.dumps(result,allow_nan=False))==s.read(s.ROOT/"plan/solar-results.json")


def test_bad_price(data):
    data["sector"]["clearing_price_usd"]+=1
    with pytest.raises(ValueError):
        s.study(data)


def test_supply(data):
    market=data["sector"]
    assert s.incremental(market,100,30)<30*s.capital.price(market,30)
    with pytest.raises(ValueError):
        s.incremental(market,-1,0)


def test_transport_and_scale(data):
    geo=s.farm(data,"geo_ring")
    best=geo["best"]
    assert best["tankers"]==3 and best["wait"]==56
    assert "Debris or collision limit" in geo["blocks"]
    assert s.farm(data,"meo_ring")["best"]["tankers"]==4 and s.farm(data,"sso_polar")["best"] is None
    assert s.transport(data,"geo_ring",500) is None
    assert all(x["stress_net"]<x["net"] for x in s.scale(data,best))
    data["remaining"]=1
    assert s.scale(data,best)==[]
    with pytest.raises(ValueError):
        s.hardware(data,solar_array=9)


def test_priority():
    r=s.allocate(35,0,100,dict(bus=5,cooling=5,production=4,service=20),.8)
    assert r["battery"]==20 and r["used"]["service"]==r["used"]["production"]==0
    assert abs(r["error"])<1e-8
    r=s.allocate(0,30,100,dict(cooling=5,production=20,service=20),.8)
    assert r["used"]["production"]==5 and r["battery"]==20
    assert s.allocate(0,20,100,dict(bus=10,cooling=10),.8)["battery"]==0


def test_grid():
    r=s.network(100,{"first":(15,.5),"second":(100,.2),"excluded":(100,.01)},.1,10,.5)
    assert r["sales"]==pytest.approx({"first":15,"second":28.2})
    assert r["gross"]==pytest.approx(4.32)
    assert s.network(100,{},.1,10,.5)["gross"]==0


def test_depot(data):
    r=s.depot(data)
    assert r["usable"]<sum(r["fuel"].values())==pytest.approx(27)
    assert r["energy_error"]<1e-6 and r["earth_ice_margin"]<0
    assert 0<r["ten_batch_ice_limit"]<r["max_delivered_ice_price"]
    assert r["free_ice_payback_batches"]==4
    assert s.depot(data,ice=0)["usable"]==0
    assert s.depot(data,sun=0)["reason"]=="bus brownout"
    assert s.depot(data,cooler=0)["vented"]>r["vented"]
    assert s.depot(data,ticks=1)["water_left"]>0
    assert s.depot(data,radiators=0)["reason"]=="thermal limit"
    with pytest.raises(ValueError):
        s.depot(data,ice=999)


def test_replication(data):
    stock=data["station_stock"]["leo_return"]
    r=s.replicate(data,stock)
    assert r["events"][0]["added"]==3 and r["units"]>4
    for k,q in r["bom"].items():
        reserve=r["reserved_parts"] if k=="structural_parts" else 0
        assert stock[k]==pytest.approx(r["remaining"][k]+q*(r["units"]-1)+reserve)
    assert s.replicate(data,{})["units"]==1


def test_extraction_and_swarm(data):
    assert s.extraction(data,.65)["ticks"]<s.extraction(data,.05)["ticks"]
    with pytest.raises(ValueError):
        s.extraction(data,0)
    r=s.swarm(data,100)
    assert r["threshold"]==264 and r["completion"]==800
    assert r["ideal_revenue_proxy"]<r["materials_proxy"]
