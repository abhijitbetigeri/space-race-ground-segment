import json
from pathlib import Path
import sqlite3

import pytest

from tools import growth_discovery as g

CAT = json.loads((Path(__file__).parent / "fixtures/industry-catalog.json").read_text())
REC = {r["id"]: r for r in CAT["recipes"]}
MOD = {m["kind"]: m for m in CAT["modules"]}
BODY = dict(spectral_class="M", commodity_reserves_t=dict(
    metals=44000, pgms=110000, rare_earths=59000, thorium_isotopes=56000, regolith=0))


def series():
    return [(i, {"a": dict(physical=10+i if i <= 50 else 60-(i-50)*.01,
                           belt=min(i, 50)*4_000, rank=1 if i else 2)})
            for i in range(0, 601, 25)]


def test_quiet_after_mining_and_censoring():
    rows = series()
    result, = g.episodes(rows, "a")
    assert result["quiet_end"] == 550 and result["post_change"] == -5
    assert result["tonnes"] == 200_000
    assert g.episodes(rows[:20], "a")[0]["post_change"] is None
    rows[10][1]["a"]["belt"] += 1000
    assert g.episodes(rows, "a")[0]["quiet_end"] is None


def test_missing_samples_gaps_and_reset_dont_look_like_retention():
    for change in (None, 0, -10):
        rows = series()
        rows[10][1]["a"]["belt"] = change
        assert g.episodes(rows, "a")[0]["quiet_end"] is None
    assert g.episodes(series()[:6]+series()[9:], "a")[0]["post_change"] is None


def test_byproduct_metal_requires_actual_processor_headroom():
    trial = g.experiment(BODY, REC, MOD)
    assert trial["gain"]["matched"] == 0 < trial["gain"]["extra_25"]
    assert trial["trials"]["extra_25"]["recipes"][g.XENON] > 0
    for k, v in trial["trials"]["matched"]["loads"].items():
        assert v <= trial["base"]["loads"][k] + 1e-6
    v = trial["matched_spares"]["existing"]
    assert v["0"] > v["0.1"] > v["0.25"] > .75*v["0"]
    assert trial["base"]["gross_usd"] == v["0"]
    repair = trial["repair_sensitivity"]["existing"]["0.25"]
    assert repair["gain_vs_no_repair"] == round(v["0.25"] - .75*v["0"])
    assert repair["minimum_fraction_repaired"] == pytest.approx(.3825, abs=.0002)


def test_recipe_constraints_and_zero_metal():
    ores = dict(BODY["commodity_reserves_t"], metals=0)
    t = g.experiment(dict(BODY, commodity_reserves_t=ores, spectral_class="S"), REC, MOD)
    # Refining rare earths alone returns 0.3 t of metals per 1.6 t batch.
    assert t["base"]["gross_usd"] > 0
    assert t["base"]["recipes"]["refine_rare_earths"] > 0
    assert t["gain"]["unlimited"] > 0
    assert g.CARBONYL not in t["trials"]["unlimited"]["recipes"]
    with pytest.raises(ValueError):
        g.experiment(dict(BODY, commodity_reserves_t={"metals": -1}), REC, MOD)
    with pytest.raises(ValueError):
        g.recipe_trial(ores, REC, MOD, ("fabricate_zero_g_semiconductors",))


def test_offline_integration_excludes_used_body_and_rejects_stale(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        raise AssertionError("network not permitted")
    monkeypatch.setattr("socket.socket.connect", offline)
    used = "ast_m_0001"
    path = tmp_path / "ledger.db"
    with sqlite3.connect(path) as db:
        db.execute("create table kv(k,v)")
        scan = dict(at=580, found={used: BODY, "ast_m_0002": BODY})
        db.execute("insert into kv values('belt_scan:nea-low',?)", (json.dumps(scan),))
        db.execute("insert into kv values(?,?)", ("mine:site:"+used+":0:0:memory", "{}"))
    with sqlite3.connect(tmp_path/"decisions.db") as db:
        db.execute("create table standings(tick,scores)")
        db.executemany("insert into standings values(?,?)", [(t, json.dumps(s)) for t,s in series()])
    scores = dict(company_id="a", name="us", net_economic_value=55,
                  belt_tonnage_extracted=200000, physical_off_earth_assets_value=55)
    ranks = dict(tick=600,leaderboard=[dict(rank=1,score=scores)])
    data = g.discover(tmp_path, path, ranks, dict(CAT, tick=600))
    assert data["approved_usd"] == 0 and data["decision"] == "hold"
    assert [r["body"] for r in data["candidates"]] == ["ast_m_0002"]
    assert data["competitors"][0]["quiet_count"] == 1
    with pytest.raises(ValueError):
        g.discover(tmp_path, path, ranks, dict(CAT, tick=501))
