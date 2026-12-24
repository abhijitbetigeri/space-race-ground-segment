import json

import pytest

from tools import architecture_view as view, industry_watch as watch, mine_replay as mr, replication_policy as rp

SMALL = dict(name="small", group="reserve", ticks=140, ground=dict(shared_t=3e6))


def row(policy, difference, group="stress", case="c"):
    return dict(case=case, group=group, policy=policy, difference=difference)


def test_the_same_policy_differs_by_nothing():
    for base in (20_000, 1_000):
        rows = rp.compare([SMALL], base, .79, workers=1)
        assert {r["policy"] for r in rows} == {*rp.THRESHOLDS, rp.ADAPTIVE}
        assert next(r for r in rows if r["policy"] == base)["difference"] == 0
        assert len({r["baseline_nev"] for r in rows}) == 1


def test_a_threshold_never_reached_changes_nothing():
    """The shortcut that skips such runs, checked against real runs."""
    ground = mr.Ground(shared_t=2050.)
    ends = [mr.replay(ground, 260, s) for s in (1_000, 20_000, 100_000)]
    assert max(ends[0]["series"]) < 1_000
    assert ends[0]["listed"] == ends[1]["listed"] == ends[2]["listed"] and ends[0]["inventory"] == ends[2]["inventory"]


def test_pairs_share_everything_but_the_policy():
    cheap, dear = [rp.compare([dict(SMALL, cost=c)], 20_000, .79, workers=1) for c in (0., 5e6)]
    assert [r["difference"] for r in cheap] == [r["difference"] for r in dear]
    assert cheap[0]["candidate_nev"]-dear[0]["candidate_nev"] == pytest.approx(5e6)
    assert rp.compare([SMALL], 20_000, .79, workers=1) == rp.compare([SMALL], 20_000, .79, workers=1)


def test_value_counts_each_part_once():
    run = dict(listed=1000., stock_usd=50., start_usd=30.)
    assert mr.worth(run, .8) == 820 and mr.worth(run, 0.) == 20


def test_the_adaptive_policy_changes_only_after_a_measured_change():
    p = rp.Adaptive(20_000)
    def see(ore, metals, flux=1., look=p):
        return look(dict(inventory=dict(regolith=ore, metals=metals, structural_parts=5.), light=dict(flux=flux), assemblies=[dict(label="mn-ore-f-1", health=1.)]))
    assert {see(3., 10.+i) for i in range(30)} == {100_000}
    assert {see(0., 40., flux=0.) for _ in range(50)} == {100_000}             # a night proves nothing
    answers = [see(0., 40.) for _ in range(rp.QUIET+2)]
    assert answers[0] == 100_000 and answers[-1] == 0
    late = rp.Adaptive(20_000, since=40)
    assert [see(0., 40., look=late) for _ in range(41)] == [20_000]*40+[0]     # nothing is decided in the past


def test_a_gain_on_unverified_ground_is_never_recommended():
    good = [row(100_000, 5e6), row(100_000, 9e6, "reserve"), row(20_000, 0.)]
    done = rp.decide(good, 20_000, [("reserves", True)])
    assert done["decision"] == "recommend for review" and done["policies"][0]["policy"] == 100_000
    held = rp.decide(good, 20_000, [("reserves", False)])
    assert held["decision"] == "measure" and "reserves" in held["reason"]


def test_one_losing_case_is_enough_to_hold():
    mixed = [row(100_000, 5e8), row(100_000, -1., case="limited reserve")]
    d = rp.decide(mixed, 20_000, [("reserves", True)])
    assert d["decision"] == "hold" and d["policies"][0]["losing"] == ["limited reserve"]
    assert rp.decide([row(100_000, 0.), row("adaptive", 0.)], 20_000, [("reserves", False)])["decision"] == "hold"
    assert rp.decide([row(100_000, 1.5e9, "historical")], 20_000, [])["decision"] == "hold"      # the old benchmark decides nothing


