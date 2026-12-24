import json
from unittest.mock import Mock

import pytest

from tools import belt_review, chase_review as cr, competitor_review, seed_search


def read(name):
    return json.loads((cr.PLAN/name).read_text())


def test_replay():
    result = cr.benchmark()
    assert result == read("chase-results.json")
    assert result["approved_usd"]==0 and result["decision"]=="hold"
    case = result["rates"]["recent"]
    best = result["scenarios"]["independent_x8"]
    assert case["after"]["independent_x8"]["shortfall"]==case["gap"]-best["delta"]
    assert case["after"]["independent_x8"]["shortfall"]>0
    # At material value and the measured drill share, no build rate beats even the slower pace.
    late = result["rates"]["baseline"]["after"]
    assert late["independent_x4"]["shortfall"]>late["independent_x16"]["shortfall"]>0


def test_expired():
    rival = competitor_review.review(read("competitor-input.json"))
    search = read("belt-results.json")
    rival.update(tick=rival["tick"]+300,remaining=rival["remaining"]-300)
    result = cr.compare(rival,search)
    assert all(x["expired"] for x in result["scenarios"].values())
    assert result["candidate"] is None
    rival["remaining"]-=1
    with pytest.raises(ValueError):
        cr.compare(rival,search)


def test_empty_search_is_an_answer():
    rival = competitor_review.review(read("competitor-input.json"))
    search = dict(read("belt-results.json"), best={})
    search["best_direct"] = dict(search["best_direct"], delta=dict(materials=-4210072))
    result = cr.compare(rival,search)
    assert result["candidate"] is None and result["scenarios"]=={} and result["sites"]==0
    assert result["rates"]["recent"]["gap"]>0 and result["rates"]["recent"]["after"]=={}


def test_energy():
    obs = dict(tick=100,node="malapert_ridge",packed_kits=0)
    assert cr.power_check(obs, None, 133) is None
    assert cr.power_check(obs, None, 100)["deficit"] is None
    feed = dict(tick=100,public_utilities=[])
    power = cr.power_check(dict(obs,factory_battery_kwh=0),feed,101)
    assert power["deficit"]==15 and power["listings"]==power["kits"]==0
    assert cr.power_check(obs,dict(feed,tick=50),100)["listings"] is None


def test_rescan(tmp_path,monkeypatch):
    monkeypatch.setattr(competitor_review,"capture",lambda d:read("competitor-input.json"))
    scan = Mock(return_value={})
    monkeypatch.setattr(seed_search,"search",scan)
    monkeypatch.setattr(belt_review,"compare",lambda *a:read("belt-later.json"))
    save = lambda p,s:p.write_text(s)
    cr.refresh(tmp_path,save)
    scan.assert_called_once_with(136300,141120)
    cr.refresh(tmp_path,save)
    assert scan.call_count==1
    assert cr.benchmark(tmp_path)["candidate"]["site"]=="nea_ryugu"
    (tmp_path/"belt-forecast.json").write_text(json.dumps(read("belt-results.json")))
    cr.refresh(tmp_path,save)
    assert scan.call_count==2
