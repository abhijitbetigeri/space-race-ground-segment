import copy
import json
from pathlib import Path

import pytest

from tools import mine_calibration as mc

RUN = json.loads((Path(__file__).parent/"fixtures/malapert-run.json").read_text())


@pytest.fixture
def small(monkeypatch):
    """A coarse grid and a short deposit range: the logic around the fit, not its quality."""
    monkeypatch.setattr(mc, "ORE", (2., 2.5))
    monkeypatch.setattr(mc, "RARE", (1., 9.))
    monkeypatch.setattr(mc, "LOOKS", (1,))
    monkeypatch.setattr(mc, "RESERVES", (2000., 2100.))


@pytest.fixture(scope="module")
def live():
    return mc.calibrate(RUN)


def test_the_record_carries_no_identifiers():
    text = json.dumps(RUN)
    assert not any(x in text for x in ("asm-", "co-", "moon-mine", "mine-malapert", "cash", "nev"))
    assert RUN["appraisal"][0][1] == 0 and max(t for t, _, _ in RUN["builds"]) < 1000


def test_receipts_and_observed_counts_agree():
    assert all(o["units"] == mc.units_at(RUN, o["tick"]) for o in RUN["observations"])


def test_growth_before_the_split_does_not_show_the_deposit(live):
    """The frozen forecast keeps growing, which is what every payoff with an assumed deposit did."""
    assert live["verdict"] == "exploratory" and live["split"] == dict(fit=[1, 123], validate=[124, 429])
    assert live["frozen_ground"]["regolith_t"] is None
    assert live["outcome"]["units_forecast"] > 100*live["outcome"]["units_seen"]
    assert live["errors"]["units"] > live["baseline_errors"]["units"] and live["errors"]["nev"] > live["baseline_errors"]["nev"]
    assert live["outcome"]["dark_ticks"] >= 28 and any("not visible in the fit window" in u for u in live["unresolved"])


def test_the_whole_record_gives_a_small_deposit(live):
    assert 1900 <= live["ground"]["regolith_t"] <= 2400 and "not validated" in live["ground_basis"]
    assert live["ground_fit"]["units_rmse"] < 3 and live["ground_fit"]["stock_mae_t"] < 20
    ground = mc.ground_of(live)
    assert ground.regolith_t == live["ground"]["regolith_t"] and ground.shared_t == float("inf") and dict(ground.cargo)["avionics"] == 7
    assert live["later_split"]["errors"]["units"] < live["later_split"]["baseline_errors"]["units"]
    assert any("shackleton_rim" in u for u in live["unresolved"])


def test_ore_balance_by_hand():
    ore = mc.ore_balance(RUN)
    assert ore["regolith_from_metals_t"] == pytest.approx(2004, abs=2) and ore["regolith_from_silicon_t"] == pytest.approx(2104, abs=2)
    assert ore["rare_digging_stopped_by_program"] and ore["store_used_share"] < .5         # neither the deposit nor the room stopped the rare drills
    assert mc.ore_balance(mc.cut(RUN, 300)) is None


def test_same_input_same_answer(small):
    first = mc.calibrate(RUN)
    mc._RUNS.clear()
    assert mc.calibrate(copy.deepcopy(RUN)) == first


def test_nothing_after_the_split_reaches_the_fit(small):
    first, other = mc.calibrate(RUN), copy.deepcopy(RUN)
    for b in other["builds"]:
        if b[0] > mc.SPLIT:
            b[2] += 40
    for o in other["observations"]:
        if o["tick"] > mc.SPLIT:
            o["units"], o["stock"] = 900, {c: 7*q+1 for c, q in o["stock"].items()}
    other["appraisal"] = [[t, v if t <= mc.SPLIT else 5*v] for t, v in other["appraisal"]]
    second = mc.calibrate(other)
    assert second["frozen_ground"] == first["frozen_ground"] and second["frozen_fit_units_rmse"] == first["frozen_fit_units_rmse"]
    assert mc.credit(other, mc.SPLIT) == mc.credit(RUN, mc.SPLIT)
    assert second["errors"] != first["errors"] and second["input"] != first["input"]


def test_what_is_missing_is_named(small):
    blind = mc.calibrate(dict(RUN, appraisal=[]))
    assert blind["credit"]["value"] is None and blind["errors"]["nev"] is None and blind["verdict"] == "exploratory"
    assert any("appraisals missing" in u for u in blind["unresolved"])
    day = mc.calibrate(mc.cut(RUN, mc.SPLIT+20))
    assert any("full night" in u for u in day["unresolved"]) and any("unbounded" in u for u in day["unresolved"])
    assert day["ground"]["regolith_t"] is None and day["assumed"]["regolith_t"] == [None, None]


def test_one_empty_reading_is_not_an_empty_deposit():
    once = copy.deepcopy(RUN)
    once["observations"][-2]["stock"]["regolith"] = 12.
    assert mc.ran_out(RUN) and not mc.ran_out(once) and not mc.ran_out(dict(RUN, observations=RUN["observations"][-1:]))


def test_validated_needs_every_measure_better_than_no_change():
    good, flat = dict(units=1, stock=1, nev=1), dict(units=2, stock=2, nev=2)
    assert mc.beats(good, flat)
    for k in good:
        assert not mc.beats(dict(good, **{k: 2}), flat) and not mc.beats(good, dict(flat, **{k: None}))


def test_a_forecast_that_beats_no_change_is_validated(small, monkeypatch):
    better = dict(units=1., stock=1., nev=1.), dict(units=2., stock=2., nev=2.), dict(
        units_forecast=43, units_unchanged_rate=90., units_seen=43, regolith_dug_t=2000, lit_ticks=194, dark_ticks=112)
    monkeypatch.setattr(mc, "forecast", lambda *a: better)
    assert mc.calibrate(RUN)["verdict"] == "validated"
    monkeypatch.setattr(mc, "forecast", lambda *a: (better[1], better[1], better[2]))
    assert mc.calibrate(RUN)["verdict"] == "exploratory"


def test_history_is_replayed_with_what_its_planner_knew(live):
    """The recorded planner did not read the drills' notes. A replay that does builds banks nobody built."""
    from tools import mine_replay
    ground, end = mc.ground_of(live), mc.last_tick(RUN)
    assert RUN.get("heard") is None
    then, now = mine_replay.replay(ground, end, heard=end), mine_replay.replay(ground, end)
    assert abs(then["units"]-43) <= 3 < now["units"]-43
