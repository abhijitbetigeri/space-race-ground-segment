import json
import sqlite3

import pytest

from tools import lunar_review, race_intel


def board(tick, values, start=100):
    return dict(tick=tick,epoch_start_tick=start,epoch_length_ticks=100,
                leaderboard=[dict(rank=i+1,score=dict(company_id=k,name=k,
                   net_economic_value=v,epoch_value_added=gain,infrastructure_revenue=v/2))
                   for i,(k,v,gain) in enumerate(values)])


def test_growth_and_threat(tmp_path):
    data = board(120,[("rival",400,20),("us",300,60),("fast",200,100)])
    result = race_intel.track(tmp_path,data,"us")
    view = result["windows"]["Epoch"]
    assert view["threat"]=="fast" and view["target"]=="rival"
    assert view["rows"][0]["eta"]==50 and view["rows"][0]["required"]==2.25
    assert view["rows"][0]["extra"]==0 and view["rows"][0]["changes"]["infra"] is None
    race_intel.track(tmp_path,data,"us")
    with sqlite3.connect(tmp_path/"decisions.db") as db:
        assert db.execute("select count(*) from standings").fetchone()[0]==1
    data=board(140,[("fast",500,400),("us",350,110),("rival",330,-50)])
    view=race_intel.track(tmp_path,data,"us")["windows"]["20 ticks"]
    top=view["rows"][0]
    assert top["move"]==2 and top["rate"]==15 and top["changes"]["infra"]==150
    assert top["eta"] is None and top["extra"]==15
    data=board(200,[("us",555,0)],200)
    views=race_intel.track(tmp_path,data,"us")["windows"]
    assert list(views)==["Epoch"] and views["Epoch"]["rows"][0]["rate"] is None


def test_missing_history(tmp_path):
    race_intel.track(tmp_path,board(111,[("us",100,1)]),"us")
    data=board(130,[("new",500,100),("us",200,-10)])
    windows=race_intel.track(tmp_path,data,"us")["windows"]
    assert windows["19 ticks"]["rows"][0]["closing"] is None
    assert windows["Epoch"]["rows"][0]["eta"] is None
    data["axis"]="other"
    with pytest.raises(ValueError):
        race_intel.track(tmp_path,data,"us")


def test_receipts():
    with sqlite3.connect(":memory:") as db:
        db.execute("create table orders(tick,state,actions,receipts,planner)")
        def record(tick,rocket,kind,ok,state):
            action=dict(kind=kind,assembly_id=rocket)
            receipt=dict(ok=ok,tick=tick,summary="mass ratio violation")
            db.execute("insert into orders values (?,?,?,?,?)",
                       (tick,state,json.dumps([action]),json.dumps([receipt]),"expedition"))
        record(1,"a","refuel_assembly",True,"done")
        record(2,"b","refuel_assembly",True,"done")
        record(3,"a","refuel_assembly",False,"failed")
        record(4,"a","refuel_assembly",True,"open")
        record(5,"a","launch_transit",True,"done")
        proof=lunar_review.evidence(db,dict(rocket="a",since=2))
        assert proof["accepted"]==0 and proof["rejected"]==proof["mix_errors"]==1
        assert proof["last_load"]=="Unresolved"
        result=lunar_review.review({}, {}, dict(rocket="a",evidence=proof),7)
        assert "choices" not in result and "arrival" in result["message"]


def test_stock_and_scan(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(lunar_review.astro,"transfer",lambda *args:SimpleNamespace(dv_total=3.8))
    monkeypatch.setattr(lunar_review.expedition,"LOOK_TICKS",5)
    spec={"from":"leo","orbit":"moon","land":True,"kits":["mn_factory_s_v1"]}
    mission=dict(rocket="a")
    stock=dict(tick=100,rocket="a",node="leo",payload_t=31,
               aboard=dict(lox=0,lh2=0),depot=dict(lox=300,lh2=50))
    now=lunar_review.review({},spec,mission,100,stock)
    assert now["choices"][0]["short"]=={} and now["measured"]
    stale=lunar_review.review({},spec,mission,101,stock)
    assert not stale["measured"] and stale["choices"][0]["short"] is None
    assert stale["choices"][0]["tick"]>=104
    assert "choices" not in lunar_review.review({},spec,dict(mission,site="mine"),101)
