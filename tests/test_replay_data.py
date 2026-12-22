"""Replay data: loaders, at-or-before lookups and the pure merge steps.

Nothing here touches the network. The checks on the real timeline run only
when `python -m replay.build_timeline` has produced replay/out/timeline.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from replay import build_timeline as bt  # noqa: E402
from replay import data  # noqa: E402

REAL_OUT = ROOT / "replay" / "out"

TIMELINE = """tick,source,cash,debt,nev,revenue_total,rev_per_tick,n_stations,min_health,mean_health
100,local_db,4000000,0,,0,0,0,,
101,local_db,3999000.5,0,,335.2,335.2,1,0.98,0.98
112,hub_snapshot,3999500,,-1200.25,4000,340.1,2,0.5,0.75
"""
STATIONS = """tick,label,node,health,temp_k
101,beam1,leo_freeflyer,0.98,286.1
112,geo1,geo_ring,0.5,270
112,beam1,leo_freeflyer,1,285.5
"""
WORLD = """tick,node,collision_risk_pct,debris_t,source
50,leo_freeflyer,15.9,0,manual
80,geo_ring,3.1,1,manual
120,leo_freeflyer,100,21.7,recorder
"""
MARKET = """tick,sector,price_usd,world_supply,demand_capacity,source
60,beamed_energy,397.9,40.5,127.7,manual
90,beamed_energy,197.8,293.6,,manual
130,beamed_energy,121.39,697.05,153.37,recorder
"""
DECISIONS = """tick,phase,kind,item,node,cash_usd,note
10,leo,stand,qualification,earth_malindi,-2000,"one run, matched"
20,leo,deploy,yard1,leo_freeflyer,0,
"""


@pytest.fixture
def out(tmp_path, monkeypatch):
    for name, text in (("timeline.csv", TIMELINE), ("stations.csv", STATIONS),
                       ("world.csv", WORLD), ("market.csv", MARKET),
                       ("decisions.csv", DECISIONS)):
        (tmp_path / name).write_text(text)
    monkeypatch.setattr(data, "OUT_DIR", tmp_path)
    return tmp_path


# ---------------------------------------------------------------- loaders

def test_load_timeline_parses_numbers_and_blanks(out):
    rows = data.load_timeline()
    assert [r["tick"] for r in rows] == [100, 101, 112]
    assert all(isinstance(r["tick"], int) and isinstance(r["n_stations"], int) for r in rows)
    assert rows[0]["nev"] is None and rows[0]["min_health"] is None
    assert rows[0]["cash"] == 4000000.0 and rows[0]["debt"] == 0.0
    assert rows[2] == {"tick": 112, "source": "hub_snapshot", "cash": 3999500.0, "debt": None,
                       "nev": -1200.25, "revenue_total": 4000.0, "rev_per_tick": 340.1,
                       "n_stations": 2, "min_health": 0.5, "mean_health": 0.75}


def test_load_stations_world_market_decisions(out):
    assert data.load_stations()[0] == {"tick": 101, "label": "beam1", "node": "leo_freeflyer",
                                       "health": 0.98, "temp_k": 286.1}
    assert data.load_world()[2] == {"tick": 120, "node": "leo_freeflyer",
                                    "collision_risk_pct": 100.0, "debris_t": 21.7,
                                    "source": "recorder"}
    assert data.load_market()[1]["demand_capacity"] is None
    dec = data.load_decisions()
    assert dec[0]["cash_usd"] == -2000.0 and dec[0]["note"] == "one run, matched"
    assert dec[1]["note"] == "" and dec[1]["item"] == "yard1"


def test_loaders_return_copies(out):
    data.load_timeline()[0]["cash"] = -1
    assert data.load_timeline()[0]["cash"] == 4000000.0


def test_missing_file_names_the_build_command(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "OUT_DIR", tmp_path)
    for fn in (data.load_timeline, data.load_stations, data.load_world,
               data.load_market, data.load_decisions):
        with pytest.raises(FileNotFoundError, match="python -m replay.build_timeline"):
            fn()
    with pytest.raises(FileNotFoundError, match="python -m replay.build_timeline"):
        data.world_at(10, "geo_ring")


def test_rewritten_file_is_reloaded(out):
    assert len(data.load_world()) == 3
    assert data.world_at(500, "geo_ring")["tick"] == 80
    (out / "world.csv").write_text(WORLD + "300,geo_ring,100,207,recorder\n")
    assert len(data.load_world()) == 4
    assert data.world_at(500, "geo_ring")["tick"] == 300


# ---------------------------------------------------------------- lookups

def test_world_at(out):
    assert data.world_at(49, "leo_freeflyer") is None
    assert data.world_at(50, "leo_freeflyer") == {"tick": 50, "collision_risk_pct": 15.9,
                                                  "debris_t": 0.0, "source": "manual"}
    assert data.world_at(119, "leo_freeflyer")["tick"] == 50
    assert data.world_at(120, "leo_freeflyer") == {"tick": 120, "collision_risk_pct": 100.0,
                                                   "debris_t": 21.7, "source": "recorder"}
    assert data.world_at(10_000, "leo_freeflyer")["tick"] == 120
    assert data.world_at(79, "geo_ring") is None
    assert data.world_at(10_000, "no_such_node") is None


def test_market_at(out):
    assert data.market_at(59, "beamed_energy") is None
    assert data.market_at(60, "beamed_energy") == {
        "tick": 60, "price_usd": 397.9, "world_supply": 40.5,
        "demand_capacity": 127.7, "source": "manual"}
    # A blank in the latest sample stays None; it is not back-filled.
    assert data.market_at(100, "beamed_energy") == {
        "tick": 90, "price_usd": 197.8, "world_supply": 293.6,
        "demand_capacity": None, "source": "manual"}
    assert data.market_at(130, "beamed_energy")["source"] == "recorder"
    assert data.market_at(130, "orbital_compute") is None


def test_station_health(out):
    assert data.station_health("beam1") == [(101, 0.98), (112, 1.0)]
    assert data.station_health("geo1") == [(112, 0.5)]
    assert data.station_health("nope") == []


# ---------------------------------------------------------------- build steps

def test_station_filter_and_node_inference():
    assert [bt.is_station(x) for x in ("beam_c3", "yard1", "geo2", "Geo9", "lifter_g1",
                                       "Starter Lifter Mk-I", "", None)] == \
        [True, True, True, True, False, False, False, False]
    assert bt.infer_node("geo1") == "geo_ring"
    assert bt.infer_node("beam1") == bt.infer_node("yard1") == "leo_freeflyer"


def test_dedupe_pulses_prefers_more_assemblies():
    a = {"tick": 5, "assemblies": [], "cash": 1}
    b = {"tick": 5, "assemblies": [{"label": "beam1"}], "cash": 2}
    c = {"tick": 4, "assemblies": [], "cash": 3}
    d = {"tick": 4, "assemblies": [], "cash": 4}
    got = bt.dedupe_pulses([a, b, c, d])
    assert [p["tick"] for p in got] == [4, 5]
    assert got[0]["cash"] == 3          # tie: first seen
    assert got[1]["cash"] == 2          # more assemblies wins
    assert bt.dedupe_pulses([b, a])[0]["cash"] == 2


def test_local_rows_revenue_difference_and_station_stats():
    pulses = [
        {"tick": 10, "cash": 100.0, "credit_debt": 0.0, "beamed_power_revenue_usd": 0.0,
         "assemblies": [{"label": "Starter Lifter Mk-I", "node_id": "earth_malindi",
                         "health": 1.0, "bus_temp_k": 290.0}]},
        {"tick": 11, "cash": 90.0, "credit_debt": 5.0, "beamed_power_revenue_usd": 300.0,
         "assemblies": [{"label": "beam1", "node_id": "leo_freeflyer", "health": 0.9, "bus_temp_k": 286.0},
                        {"label": "yard1", "node_id": "leo_freeflyer", "health": 0.5, "bus_temp_k": 298.7},
                        {"label": "lifter2", "node_id": "leo_freeflyer", "health": 0.1, "bus_temp_k": 289.0}]},
        {"tick": 13, "cash": 95.0, "credit_debt": 5.0, "beamed_power_revenue_usd": 900.0,
         "assemblies": []},
    ]
    tl, st = bt.local_rows(pulses)
    assert [r["rev_per_tick"] for r in tl] == [0.0, 300.0, 300.0]   # 600 over 2 ticks
    assert [r["n_stations"] for r in tl] == [0, 2, 0]
    assert tl[1]["min_health"] == 0.5 and tl[1]["mean_health"] == pytest.approx(0.7)
    assert tl[0]["min_health"] is None and tl[0]["nev"] is None
    assert tl[1]["debt"] == 5.0 and tl[1]["source"] == "local_db"
    assert [(s["tick"], s["label"], s["node"], s["temp_k"]) for s in st] == \
        [(11, "beam1", "leo_freeflyer", 286.0), (11, "yard1", "leo_freeflyer", 298.7)]


def test_hub_rows_and_dedupe():
    snaps = [
        {"tick": 20, "cash": 1.0, "revenue_total": 10.0, "rev_per_tick": 2.5, "published_at": 1.0,
         "score": {"net_economic_value": -7.0}, "stations": []},
        {"tick": 20, "cash": 2.0, "revenue_total": 10.0, "rev_per_tick": 2.5, "published_at": 2.0,
         "score": {"net_economic_value": -8.0}, "stations": []},
        {"tick": 32, "cash": 3.0, "revenue_total": 40.0, "rev_per_tick": 790.0, "published_at": 3.0,
         "score": {"net_economic_value": 5.0},
         "stations": [{"label": "geo1", "health": 0.99, "temp_k": 271.2, "link": "x", "fault": False},
                      {"label": "lifter_g1", "health": 1.0, "temp_k": 280.0, "link": "x", "fault": False}]},
    ]
    kept = bt.dedupe_snapshots(snaps)
    assert [d["cash"] for d in kept] == [2.0, 3.0]      # later publish wins the tie
    tl, st = bt.hub_rows(kept)
    assert tl[0]["nev"] == -8.0 and tl[0]["debt"] is None and tl[0]["source"] == "hub_snapshot"
    assert tl[1]["rev_per_tick"] == 790.0 and tl[1]["n_stations"] == 1
    assert st == [{"tick": 32, "label": "geo1", "node": "geo_ring", "health": 0.99, "temp_k": 271.2}]


def test_revenue_series_keeps_finest_value_and_debt_readings():
    snaps = [
        {"tick": 12, "series": [[10, 337.2], [11, 337.4], [12, 337.5]],
         "receipts": [{"tick": 11, "ok": True,
                       "summary": "drew $80000 venture credit (+$78400 net cash after 2% fee $1600; "
                                  "debt now $600468 / $2500000)"}]},
        {"tick": 15, "series": [[10, 337.37], [13, 340.0], ["bad"]],
         "receipts": [{"tick": 11, "ok": True,
                       "summary": "drew $80000 venture credit (+$78400 net cash after 2% fee $1600; "
                                  "debt now $600468 / $2500000)"},
                      {"tick": 14, "ok": True,
                       "summary": "repaid $41535 venture credit (remaining debt $1894906)"},
                      {"tick": 14, "ok": True, "summary": "sent comms message msg-1"}]},
    ]
    assert bt.build_revenue_series(snaps) == [
        {"tick": 10, "rev_per_tick": 337.2}, {"tick": 11, "rev_per_tick": 337.4},
        {"tick": 12, "rev_per_tick": 337.5}, {"tick": 13, "rev_per_tick": 340.0}]
    assert bt.debt_readings(snaps) == [
        {"tick": 11, "kind": "borrow", "amount": 80000.0, "debt": 600468.0},
        {"tick": 14, "kind": "repay", "amount": 41535.0, "debt": 1894906.0}]


def test_load_revenue_series(out):
    (out / "revenue_series.csv").write_text("tick,rev_per_tick\n10,337.2\n13,0\n")
    assert data.load_revenue_series() == [{"tick": 10, "rev_per_tick": 337.2},
                                          {"tick": 13, "rev_per_tick": 0.0}]


def test_merge_timeline_hub_wins_overlap():
    local = [{"tick": t, "source": "local_db"} for t in (1, 2, 3)]
    hub = [{"tick": t, "source": "hub_snapshot"} for t in (3, 9)]
    merged, overlap = bt.merge_timeline(local, hub)
    assert [(r["tick"], r["source"]) for r in merged] == \
        [(1, "local_db"), (2, "local_db"), (3, "hub_snapshot"), (9, "hub_snapshot")]
    assert overlap == [3]
    st = bt.merge_stations([{"tick": 3, "label": "beam1"}, {"tick": 2, "label": "beam1"}],
                           [{"tick": 3, "label": "geo1"}], merged)
    assert [(r["tick"], r["label"]) for r in st] == [(2, "beam1"), (3, "geo1")]


def test_world_and_market_merge():
    manual_w = [{"tick": "5", "node": "geo_ring", "collision_risk_pct": "3.1", "debris_t": "1"},
                {"tick": "9", "node": "geo_ring", "collision_risk_pct": "4", "debris_t": "0"}]
    rec = bt.parse_world_jsonl(
        '{"tick": 9, "nodes": {"geo_ring": [100.0, 193.68], "eml4_shipyard": [6.04, 0]}, '
        '"macro": {"beamed_energy": [121.39, 697.05, 153.37]}}\n'
        '\n'
        '{"tick": 12, "nodes": {"geo_ring": [100.0, 189.0')      # torn last line
    assert len(rec) == 1
    world = bt.build_world(manual_w, rec)
    assert [(r["tick"], r["node"], r["source"]) for r in world] == \
        [(5, "geo_ring", "manual"), (9, "eml4_shipyard", "recorder"), (9, "geo_ring", "recorder")]
    assert world[2]["collision_risk_pct"] == 100.0 and world[2]["debris_t"] == 193.68
    manual_m = [{"tick": "4", "sector": "beamed_energy", "price_usd": "197.8",
                 "world_supply": "293.6", "demand_capacity": ""}]
    market = bt.build_market(manual_m, rec)
    assert market[0]["demand_capacity"] is None and market[0]["source"] == "manual"
    assert market[1] == {"tick": 9, "sector": "beamed_energy", "price_usd": 121.39,
                         "world_supply": 697.05, "demand_capacity": 153.37, "source": "recorder"}


def test_clean_decisions_sorts_and_reads_comments(tmp_path):
    p = tmp_path / "decisions.csv"
    p.write_text("# a comment\n# another\ntick,phase,kind,item,node,cash_usd,note\n"
                 "3432,leo,buy, propellant ,earth_malindi,-128520,415 t lox\n"
                 "3419,leo,stand,qualification,earth_malindi,-2000,\n"
                 "3432,leo,build,kit,earth_malindi,-1,second at same tick\n")
    rows = bt.clean_decisions(bt.read_input_csv(p))
    assert [(r["tick"], r["kind"]) for r in rows] == [(3419, "stand"), (3432, "buy"), (3432, "build")]
    assert rows[1]["item"] == "propellant" and rows[1]["cash_usd"] == -128520.0


def test_tick_gaps_and_fmt():
    assert bt.tick_gaps([1, 2, 3, 7, 8, 20], 1) == [(4, 6), (9, 19)]
    assert bt.tick_gaps([1, 2, 3, 7, 8, 20], 5) == [(9, 19)]
    assert [bt.fmt(v) for v in (None, 0.0, 4000000.0, 335.25, -0.001, 12)] == \
        ["", "0", "4000000", "335.25", "0", "12"]
    assert bt.fmt(0.98765, 4) == "0.9877"


# ---------------------------------------------------------------- real output

needs_build = pytest.mark.skipif(
    not (REAL_OUT / "timeline.csv").exists(),
    reason="run `python -m replay.build_timeline` first")


@needs_build
def test_real_timeline_sorted_without_duplicate_ticks(monkeypatch):
    monkeypatch.setattr(data, "OUT_DIR", REAL_OUT)
    rows = data.load_timeline()
    ticks = [r["tick"] for r in rows]
    assert ticks, "timeline.csv is empty"
    assert ticks == sorted(ticks)
    assert len(ticks) == len(set(ticks))
    assert {r["source"] for r in rows} <= {"local_db", "hub_snapshot"}
    assert all(r["nev"] is None for r in rows if r["source"] == "local_db")
    for r in rows:
        if r["n_stations"] == 0:
            assert r["min_health"] is None and r["mean_health"] is None
        else:
            assert 0.0 <= r["min_health"] <= r["mean_health"] <= 1.0


@needs_build
def test_real_stations_match_timeline(monkeypatch):
    monkeypatch.setattr(data, "OUT_DIR", REAL_OUT)
    counts: dict = {}
    for s in data.load_stations():
        assert s["label"].lower().startswith(("beam", "yard", "geo"))
        assert s["node"] == ("geo_ring" if s["label"].lower().startswith("geo") else "leo_freeflyer")
        counts[s["tick"]] = counts.get(s["tick"], 0) + 1
    for r in data.load_timeline():
        assert counts.get(r["tick"], 0) == r["n_stations"]
    for name, key in (("load_world", "node"), ("load_market", "sector")):
        rows = getattr(data, name)()
        keys = [(r["tick"], r[key]) for r in rows]
        assert keys == sorted(keys) and len(keys) == len(set(keys))
