import json

import pytest

from company import service
from tools import free_research as research, industry_watch

PRICES=dict(structural_parts=8305,silicon=2141,metals=1312)
RECIPE=dict(id="fabricate_parts",inputs=dict(metals=1.4,silicon=.3),outputs=dict(structural_parts=1.25))


def test_cached_mode_cannot_start_live_service(monkeypatch,tmp_path,capsys):
    def forbidden(*args,**kwargs):
        raise AssertionError("research mode reached a controller, rules build or network path")
    monkeypatch.setattr(service,"Company",forbidden)
    monkeypatch.setattr(service.bridge,"limits",forbidden)
    monkeypatch.setattr(service.subprocess,"Popen",forbidden)
    monkeypatch.setattr(industry_watch,"refresh",forbidden)
    monkeypatch.setattr(industry_watch,"refresh_pulses",forbidden)
    monkeypatch.setattr(industry_watch,"ledger",lambda: ([],{},None))
    monkeypatch.setattr(service,"ROOT",tmp_path)
    folder=tmp_path/"data/industry"
    folder.mkdir(parents=True)
    company_id=json.loads((research.ROOT/"company/config.json").read_text())["company_id"]
    for name in ("board","catalog","ranks"):
        (folder/(name+".json")).write_text(json.dumps(dict(tick=123,leaderboard=[
            dict(rank=3,score=dict(company_id=company_id))])))
    assert service.main(["--research"])==0
    out=json.loads(capsys.readouterr().out)
    assert out["approval_required"] and not out["dispatch"] and out["authorized_usd"]==0
    assert out["options"]==[]
    with pytest.raises(SystemExit):
        service.main(["--research","--dry-run"])


def test_threshold_and_payload():
    for cap in [0,1.4,5.6]:
        result=research.cargo_trial(PRICES,650000,RECIPE,4.04,cap)
        for name in ["baseline","best","conservative"]:
            opt=result[name]
            assert opt["fabrication_per_tick"]<=cap+1e-8
            assert sum(opt["cargo"].values())==pytest.approx(54.3)
            assert min(opt["cargo"].values())>=0
        assert result["savings_per_tick"]>=result["conservative_savings"]>=0
    assert result["stress_per_tick"]<0 and result["conservative_savings"]<500      # 0 with the hull once assumed, 464 with the measured one


def test_free_observations_only():
    class OnlyFree:
        def _request(self,method,path,params,retry):
            assert (method,path,retry)==("GET","/v1/company/theater/leo_return",False)
            return dict(company_id="us",tick=99,assemblies={"one":dict(
                node_id="leo_return",label="yd-1",unit_count=4,health=.85,
                policy=dict(enabled=True,recipe="fabricate_parts",duty_cycle=.5))})
    cfg=dict(hubs=[dict(node="leo_return",port="port")],company_id="us",parts_per_station_tick=.04)
    yards=research.yards(OnlyFree(),cfg)
    assert yards["leo_return"]["units"]==2
    board=dict(tick=99,hubs=[dict(node="leo_return",stations=[["yd-1","yard",1]])])
    cat=dict(tick=99,recipes=[RECIPE],spot_prices_by_hub={"port":PRICES},
             processes=dict(physics=dict(recipe_mastery_cap=1.12)))
    audit=dict(matched=1,breakdown=dict(rocket=400000),end=99)
    assert research.scope(board,cat,cfg,audit,yards)["options"][0]["capacity"]==pytest.approx(2.8)
    assert research.scope(board,dict(cat,tick=140),cfg,audit,yards)["options"]==[]
    assert research.scope(board,cat,cfg,dict(audit,end=1),yards)["options"]==[]