def test_the_threshold_in_force_is_read_from_the_mission():
    cfg = dict(expeditions=[dict(name="a", mine=dict()), dict(name="b", mine=dict(switch_units=7))])
    assert (rp.baseline(cfg, "a"), rp.baseline(cfg, "b"), rp.baseline(cfg)) == (20_000, 7, 20_000)


def test_trials_are_cached_by_input(monkeypatch):
    cache = {}
    first = rp.trials([SMALL], 20_000, cache, 1)
    monkeypatch.setattr(rp, "execute", lambda job: pytest.fail("ran again"))
    assert rp.trials([SMALL], 20_000, cache, 1) == first
    monkeypatch.setattr(rp, "code", lambda: "another version")
    with pytest.raises(pytest.fail.Exception):
        rp.trials([SMALL], 20_000, cache, 1)


# ------------------------------------------------------------------ dashboard
def kept(tmp_path, monkeypatch, **change):
    from tests.test_world_state import world
    from tools import world_state as ws
    records = world()
    monkeypatch.setattr(ws, "collect", lambda *a: records)
    monkeypatch.setattr(view.production_diagnosis, "series", lambda *a: [])
    now = ws.build(records)
    report = dict(version=view.VERSION, input=now["input"], tick=now["now"], decision="recommend for review", reason="r", baseline=20_000, unverified=[],
                  diagnosis=dict(constraint="extraction", status="likely"), calibration=dict(verdict="validated"), next_measurement="m",
                  rows=[dict(row(100_000, 1.), baseline_nev=1., candidate_nev=2.)])
    (tmp_path/view.FILE).write_text(json.dumps(dict(report, **change)))
    return records


def test_a_fresh_report_is_shown_and_an_old_one_becomes_a_hold(tmp_path, monkeypatch):
    kept(tmp_path, monkeypatch)
    assert (view.panel(tmp_path, "x")["decision"], view.panel(tmp_path, "x")["stale"]) == ("recommend for review", [])
    kept(tmp_path, monkeypatch, tick=100)
    old = view.panel(tmp_path, "x")
    assert old["decision"] == "hold" and "200 ticks old" in old["stale"][0]
    kept(tmp_path, monkeypatch, input="other")
    changed = view.panel(tmp_path, "x")
    assert changed["decision"] == "hold" and "changed" in changed["stale"][0] and changed["diagnosis"]["constraint"] != "extraction"


def test_no_report_and_a_broken_one_leave_the_monitor_running(tmp_path, monkeypatch):
    kept(tmp_path, monkeypatch)
    (tmp_path/view.FILE).unlink()
    state = dict(research={})
    watch.architecture(tmp_path, state, "x")
    assert state["research"]["architecture"]["decision"] is None and state["research"]["architecture"]["units"]["active"] == 5
    (tmp_path/view.FILE).write_text("{broken")
    state = dict(research={"ice": 1})
    watch.architecture(tmp_path, state, "x")
    assert state["research"] == {"ice": 1, "architecture_error": "JSONDecodeError"}


def test_without_the_option_the_page_is_what_it_was(tmp_path):
    state = dict({k: {} for k in ("ticks", "pick", "budget", "ranked", "holds", "actual", "flight", "production", "watch", "research")}, checked=1.)
    state["ticks"] = dict(board=1)
    watch.publish(tmp_path, state)
    before = (tmp_path/"index.html").read_text()
    assert "Replication decision" not in before
    state["research"] = dict(architecture_error="X")
    watch.publish(tmp_path, state)
    assert "Replication decision" in (tmp_path/"index.html").read_text()


def test_the_telemetry_loop_never_loads_the_simulator():
    import subprocess, sys
    code = "import sys, tools.industry_watch, tools.architecture_view as v; sys.exit(any(m.startswith('tests') or m in ('tools.mine_replay','tools.mine_calibration') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], cwd=watch.ROOT).returncode == 0
