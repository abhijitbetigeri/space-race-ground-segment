import json

import pytest

from tools import capacity_review as c


def forecast():
    return json.loads((c.ROOT/"plan/belt-later.json").read_text())


def test_reverse_bom():
    assert c.target(8, 0)==1
    assert c.target(8, 500000)==8598
    assert c.target(8, 500000,.95)==8168
    assert c.target(4, 500000)==c.mine.MAX_UNITS
    assert c.target(4, 1e9)==c.mine.MAX_UNITS
    for q in (-1,float("nan"),float("inf")):
        with pytest.raises(ValueError):
            c.target(8,q)


def test_guard_duplicate_and_stale_grid():
    data = forecast()
    rows = data["best"]["independent_x8"]["sites"]
    assert c.duration(rows[0])==3600
    with pytest.raises(ValueError):
        c.duration(dict(rows[0],arrival=rows[0]["arrival"]+1))
    rows[1]["site"] = rows[0]["site"]
    with pytest.raises(ValueError):
        c.portfolio(data,8,"sized")


def test_empty_search_reports_no_candidate():
    data = forecast()
    data["best"] = {}
    data["best_direct"]["delta"]["materials"] = -4210072.8
    study = c.review(data)
    assert study["result"]=="no candidate" and study["trials"]==[] and study["first"] is None
    assert study["least_bad"]["materials"]==-4210073 and study["approved_usd"]==0
    data["best_direct"] = None
    assert c.review(data)["least_bad"] is None
    data["best"] = {"shared":{}}
    with pytest.raises(KeyError):
        c.review(data)


def test_replay():
    study = c.review(forecast())
    assert study==json.loads((c.ROOT/"plan/capacity-results.json").read_text())
    original, sized, buffer, compact = study["trials"][:4]
    assert sized["cost"]==original["cost"] and compact["cost"]<sized["cost"]
    assert sized["materials"]>buffer["materials"]>original["materials"]
    assert abs(sized["zero"])<.01*sized["materials"] and study["approved_usd"]==0
    for row in study["trials"]:
        for site in row["sites"]:
            assert site["units"]<=site["limit"]<=10000
            assert site["mined_t"]<=(50000 if row["stress"] else 500000)
    adaptive, low, low_sized = study["trials"][-3:]
    assert low["credit"]==low_sized["credit"]==.79 and sized["credit"]==.88
    assert 0<low_sized["materials"]-low["materials"]<sized["materials"]-original["materials"]
    assert adaptive["strategy"]=="adaptive"
    assert adaptive["materials"]==sized["materials"]
    assert adaptive["sites"][0]["stop"]=="insufficient reserves for one copy"
    assert adaptive["sites"][0]["limit"]==10000
