import json
from unittest.mock import patch

import pytest

from tools import orbital_market as market


@pytest.fixture
def sample():
    return market.read(market.SAMPLE)


def test_offline_reproduction(sample):
    with patch("socket.socket.connect", side_effect=AssertionError("network")):
        result = market.analyze(sample)
    assert result == json.loads(market.SAMPLE.with_name("orbital-results.json").read_text())
    assert result["market_changes"]["zero_g_manufacturing"]["supply_delta"] > 27
    assert result["orders"] == result["recent_trades"] == 0


def test_rank_and_limits(sample):
    rows = market.analyze(sample)["scenarios"]
    assert len(rows) == 12
    assert rows[0]["product"] == "zero_g_biopharma"
    assert rows[0]["unverified_inputs"] == ["refined_rare", "water_ice"]
    assert rows[0]["batches"] == 39
    for row in rows:
        assert sum(row["inputs_t"].values()) <= sample["rocket"]["payload"]
        assert row["output_t"] <= (5 if row["mode"] == "configured" else 50)
        assert row["cost_usd"] <= sample["budget"]
        assert row["production_ticks"] <= sample["wait_limit"]
        assert row["expected_net_usd"] == pytest.approx(.9 * row["sale_usd"] - row["cost_usd"], abs=1.5)


def test_reserve_constraints(sample):
    a,b = sample["hubs"]
    assert market.reserves(sample,a)["alternative_builds"][market.D.BANK] == 10
    assert set(market.reserves(sample,b)["holds"]) == {"repair parts", "avionics"}
    a["contact"] = False
    r = market.analyze(sample)
    assert all(x["status"] == "reserve hold" for x in r["scenarios"])
    assert sum(r["reserves"][a["node"]]["alternative_builds"].values()) == 0


def test_cost_includes_price_impact_once(sample):
    h = sample["hubs"][0]
    quote = lambda t: market.purchase(sample, h, "silicon", t)
    assert quote(10) > 10 * quote(1)
    sample["elasticity"] = 0
    assert quote(10) == pytest.approx(10 * 1.07 * h["prices"]["silicon"])


def test_shipment_lowers_price(sample):
    h = sample["hubs"][0]
    rows = list(market.options(sample,h,"zblan_fiber",50,1,16,.9,.1))
    assert rows[-1]["sale_usd"]/rows[-1]["output_t"] < rows[0]["sale_usd"]/rows[0]["output_t"]


def test_max_delivered_cost_excludes_replaceable_inputs(sample):
    r = market.analyze(sample)["scenarios"][0]
    h = sample["hubs"][0]
    silicon = market.purchase(sample,h,"silicon",r["inputs_t"]["silicon"]) * 1.08
    assert r["max_delivered_bundle_usd"] == pytest.approx(
        .9*r["sale_usd"] - r["rocket_usd"] - r["fuel_usd"] - silicon, abs=2)


def test_stress_avoids_all_exports(sample):
    result = market.analyze(sample, rate=.5, transit=32, success=.6, haircut=.25)
    assert all(r["expected_per_tick"] < 0 for r in result["scenarios"])


def test_small_budget(sample):
    sample["budget"] = 100
    assert all(r["status"] == "no feasible batch" for r in market.analyze(sample)["scenarios"])


@pytest.mark.parametrize("kwargs", [dict(rate=0),dict(haircut=1),dict(success=0),dict(transit=-1)])
def test_invalid(sample, kwargs):
    with pytest.raises(ValueError):
        market.analyze(sample, **kwargs)


def test_stale_snapshot(tmp_path):
    for key,tick in [("board",1),("book",2),("catalog",34)]:
        (tmp_path / (key+".json")).write_text(json.dumps(dict(tick=tick)))
    with pytest.raises(ValueError, match="32 ticks"):
        market.snapshot(tmp_path)


def test_mixes_preserve_new_unit_reserves(sample):
    h = sample["hubs"][0]
    m = market.reserves(sample,h)["mixes"]
    assert len(m) == 7
    for row in m:
        assert row["avionics_t"] + sample["avionics_floor"] <= h["avionics"]
        total = row["banks"] + row["yards"] + h["stations"]
        assert row["parts_t"] + total * sample["horizon"] * sample["parts_rate"] <= h["parts"]
    h["parts"] = sample["horizon"] * sample["parts_rate"] * h["stations"] + 9
    assert not market.reserves(sample,h)["mixes"]
