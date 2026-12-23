"""Construction facts from receipts, stand traces and standings, on made-up records. Run:
    .venv/bin/python -m pytest tests/test_build_facts.py -q
"""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
from tools import build_facts as F  # noqa: E402

REFUSED = "local fabricator/shipyard throughput cap at '{}' insufficient for +40 units (0 used + 40 requested > {} builds/tick; expand your fabricator/shipyard first!)"
ROWS = [(1, "deployed kit kit-1 as 'yd-a' (asm-1, x1) at leo_return"), (2, "deployed kit kit-2 as 'yd-b' (asm-2, x1) at leo_freeflyer"),
        (3, REFUSED.format("leo_freeflyer", 3)), (4, "expanded 'yd-b' (asm-2) at leo_freeflyer from x1 -> x2 (+1 units, +$161000 basis)"),
        (5, REFUSED.format("leo_freeflyer", 6)), (6, "repacked 'yd-a' (asm-1, x1) into kit kit-3 (13.4t) at leo_return"),
        (7, "expanded 'yd-b' (asm-2) at leo_freeflyer from x2 -> x4 (+2 units, +$322000 basis)"), (8, REFUSED.format("leo_freeflyer", 12))]


def test_the_limit_follows_the_yards_at_the_node_and_no_others():
    seen = F.caps(ROWS)
    assert [(s["limit"], s["yards_here"], s["yards_elsewhere"]) for s in seen] == [(3, 1, 1), (6, 2, 1), (12, 4, 0)]


def test_which_laws_survive_and_what_would_tell_them_apart():
    seen = F.caps(ROWS)
    left = F.laws(seen)
    assert set(left.values()) == {12}
    assert "always 3" not in left and "1 + fabrication rate" not in left and "1 per fabricator" not in left
    after = F.laws(seen, (2, 0))                    # two fabricators and no shipyard core
    assert len(set(after.values())) == len(after) == 4
    assert F.laws([]) == {}


def reading(fleet, stock=2e6, infra=1.6e7):
    return {"physical_off_earth_assets_value": fleet + stock + infra, "infrastructure_value": infra, "inventory_value": stock}


def test_the_score_of_a_unit_ignores_ships_cargo_and_wear():
    before = [[t, reading(2e6 + (3e5 if t in (3, 4) else 0), stock=2e6 + 7e4 * (t == 8), infra=1.6e7 - 4e3 * t)] for t in range(9)]
    after = [[t, reading(2e6 + 5 * 118400 + (3e5 if t == 10 else 0), infra=1.6e7 - 4e3 * t)] for t in range(9, 18)]
    r = F.appraisal(before, after, 5, 148000)
    assert r["gross_usd"] == 118400 and r["of_list"] == 0.8


def test_no_steady_level_gives_no_score():
    ramp = [[t, reading(1e6 * t)] for t in range(1, 9)]
    assert F.appraisal(ramp, ramp, 1, 148000) is None
    assert F.appraisal([], ramp, 1, 148000) is None


def drill(ticks=40, grow=0.25, clean=2.04, limit=0.8):
    out, glaze, duty = [], 0.0, 1.0
    for t in range(ticks):
        if glaze > limit:
            glaze, mined, rpm = 0.0, 0.0, -40.0
        else:
            mined, rpm, glaze = clean / (1 + 0.38 * glaze), 60.0, glaze + grow
        out.append({"tick": t, "mined_t": mined, "drill_rpm": rpm, "auger_glaze_mm": glaze, "duty_cycle": duty})
    return out


def test_the_drill_loses_a_known_share_to_glaze_and_cleaning():
    d = F.digging(drill())
    by_hand = sum(1 / (1 + 0.38 * g) for g in (0.0, 0.25, 0.5, 0.75)) / 5
    assert d["loss_per_mm"] == pytest.approx(0.38) and d["of_catalog_rate"] == 0.85
    assert d["average_of_clean"] == pytest.approx(by_hand, abs=1e-4)
    assert F.digging([dict(x, mined_t=0.0) for x in drill()]) is None


def play(law, grades):
    env = {}
    exec(F.PROBE, env)
    mem, store, glaze = {}, {}, 0.0
    for _ in range(72):
        telem = {"dep_" + k: g for k, g in grades.items()} | {"inv_" + k: x for k, x in store.items()}
        telem |= {"auger_glaze_mm": glaze, "storage_used_t": sum(store.values()), "storage_cap_t": 60.0}
        cmd = env["step_site"](telem, mem)
        for k, x in cmd.get("vent", {}).items():
            store[k] = max(0.0, store.get(k, 0.0) - x)
        if cmd["drill_rpm"] > 0:
            k = cmd["extract_target"]
            store[k] = store.get(k, 0.0) + min(2.4 * law(grades[k]) / (1 + 0.38 * glaze), 60.0 - sum(store.values()))
            glaze += 0.25
        else:
            glaze = 0.0
        json.dumps(mem)
    return F.grade_law(mem)


def test_the_probe_tells_a_linear_law_from_any_other():
    grades = {"regolith": 0.85, "rare_earths": 0.02, "water_ice": 0.06}
    r = play(lambda g: g, grades)
    assert r["law"] == "linear" and r["factor"] == pytest.approx(1.0)
    assert play(lambda g: min(1.0, 10 * g), grades)["law"] == "not linear"
    assert play(lambda g: 0.85, dict.fromkeys(grades, 0.85))["law"] == "open"     # one grade cannot show a law
    assert F.grade_law({"grade_0": -1.0, "most_0": 2.0})["law"] == "open"                          # the stand does not report a grade


def test_the_probe_compiles_on_the_site_computer():
    errors, warnings = lint_vm.lint_source(F.PROBE, "step_site")[:2]
    assert not errors and not warnings


def test_a_rival_bounds_the_value_of_a_tonne():
    rows = [(t, {"a": {"name": "X", "physical": 1e9 + 5e7 * t, "belt": 25000.0 * t}}) for t in range(0, 101, 25)]
    r = F.rival(rows, "X", 0, 100)
    assert r["usd_per_t"] == 2000 and r["dug_t"] == 2_500_000 and r["fastest_usd_per_tick"] == 5e7
    assert 1 < r["units_per_tick_at_least"] < r["units_per_tick_if_seed"]
    assert F.rival(rows[:1], "X", 0, 100) is None and F.rival(rows, "Y", 0, 100) is None


def test_the_report_reads_and_never_writes(tmp_path):
    ledger, standings, stand = tmp_path / "l.db", tmp_path / "s.db", tmp_path / "runs.jsonl"
    with sqlite3.connect(ledger) as db:
        db.execute("create table orders(tick integer, receipts text)")
        db.execute("create table kv(k text, v text)")
        db.executemany("insert into orders values(?,?)", [(t, json.dumps([{"tick": t, "ok": True, "summary": s}])) for t, s in ROWS])
    with sqlite3.connect(standings) as db:
        db.execute("create table standings(tick integer, scores text)")
    stand.write_text(json.dumps({"task": "ore", "scenario": "high_heat", "result": {"trace": drill()}}) + "\n")
    old = [p.read_bytes() for p in (ledger, standings, stand)]
    r = F.report(ledger, stand, standings)
    assert len(r["measured"]["build_limits"]) == 3 and r["measured"]["stand_digging"][0]["scenario"] == "high_heat"
    assert r["bounded"] == [] and r["measured"]["unit_score_in_orbit"] == {}
    assert [p.read_bytes() for p in (ledger, standings, stand)] == old
    assert r["model_usd_per_t"]["list"] > r["model_usd_per_t"]["materials"]
