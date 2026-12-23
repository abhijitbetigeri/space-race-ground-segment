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


def test_current_then_expired():
    reports = dict(recovery={"tick":136114},construction={"tick":136090},
                   capacity=json.loads((sw.ROOT/"plan/capacity-results.json").read_text()))
    chase = dict(tick=136114, remaining=5006,
                 scenarios={"independent_x8":{"delta":5488489737}},
                 rates={"recent":{"gap":10490676147}})
    state = dict(ticks=dict(standings=136114),research=dict(chase=chase))
    result = sw.summarize(reports,state)
    assert result["batch"]["uplift"]==1377599503
    assert result["batch"]["shortfall"]["recent"]==3624586907
    assert result["batch"]["zero"]<0 and result["approved_usd"]==0
    chase.update(tick=136300,remaining=4820)
    state["ticks"]["standings"]=136300
    stale = sw.summarize(reports,state)
    assert "batch" not in stale and "Refresh trajectory search" in stale["issues"]
