import json
from pathlib import Path

import pytest

from tools import industry, swarm_review as sw


def test_fit_accounts_for_stock_and_repairs():
    bom = industry.blueprint("solar").bom
    ore = sum(industry.requirements(bom,{})[0].values())
    assert industry.affordable_batch(50,bom,{},2*ore)==2
    assert industry.affordable_batch(50,bom,bom,2*ore)==3
    assert industry.affordable_batch(50,bom,bom,2*ore,1)==2
    assert industry.affordable_batch(50,bom,{},ore-.01)==0
    assert industry.affordable_batch(1,bom,bom,0)==1
    with pytest.raises(ValueError):
        industry.Scenario(fit_reserves=1).check()


def test_independent_failures(tmp_path,monkeypatch):
    monkeypatch.setattr(sw.build_audit,"audit",lambda path:dict(approved_usd=0,decision="hold",tick=90))
    reports = sw.collect(tmp_path, Path("fake.db"))
    assert reports["construction"]["tick"]==90
    assert reports["recovery"]["error"]=="FileNotFoundError"
    summary = sw.summarize(reports,dict(ticks=dict(standings=100),research={}))
    assert summary["workers"]==["construction"]
    assert summary["issues"] and "batch" not in summary


def test_empty_forecast_is_not_an_error(tmp_path,monkeypatch):
    monkeypatch.setattr(sw.build_audit,"audit",lambda path:dict(approved_usd=0,decision="hold",tick=90))
    data = json.loads((sw.ROOT/"plan/belt-later.json").read_text())
    data["best"] = {}
    (tmp_path/"belt-forecast.json").write_text(json.dumps(data))
    report = sw.collect(tmp_path, Path("fake.db"))["capacity"]
    assert report["result"]=="no candidate" and "error" not in report


def test_current_then_expired():
    reports = dict(recovery={"tick":136114},construction={"tick":136090},
                   capacity=json.loads((sw.ROOT/"plan/capacity-results.json").read_text()))
    chase = dict(tick=136114, remaining=5006,
                 scenarios={"independent_x8":{"delta":4111276146}},
                 rates={"recent":{"gap":10490676147}})
    state = dict(ticks=dict(standings=136114),research=dict(chase=chase))
    result = sw.summarize(reports,state)
    assert result["batch"]["uplift"]==731271163
    assert result["batch"]["shortfall"]["recent"]==10490676147-4842547309
    assert result["batch"]["zero"]==4703221 and result["approved_usd"]==0
    empty = dict(tick=136100,end=141120,first=None,approved_usd=0,decision="hold",result="no candidate",
                 least_bad=dict(site="nea_apophis",materials=-4210073),trials=[])
    none = sw.summarize(dict(reports,capacity=empty),state)
    assert none["result"]=="no candidate" and "batch" not in none
    assert any("No candidate" in x and "nea_apophis" in x for x in none["issues"])
    assert not any("unavailable" in x or "Refresh" in x for x in none["issues"])
    alone = sw.summarize(dict(reports,capacity=empty),dict(ticks=dict(standings=136114),research={}))
    assert alone["result"]=="no candidate" and any("No candidate" in x for x in alone["issues"])
    assert "Refresh trajectory search" in sw.summarize(dict(reports,capacity=dict(empty,end=141119)),state)["issues"]
    chase.update(tick=136300,remaining=4820)
    state["ticks"]["standings"]=136300
    stale = sw.summarize(reports,state)
    assert "batch" not in stale and "Refresh trajectory search" in stale["issues"]
