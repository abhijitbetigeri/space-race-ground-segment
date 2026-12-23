from unittest.mock import patch

import pytest

from tools import export_frontier as ef, export_chain as chain, export_settlement


@pytest.fixture(scope="module")
def report():
    with patch("socket.socket.connect",side_effect=AssertionError("network")):
        return ef.analyze(ef.market.read(ef.SAMPLE))


def test_replay(report):
    assert report == ef.market.read(ef.SAMPLE.with_name("export-screen.json"))
    assert report["approved_usd"] == report["orbital_sale_credit"] == 0
    assert report["race"]["required_increment"] == report["race"]["after_replication_per_tick"] > 0
    assert len(report["replication"]) == 6 and all(r["sets"]==0 for r in report["replication"])     # that load no longer multiplies: no credit
    assert len(report["asteroid"]) == 8
    for row in report["asteroid"]:
        assert row["credited_revenue"] == 0 and not row["verified_pgm_deposit"]
        assert not row["routes"] or row["outbound"]


def test_cycle_bounds_and_sales(report):
    for name, rows in report["lunar"].items():
        for row in rows:
            best = row["best"]
            if not best:
                continue
            assert best["tonnes"] <= (5 if name=="configured" else 25)*best["returns"]
            assert sum(best["cargo"].values()) <= 54.5
            assert sum(j["output_t"] for j in best["lines"]) == pytest.approx(best["tonnes"])
            sales = row["repeated_sales"]
            lot = row["repeated_first_lot"]
            if sales:
                assert len(sales)*(lot["ore"]+lot["regolith"]) <= 500 + 1e-6
                assert len(sales)*lot["cargo"]["water_ice"] <= 500 + 1e-6
                assert sales[0]["net"] == lot["net"]
                assert row["repeated_net"] == sum(s["net"] for s in sales)
            assert all(s["sale"]<=131040 for s in sales)
            assert all(a["sale"]<b["sale"] for a,b in zip(sales,sales[1:]))
            if name in ("stress","configured"):
                assert row["cheapest_positive"] is None and not sales


def test_product_eligibility_and_mass():
    data = ef.market.read(ef.SAMPLE)
    case = chain.Case()
    with pytest.raises(ValueError):
        ef.screen(data,case,"pgms")
    with pytest.raises(chain.Hold):
        chain.surface(case,dict(refined_rare=1,thorium_isotopes=1,water_ice=0))
    site = chain.surface(case,dict(thorium_isotopes=3.5,water_ice=0))
    assert site["raw_rare_t"] == 20 and site["regolith_t"] == 15
    with pytest.raises(chain.Hold):
        chain.surface(chain.Case(rare_reserve_t=34),dict(thorium_isotopes=3.5,water_ice=0))


def test_missing_provenance(report):
    plan = report["lunar"]["larger"][0]["best"]
    with pytest.raises(ValueError,match="traced returns"):
        export_settlement.reconcile(plan,[dict(kind="sold",line=1,flight="a",tonnes=1,
            product="refined_rare",tick=1,receipt="1",confirmed=True,usd=58500)])


def test_suppress_stale_or_uncalibrated_data():
    data = ef.market.read(ef.SAMPLE)
    data["ticks"]["book"] -= 100
    with pytest.raises(ValueError):
        ef.analyze(data)
    data["sectors"]["beamed_energy"]["clearing_price_usd"] += 1
    assert "power" not in ef.utilization(data)["gross_change_by_percent"]
