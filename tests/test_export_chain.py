import json
from dataclasses import replace
from unittest.mock import patch

import pytest

from tools import export_chain as chain
from tools.export_settlement import reconcile


@pytest.fixture
def data():
    return chain.market.read(chain.market.SAMPLE)


@pytest.fixture
def case():
    return chain.Case(start_tick=120896, rare_grade=.23, ice_grade=.18, return_t=25)


@pytest.fixture(scope="module")
def report():
    return chain.market.read(chain.market.SAMPLE.with_name("export-chain.json"))


def test_offline_search(data, case, report):
    with patch("socket.socket.connect",side_effect=AssertionError("network")):
        result = chain.search(data,case)
    assert result["by_line_count"] == report["by_line_count"]
    assert result["best_line_count"] == 3
    assert result["decision"] == "research only"


def test_shared_load_and_budget(report):
    for plan in report["by_line_count"]:
        jobs = plan["lines"]
        surface, tug = plan["surface"], plan["tug"]
        assert sum(s["tonnes"] for s in surface["shots"]) == pytest.approx(tug["cargo_t"])
        assert tug["cargo_t"] <= 54.5 and tug["propellant_t"] <= 240
        assert all(s["tonnes"] <= 50 and s["kwh"] <= 7440.00001 for s in surface["shots"])
        assert surface["depot_tick"] <= tug["depart"] < tug["arrival"]
        assert min(j["launch"] for j in jobs) >= tug["arrival"]
        assert len({j["launch"] for j in jobs}) == len(jobs)
        assert max(j["production_end"] for j in jobs) <= min(j["return_departure"] for j in jobs)
        assert all(j["return_departure"] - (j["launch"]+8) <= 40 for j in jobs)
        for k, t in plan["lunar_cargo_t"].items():
            assert sum(j["inputs_t"].get(k,0) for j in jobs) == pytest.approx(t)
        assert surface["refining_batches"]*.48 == pytest.approx(
            plan["lunar_cargo_t"]["refined_rare"] + surface["retained_refined_t"])
        cost = sum(j["vehicle_and_silicon_usd"] for j in jobs) + plan["surface_usd"] + tug["cost_usd"]
        assert plan["total_cost_usd"] == pytest.approx(cost)
        assert cost <= 5e6


@pytest.mark.parametrize("change", [dict(returns=0),dict(rare_grade=0),dict(drivers=0),
    dict(rare_reserve_t=.1),dict(budget=200),dict(reserved=9900000),dict(propellant_t=1),
    dict(horizon=1),dict(tug_t=.1),dict(processors=0)])
def test_impossible_campaign(data, case, change):
    result = chain.search(data,replace(case,lines=1,**change))
    assert result["decision"] == "hold" and result["by_line_count"] == []


def test_risk_and_maintenance(data, case):
    assert chain.search(data, replace(case,return_t=5))["decision"] == "hold"
    assert chain.search(data, replace(case,return_success=0))["decision"] == "hold"
    data["hubs"][0]["parts"] = 0
    assert chain.search(data,case)["holds"] == ["repair parts"]


def test_ice_is_optional_for_fiber(data, case):
    r = chain.search(data,replace(case,ice_grade=0,lines=1))
    assert r["by_line_count"][0]["surface"]["ice_t"] == 0


def test_only_count_confirmed_traced_receipts(report):
    plan = report["by_line_count"][2]
    event = dict(tick=1,line=1,flight="f1",product="zblan_fiber",tonnes=20,confirmed=True)
    made = dict(event,receipt="a",kind="produced")
    landed = dict(event,receipt="b",kind="returned")
    sold = dict(event,receipt="c",kind="sold",usd=123)
    expense = dict(receipt="d",kind="expense",tick=1,confirmed=True,usd=100)
    r = reconcile(plan,[made,landed,sold,sold,expense,dict(sold,receipt="e",confirmed=False)])
    assert r["recorded_cash_delta_usd"] == 23
    assert r["sold_t"] == 20 and r["outstanding_t"] == 52
    for bad in [[sold],[landed],[made,dict(landed,flight="other")],[made,landed,sold,dict(sold,usd=5)],
                [made,dict(made,receipt="e",line=2)],[made,landed,dict(sold,product="metals")]]:
        with pytest.raises(ValueError):
            reconcile(plan,bad)
