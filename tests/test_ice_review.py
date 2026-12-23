from unittest.mock import Mock

import pytest

from tools import ice_review as ice, mission_watch, solar


def test_replay():
    data = solar.read(solar.ROOT/"plan/ice-input.json")
    result = ice.review(data)
    assert result == solar.read(solar.ROOT/"plan/ice-results.json")
    assert result["measured_yield"] is None and result["decision"]=="hold"
    assert all(r["per_t"] > r["shared_per_t"] > data["ceiling"] for r in result["routes"])
    assert result["routes"][3]["per_t"] > result["routes"][1]["per_t"]
    assert all(r["new_stations"]==0 for r in result["existing"])
    row = result["existing"][0]
    assert row["plan"]["banks"]==27 and row["sensitivity"]["0"] < 0
    data["hubs"][0]["reserve_short"]=True
    assert ice.review(data)["existing"][0]["plan"]["banks"]==0


def test_receipt_filter():
    point = dict(node_id=ice.SITE,direct_survey=True,revealed_deposits={"water_ice":0})
    def packet(tick, **kw):
        return dict(tick=tick,kind="assay_discovery",data=dict(point,**kw))
    bad=[packet(30,node_id="elsewhere"),packet(31,direct_survey=False),packet(29,revealed_deposits={})]
    assert ice.assay(bad) is None
    assert ice.assay([packet(18),*bad,packet(15)])==dict(tick=18,raw_ice=0)


def test_survey():
    cells={"moon:-75:0":{"g":{"water_ice":.18}},"moon:-85:0":{"g":{"water_ice":2.19}}}
    assert ice.nearest(cells)["raw_ice"]==2.19
    assert ice.nearest({"moon:0:0":cells["moon:-85:0"]}) is None


def test_theater():
    client=Mock()
    a=dict(label="mn-parts-s-1",node_id=ice.SITE,health=0,last_power_ratio=0,
           active_fault=dict(anomaly_code="thermal_bus",sensors=dict(bus_temp_k=201)))
    page=dict(tick=1,company_id="us",assemblies={"a":a},inventories={ice.SITE:{}},has_more=False)
    client._request.return_value=page
    def sample():
        return mission_watch.sample(client,"us",dict(site=ice.SITE,rocket="test"),{})
    old=sample()
    assert old["units"]==0 and old["wrecks"]==1 and old["thermal"][0]["temp"]==201
    assert "water_ice" not in old["stock"]
    page["tick"]=2
    page["inventories"][ice.SITE].update(water_ice=2,structural_parts=30,avionics=8)
    new=sample()
    assert "water_ice" not in mission_watch.interval(old,new)["net_stock_t_per_tick"]
    daylight=dict(solar_flux=.8,ticks_to_lighting_change=25)
    assert ice.recovery(new,daylight)["local_build_blocked"]
    a["health"]=1
    assert not ice.recovery(sample(),daylight)["local_build_blocked"]
    assert ice.recovery(sample(),{})["local_build_blocked"]


@pytest.mark.parametrize("rate,loss", [(0,0),(1,1),(2,0)])
def test_bad_route(rate,loss):
    with pytest.raises(ValueError):
        ice.delivery(100,rate,7000,loss)
