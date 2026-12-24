import json
import math
import sqlite3
import sys
from unittest.mock import patch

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


def saved(name):
    return json.loads((rg.ROOT/"plan"/name).read_text())


def test_waves_and_doubling():
    up = [[t, 0, 30e6*2**(t/200), 0, t] for t in range(0, 1001, 25)]
    top = up[-1][2]
    down = [[t, 0, top*(1-(t-1000)/2000), 0, 1000] for t in range(1025, 1501, 25)]
    again = [[t, 0, down[-1][2]+(t-1500)*1e6, 0, t] for t in range(1525, 1801, 25)]
    first, second = rg.waves(up+down+again)
    assert (first["start"], first["end"], first["peak"]) == (0, 1000, top)
    assert (second["start"], second["end"]) == (1500, 1800) and second["physical"] == pytest.approx(300e6)
    assert rg.fastest_doubling(up) == pytest.approx(200)
    # A slow leak without a climb is no wave.
    assert rg.waves(down) == []


def test_crossing():
    curve = [[100, 0], [200, 1000], [400, 5000]]
    assert rg.value(curve, 0) == 0 and rg.value(curve, 150) == 500
    assert rg.value(curve, 500) == 5000+100*20
    assert rg.value([*curve, [800, 5000], [1000, 5000]], 3000) == 5000          # the ore is gone
    assert rg.crossing(0, 1000, 1, 1, 50, curve) == 250
    assert rg.crossing(0, 1000, 1, 1, 50, curve, cost=20) == 251
    assert rg.crossing(0, 1000, 1, 100, 50, curve, limit=2000) is None
    # A rival that stops after 10 ticks is 100 further ahead for good.
    assert rg.crossing(0, 1000, 0, 10, 50, curve, climb=10) == 255


def test_sites_add_up():
    one = [[100, 10], [200, 10]]
    both = rg.stack(one, one, 2, first=50, every=100)
    assert rg.value(both, 100) == 15 and rg.value(both, 150) == 20 and rg.value(both, 1000) == 20
    assert rg.stack(one, one, 1) == one


def test_report_replay():
    out = json.loads(json.dumps(rg.report(saved("rival-history.json"), saved("mission-curves.json"))))
    assert out == saved("rival-results.json")
    split = out["pace"]["3000"]["rival"]
    assert split["nev"] == pytest.approx(split["physical"]+split["infra"], abs=5000)
    late = lambda name: out["crossing"][name]["140126"]["last 3000 ticks"]
    # Stuck at three builds a tick, or on half a million tonnes of ore, the mine never catches the pace of the last 3,000 ticks.
    assert late("three builds a tick") is None and late("500 kt of ore") is None
    assert late("unlimited ore")["after_landing"] < late("doubles as fast as second place at its best")["after_landing"]


def test_capture(tmp_path):
    path = tmp_path/"s.db"
    with sqlite3.connect(path) as db:
        db.execute("create table standings(tick integer primary key, epoch_start integer, scores text)")
        for t in range(0, 1001, 100):
            scores = dict(us=dict(nev=100*t+.4, physical=0, infra=100*t, belt=0), late=dict(nev=1))
            if t < 1000:
                scores["gone"] = dict(nev=1, physical=0, infra=0, belt=0)
            scores["them"] = dict(nev=1000*t+5000, physical=900*t, infra=100*t, belt=t)
            db.execute("insert into standings values(?,?,?)", (t, 0, json.dumps(scores)))
    kept = rg.capture(path, "us", "them", back=300)
    assert [r[0] for r in kept["ours"]] == [700, 800, 900, 1000] and kept["ours"][-1][1] == 100000
    with pytest.raises(ValueError):
        rg.capture(path, "us", "gone")


CASES = {                              # every curve of plan/mission-curves.json: ticks, then what differs from the first
    "unlimited ore": (1000, {}),
    "3 Mt of ore": (1000, dict(ore=3e6)),
    "2 Mt of ore": (1000, dict(ore=2e6)),
    "2 Mt of ore, banks from 5,000 units": (1000, dict(ore=2e6, switch=5000)),
    "500 kt of ore": (1000, dict(ore=5e5)),
    "three builds a tick": (4000, dict(law="fixed3")),
    "40 assemblies opened per look": (700, dict(opened=40)),
    "second ship 82 ticks later": (800, dict(ships=2)),
    "two ships together": (800, dict(ships=2, every=1)),
    "bare site, 500 kt of ore": (1000, dict(ore=5e5, stock=0)),
    "bare site, three builds a tick": (4000, dict(law="fixed3", stock=0)),
}


def simulate(ticks, ore=math.inf, switch=20_000, opened=8, law="sum", ships=1, every=82, stock=1, phase=8):
    """moon-mine-4 as configured, on the site as registered, with the stock that is there: [ticks after landing, value]."""
    from tests import test_mine_planner as t
    spec = next(e for e in json.loads((rg.ROOT/"company/config.json").read_text())["expeditions"] if e["name"] == "moon-mine-4")
    facts = json.loads((rg.ROOT/"company/evidence.json").read_text())["missions"][spec["evidence"]]
    site = t.M.make_site("ridge", {"regolith": facts["regolith grade, permille"]["model"]/1000,
                                   "rare_earths": facts["rare earth grade, permille"]["model"]/1000}, reserves=ore)
    ship = {"kits": [dict(t.P.SEED_KIT, blueprint=k, label=spec["labels"][k]) for k in spec["kits"]], "cargo": spec["cargo"]}
    server, memory, out = t.Server(site, law=law, ships=ships, every=every, manifest=[ship]*ships), {}, []
    server.cx.tick = server.cx.landed = phase
    for c, q in t.STOCK.items():
        server.cx.inv[c] = server.cx.inv.get(c, 0)+q*stock
    with patch.object(t.P, "MAX_OPEN", opened):
        for i in range(ticks):
            server.arrive(i)
            batches, memory = t.P.plan({"node": "site", "grades": site.grades, "dark_ticks": 28, "switch_units": switch}, server.view(), memory)
            for actions, _ in batches:
                server.apply(actions)
            server.cx.step()
            out.append([i+1, round(server.cx.value())])
    return out


def test_saved_curve_is_still_the_simulators():
    # Loose on purpose: a small change of the simulator is fine, another growth rate needs new curves.
    told = dict(saved("mission-curves.json")["usd"]["unlimited ore"])
    now = dict(simulate(400))
    for t in (200, 300, 400):
        assert .5 < now[t]/told[t] < 2, (t, now[t], told[t])


def test_cash_uses_are_small_or_negative():
    one = rg.bank_flight(PRICES)
    assert one["units"]*rg.BANK["avionics"] == pytest.approx(one["avionics"])
    assert 0 < one["net"] < 300_000 and one["even_after"] < 700
    assert rg.bank_flight(PRICES, before=100)["net"] < 0
    series = rg.bank_series(PRICES)
    assert series["flights"] < 10 and one["net"] < series["net"] < 1e6
    # Even the densest module in the catalog cannot pay for its launch.
    assert rg.kit_flight(30526) < 0
    assert rg.impact(1e-9) == pytest.approx(1) and rg.impact(10, 10) > rg.impact(10)
    assert math.isfinite(one["cost"])


if __name__ == "__main__":             # new curves for plan/mission-curves.json, about two minutes; name some to get only those
    names = sys.argv[1:] or CASES
    print(json.dumps({name: [r for r in simulate(CASES[name][0], **CASES[name][1]) if r[0] % (25 if CASES[name][0] <= 1000 else 250) == 0]
                      for name in names}))
