import json
import math
import sqlite3

import pytest

from tools import rival_growth as rg

PRICES = dict(avionics=30000, structural_parts=3563.81, silicon=1800)


def rows(rates, ticks=25, per_tonne=2000, infra=1000):
    out, tick, physical, belt, revenue = [[0, 0, 0, 0, 0]], 0, 0, 0, 0
    for x in rates:
        tick, belt, revenue = tick+ticks, belt+x*ticks, revenue+infra*ticks
        physical += x*ticks*per_tonne
        out.append([tick, physical+revenue, physical, revenue, belt])
    return out


def test_split_and_doubling():
    data = rows([10*2**(i/4) for i in range(16)])
    assert all(abs(s["rest"]) < 1e-6 for s in rg.steps(data))
    fit = rg.growth(data, 0, 400)
    assert fit["doubling"] == pytest.approx(100)
    assert fit["per_tonne"] == pytest.approx(2000)
    assert fit["exponential_error"] < fit["linear_error"]
    line = rg.growth(rows([100+50*i for i in range(16)]), 0, 400)
    assert line["linear_error"] < 1e-6 < line["exponential_error"]
    assert rg.growth(data, 0, 50) is None


def test_debt_accrues_at_catalog_interest():
    # Public leader rows at ticks 136298 and 136334.
    a = rg.implied_debt(dict(net_economic_value=47704840197.55898, capital_efficiency=3445.0873967150774))
    assert a == pytest.approx(9_847_208, abs=5)
    assert a*rg.INTEREST*36 == pytest.approx(13_900_522-13_847_208, rel=.01)
    assert rg.implied_debt(dict(net_economic_value=4159271, capital_efficiency=1.03981775)) == pytest.approx(0, abs=1)


def test_tonnes_are_not_the_score():
    data = [[0, 0, 0, 0, 0], [10, -50, -50, 0, 5000], [20, 3e7, 3e7, 0, 5000]]
    assert rg.mismatches(data) == dict(mined_without_gain_t=5000, gained_without_mining_usd=30000050)
    built = rg.built_per_tonne(rg.BANK)
    stock = rg.stock_per_tonne(dict(lox=1350, metals=1750, silicon=2400))
    # The leader's 1,694-3,943 per tonne fits built hardware, never surface stock.
    assert stock < 200 < 1694 < 3943 < built


def test_required_growth():
    assert rg.required(100, 1100, 5000, 7) == 12
    assert rg.required(100, 1100, 5000, 7, stop=400, after=2) == pytest.approx(5+(2800+1200)/1000)
    assert rg.required(100, 1100, 5000, 7, stop=5000, after=2) == 12
    assert rg.latest_start(100, 1100, 12, 2, 20) == 600
    assert rg.latest_start(100, 1100, 12, 2, 5) is None
    with pytest.raises(ValueError):
        rg.required(1100, 1100, 1, 1)
    assert rg.when(141120) == "2026-12-24 03:32"


def test_report(tmp_path):
    path = tmp_path/"s.db"
    with sqlite3.connect(path) as db:
        db.execute("create table standings(tick integer primary key, epoch_start integer, scores text)")
        for t in range(0, 1001, 100):
            scores = dict(us=dict(nev=100*t, physical=0, infra=100*t, belt=0),
                          them=dict(nev=1000*t+5000, physical=900*t, infra=100*t, belt=t), late=dict(nev=1))
            db.execute("insert into standings values(?,?,?)", (t, 0, json.dumps(scores)))
    r = rg.report(path, "us", "them", 2000, 1500)
    assert r["rival_hour"]["span"] == 700 and r["rival_day"]["span"] == 1000
    assert r["gap"] == 905000 and r["stop_tick"] == 1500
    assert r["required"]["last hour"] == pytest.approx(1905)
    assert r["required"]["stops, keeps hardware"] == pytest.approx(905+500+50)
    assert r["required"]["stops, loses hardware"] < r["required"]["stops, keeps hardware"]


def test_cash_uses_are_small_or_negative():
    one = rg.bank_flight(PRICES)
    assert one["units"]*rg.BANK["avionics"] == pytest.approx(one["avionics"])
    assert 0 < one["net"] < 300_000 and one["even_after"] < 700
    assert rg.bank_flight(PRICES, before=100)["net"] < 0
    series = rg.bank_series(PRICES)
    assert series["flights"] < 10 and one["net"] < series["net"] < 1e6
    metals = rg.bank_series(PRICES, 300, 952)
    assert series["net"] < metals["net"] < 3e6
    assert rg.bank_series(PRICES, 300, 50) == dict(flights=0, net=0, cost=0)
    # Even the densest module in the catalog cannot pay for its launch.
    assert rg.kit_flight(30526) < 0
    assert rg.impact(1e-9) == pytest.approx(1) and rg.impact(10, 10) > rg.impact(10)
    assert math.isfinite(one["cost"])
