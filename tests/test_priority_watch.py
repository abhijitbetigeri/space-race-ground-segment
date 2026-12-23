import json
import pytest
from tools import industry_watch as watch, priority_watch as pw, lunar_production as lp


def test_select_replacement_and_exclude_abandoned():
    first=dict(name="old",body="moon",mine={})
    replacement=dict(first,name="new")
    cfg=dict(abandoned=["old"],expeditions=[first],expeditions_on_hold=[replacement])
    assert lp.selected(cfg)==(replacement,"On hold")
    assert lp.selected(dict(cfg,expeditions_on_hold=[]))==(None,"No lunar plan")
    assert lp.selected(dict(cfg,expeditions=[replacement]))==(replacement,"Active plan")


def test_stream_is_minimal_and_rates_are_deltas():
    class Client:
        def stream_page(self,seq,limit):
            self.calls.append((seq,limit))
            ship=dict(assembly_id="ship",health=.26,node_id="leo",fuel_t=119,private="omit")
            station=dict(assembly_id="sat",label="cs-1",node_id="leo",power_ratio=.5)
            return dict(company_id="us",latest_seq=100,packets=[
                dict(kind="telemetry_pulse",tick=i,data=dict(assemblies=[ship,station],
                     orbital_compute_revenue_usd=i*50,beamed_power_revenue_usd=100-i)) for i in [5,9]])
    client=Client()
    client.calls=[]
    s=pw.stream(client,"us",dict(rocket="ship"),[dict(node="leo")])
    assert client.calls==[(0,1),(52,48)]
    assert s["compute"]==50 and s["power"] is None
    assert s["ship"]["fuel_t"]==119 and "private" not in s["ship"]
    assert s["telemetry"]["leo"]["impaired"]==1
    with pytest.raises(ValueError):
        pw.stream(client,"other",{},[])


def test_repair_stock():
    board=dict(hubs=[dict(node="leo",stations=[["a","compute",.6],["b","yard",.9]],
                          contact=True,parts_t=10,avionics_t=.31)])
    cfg=dict(repair_below=.8,parts_per_station_tick=.1,supply_horizon_ticks=50)
    r=pw.upkeep(board,cfg,None)[0]
    assert r["due"]==r["severe"]==1 and r["runway"]==44 and r["gap"]==-1.1
    assert len(r["alerts"])==2


def test_held_plan_without_previous_fuel(monkeypatch):
    spec=dict(name="moon-mine-2",body="moon",mine={},dest="malapert_ridge",land=True,
              kits=["mn_factory_s_v1"],max_dv_km_s=4.1,max_stores=3,max_tankers=2,
              cargo=dict(structural_parts=6.,silicon=4.,avionics=5.1),orbit="llo_depot",**{"from":"leo_freeflyer"})
    cat=watch.read(watch.ROOT/"tests/fixtures/nodes.json")
    assert pw.lunar_review.scan(cat,spec,1)["count"]==0         # the cheapest flight costs 4.57 km/s: under the old limit there is none
    spec["max_dv_km_s"]=4.6
    assert pw.lunar_review.scan(cat,spec,1)["count"]>0
    monkeypatch.setattr(pw.lunar_review,"scan",lambda *args:dict(choices=[],count=0,
                        minimum_burn=None,payload=30.8))
    monkeypatch.setattr(pw,"productivity",lambda c:{})
    rows=pw.compare_loads({},spec,{},1,None,dict(first=4))
    assert rows[0]["minimum"] is None and rows[0]["ship_gap"] is None
    assert rows[0]["staging"]["stores"]==3
    assert rows[0]["staging"]["tolerance"]==pytest.approx(3.32,abs=.001)
    assert rows[0]["staging"]["headroom"]>0         # was negative while each km/s was charged 1.2 times


def test_saved_sweep():
    rows=json.loads((watch.ROOT/"plan/lunar-stress.json").read_text())
    light=[r for r in rows if r["cargo"] in (pw.ROBUST_LOAD,pw.SILICON_LOAD)]
    full=[r for r in rows if r not in light]
    assert len(light)==8 and all(r["starts"]==82 and r["success"]==r["max_sets"]==0 for r in light)     # 3.8 t of avionics: the miner and refinery need 4.38
    assert len(full)==4 and all((r["success"],r["min_sets"],r["max_sets"])==(48,0,2) for r in full)
    assert lp.trial(pw.ROBUST_LOAD,"medium",True,True,yield_fraction=.75)["copies"]==0       # 7 before nights had their real cold and repairs needed power: this load is not robust
    assert lp.trial(pw.SILICON_LOAD,"medium",True,True,yield_fraction=.85)["copies"]==0


def test_staging_protects_dry_goods():
    spec=dict(max_stores=3,keep=dict(avionics=5,silicon=8))
    check=pw.staging_check(pw.fuel.departure_fuel(24.9,True,4.6),pw.ROBUST_LOAD,spec)
    assert check["stores"]==3 and check["headroom"]==pytest.approx(20.345,abs=.001)
    assert check["supply_lifts"]==2 and check["dry_credit"]==pytest.approx(4.135,abs=.001)
