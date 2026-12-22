"""Replay engine tests against small stand-ins for replay.data and rules.bridge.

    .venv/bin/python -m pytest tests/test_replay_engine.py -q

The stand-ins live only here. The synthetic match: three stations in orb_a
(a1, a2, a3) bought with cash, one in orb_b (g1) bought with three credit
draws. Revenue is 1 usd per live station per tick, so expected figures can be
worked out by hand.
"""

import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from replay import engine, report, run  # noqa: E402

FIRST, LAST = 90, 600
START_CASH = 2100.0

DECISIONS = [
    # tick, phase, kind, item, node, cash_usd, note
    (95, "leo", "launch", "probe", "orb_z", 0, "orbit never sampled"),
    (100, "leo", "build", "kit a1", "earth_x", -1000, ""),
    (110, "leo", "deploy", "a1", "orb_a", 0, ""),
    (120, "leo", "deploy", "a2", "orb_a", -500, ""),
    (200, "leo", "deploy", "a3", "orb_a", -500, ""),
    (260, "leo", "lost", "a1", "orb_a", 0, "debris wear then thermal runaway at 258; shattered"),
    (400, "geo", "borrow", "credit draw", "earth_x", 980, "drew 1000 less 2 percent fee"),
    (400, "geo", "build", "kit g1", "earth_x", -1500, ""),
    (405, "geo", "borrow", "credit draw", "earth_x", 196, "drew 200 less fee"),
    (405, "geo", "buy", "fuel", "earth_x", -150, ""),
    (410, "geo", "scrap", "tanker t1 (by mistake)", "orb_c", 0, "batched behind a transfer that failed"),
    (420, "geo", "borrow", "credit draw", "earth_x", 490, "drew 500 less fee"),
    (420, "geo", "build", "resupply rocket", "earth_x", -480, ""),
    (430, "geo", "deploy", "g1", "orb_b", 0, ""),
    (500, "geo", "repay", "repayment", "earth_x", -300, ""),
]


def _health(label, tick):
    if label == "a1":
        return max(0.0, 1 - (tick - 110) / 148)      # zero at 258
    if label == "a2":
        return max(0.0, 1 - (tick - 120) / 230)      # zero at 350
    if label == "a3":
        return 1.0
    return 1 - (tick - 430) / 400                    # g1, never below 0.57


STATION_TICKS = {
    "a1": ("orb_a", range(110, 261)),
    "a2": ("orb_a", range(120, 361)),
    "a3": ("orb_a", range(200, LAST + 1)),
    "g1": ("orb_b", range(430, LAST + 1, 10)),
}
ALIVE = {"a1": (110, 257), "a2": (120, 349), "a3": (200, LAST), "g1": (430, LAST)}

WORLD = [
    {"tick": 50, "node": "orb_a", "collision_risk_pct": 10.0, "debris_t": 0.0, "source": "manual"},
    {"tick": 240, "node": "orb_a", "collision_risk_pct": 100.0, "debris_t": 20.0, "source": "manual"},
    {"tick": 390, "node": "orb_b", "collision_risk_pct": 5.0, "debris_t": 0.1, "source": "manual"},
]


def _alive_count(tick):
    return sum(1 for lo, hi in ALIVE.values() if lo <= tick <= hi)


def make_data(decisions=DECISIONS):
    cash, total, timeline = START_CASH, 0.0, []
    for tick in range(FIRST, LAST + 1):
        rev = float(_alive_count(tick))
        total += rev
        cash += rev + sum(d[5] for d in decisions if d[0] == tick)
        timeline.append({"tick": tick, "source": "fake", "cash": cash,
                         "debt": None, "nev": None, "revenue_total": total,
                         "rev_per_tick": rev, "n_stations": _alive_count(tick),
                         "min_health": None, "mean_health": None})
    stations = []
    for label, (node, ticks) in STATION_TICKS.items():
        for tick in ticks:
            health = _health(label, tick)
            stations.append({"tick": tick, "label": label, "node": node,
                             "health": health, "temp_k": 280 + (1 - health) * 130})
    keys = ("tick", "phase", "kind", "item", "node", "cash_usd", "note")

    def world_at(tick, node):
        rows = [r for r in WORLD if r["node"] == node and r["tick"] <= tick]
        return dict(max(rows, key=lambda r: r["tick"])) if rows else None

    data = types.ModuleType("fake_replay_data")
    data.load_timeline = lambda: [dict(r) for r in timeline]
    data.load_stations = lambda: [dict(r) for r in stations]
    data.load_world = lambda: [dict(r) for r in WORLD]
    data.load_market = lambda: []
    data.load_decisions = lambda: [dict(zip(keys, d)) for d in decisions]
    data.world_at = world_at
    data.market_at = lambda tick, sector: None
    data.station_health = lambda label: [
        (r["tick"], r["health"]) for r in stations if r["label"] == label]
    data.cash_at = {r["tick"]: r["cash"] for r in timeline}
    return data


LIMITS = {"cash_floor": 100, "debt_cap": 1200, "debris_gate_kg": 5000,
          "risk_gate_permille": 500, "trial_ticks": 40, "pack_at_kg": 10000,
          "debris_jump_kg": 5000, "clear_at_kg": 1000, "clear_ticks": 50,
          "payback_safety_num": 1, "payback_safety_den": 1}


def _out(allow, reason, action=None):
    return {"allow": allow, "action": action or ("allow" if allow else "deny"),
            "reason": reason}


def make_rules(with_retire=True, with_batch=False):
    rules = types.ModuleType("fake_rules_bridge")
    rules.calls = []
    rules.batch_calls = []
    rules.limits = lambda: dict(LIMITS)

    def launch_decision(*, cash_after, cash_floor=None, debris_kg, risk_permille,
                        repair_on_site, units_in_orbit, trial_passed):
        rules.calls.append(("launch", dict(
            cash_after=cash_after, debris_kg=debris_kg, risk_permille=risk_permille,
            repair_on_site=repair_on_site, units_in_orbit=units_in_orbit,
            trial_passed=trial_passed)))
        if cash_after < LIMITS["cash_floor"]:
            return _out(False, "cash below floor")
        if not repair_on_site and (debris_kg > LIMITS["debris_gate_kg"]
                                   or risk_permille > LIMITS["risk_gate_permille"]):
            return _out(False, "debris or risk above gate")
        if units_in_orbit >= 1 and not trial_passed:
            return _out(False, "trial not passed")
        return _out(True, "ok")

    def shelter_decision(*, health_permille, debris_kg, debris_prev_kg, packed, clear_ticks):
        rules.calls.append(("shelter", None))
        if packed:
            if debris_kg <= LIMITS["clear_at_kg"] and clear_ticks >= LIMITS["clear_ticks"]:
                return _out(True, "clear", "deploy")
            return _out(True, "stay packed", "hold")
        if debris_kg >= LIMITS["pack_at_kg"] or debris_kg - debris_prev_kg >= LIMITS["debris_jump_kg"]:
            return _out(True, "debris", "pack")
        if health_permille < 300:
            return _out(True, "health low", "pack")
        return _out(True, "fine", "hold")

    def borrow_decision(*, amount, debt, debt_cap=None, payback_ticks, ticks_left,
                        human_approved):
        rules.calls.append(("borrow", dict(amount=amount, debt=debt,
                                           payback_ticks=payback_ticks,
                                           ticks_left=ticks_left,
                                           human_approved=human_approved)))
        if not human_approved:
            return _out(False, "no approval")
        if debt + amount > LIMITS["debt_cap"]:
            return _out(False, "over debt cap")
        if payback_ticks > ticks_left:
            return _out(False, "payback too slow")
        return _out(True, "ok")

    def irreversible_decision(*, depends_on_step, dependency_verified):
        ok = not depends_on_step or dependency_verified
        return _out(ok, "ok" if ok else "dependency not verified")

    def reserve_decision(*, cash, reserved, cost, cash_floor=None):
        rules.calls.append(("reserve", dict(cash=cash, reserved=reserved, cost=cost)))
        ok = cash - reserved - cost >= LIMITS["cash_floor"]
        return _out(ok, "ok" if ok else "batch not covered")

    def retire_decision(*, health_permille, temp_k, can_pack):
        if temp_k >= 380 or health_permille <= 150:
            return _out(True, "hot or worn", "pack" if can_pack else "scrap")
        return _out(True, "fine", "hold")

    rules.launch_decision = launch_decision
    rules.shelter_decision = shelter_decision
    rules.borrow_decision = borrow_decision
    rules.irreversible_decision = irreversible_decision
    rules.reserve_decision = reserve_decision
    if with_retire:
        rules.retire_decision = retire_decision
    if with_batch:
        def decide_many(kind, rows):
            rules.batch_calls.append((kind, len(rows)))
            return [getattr(rules, kind + "_decision")(**row) for row in rows]
        rules.decide_many = decide_many
    return rules


def make_params(**over):
    base = dict(
        match_end_tick=3000, interest_per_tick=0.001,
        phase_orbit={"leo": "orb_a", "geo": "orb_b"},
        repair_on_site={"orb_a": [[110, 300]]},
        non_earning_units=(),
        irreversible_steps={410: {"depends_on_step": True, "dependency_verified": False,
                                  "follow_on_ticks": [420]}})
    base.update(over)
    return engine.Params(**base)


@pytest.fixture(scope="module")
def data():
    return make_data()


@pytest.fixture(scope="module")
def result(data):
    return engine.run_replay(params=make_params(), data=data, rules=make_rules())


def _launch(result, tick):
    return next(e for e in result["launch_gate"] if e["decision"]["tick"] == tick)


def _scenario(result, basis, approved):
    return next(s for s in result["counterfactual"]["scenarios"]
                if s["launch_basis"] == basis and s["human_approved"] is approved)


# ------------------------------------------------------------ dependencies

def test_missing_rules_module_is_a_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "rules.bridge", None)
    with pytest.raises(engine.DependencyMissing) as err:
        engine.load_rules()
    assert "rules.bridge" in str(err.value) and "rules/bridge.py" in str(err.value)


def test_missing_data_module_is_a_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "replay.data", None)
    with pytest.raises(engine.DependencyMissing) as err:
        engine.run_replay(rules=make_rules())
    assert "replay.data" in str(err.value)


def test_engine_imports_the_real_module_names(monkeypatch, data):
    monkeypatch.setitem(sys.modules, "replay.data", data)
    monkeypatch.setitem(sys.modules, "rules.bridge", make_rules())
    out = engine.run_replay(params=make_params())
    assert len(out["launch_gate"]) == 8


def test_run_reports_a_missing_dependency(monkeypatch, capsys):
    def boom():
        raise engine.DependencyMissing("rules.bridge could not be imported")
    monkeypatch.setattr(engine, "run_replay", boom)
    assert run.main([]) == 2
    assert "rules.bridge" in capsys.readouterr().err


def test_run_writes_both_files(monkeypatch, data, tmp_path):
    params = make_params()
    monkeypatch.setitem(sys.modules, "replay.data", data)
    monkeypatch.setitem(sys.modules, "rules.bridge", make_rules())
    monkeypatch.setattr(engine, "Params", lambda: params)
    assert run.main(["--out", str(tmp_path)]) == 0
    loaded = json.loads((tmp_path / "report.json").read_text())
    assert loaded["meta"]["coverage"]["decisions"] == len(DECISIONS)
    text = (tmp_path / "report.md").read_text()
    assert "| Rule | Tick | What happened | What the rule says | Estimated effect |" in text
    assert "## Assumptions" in text and "## Limits" in text


# ------------------------------------------------------------- launch gate

def test_launch_inputs_are_integers_in_rule_units(data):
    rules = make_rules()
    engine.run_replay(params=make_params(), data=data, rules=rules)
    launches = [c[1] for c in rules.calls if c[0] == "launch"]
    assert launches
    for call in launches:
        for key in ("cash_after", "debris_kg", "risk_permille", "units_in_orbit"):
            assert type(call[key]) is int, key
        assert type(call["repair_on_site"]) is bool and type(call["trial_passed"]) is bool


def test_launch_gate_first_build(result, data):
    entry = _launch(result, 100)
    assert entry["orbit"] == "orb_a"                      # from the phase map
    inp = entry["inputs"]
    assert inp["cash_after"] == round(data.cash_at[100]) == 1100
    assert inp["units_in_orbit"] == 0 and inp["trial_passed"] is False
    assert inp["repair_on_site"] is False                 # window opens at 110
    world = entry["verdicts"]["at_time"]["world"]
    assert world == {"sample_tick": 50, "age_ticks": 50, "debris_kg": 0,
                     "risk_permille": 100, "source": "manual"}
    assert entry["verdicts"]["at_time"]["allow"] is True


def test_launch_before_trial_complete_is_denied(result):
    entry = _launch(result, 120)
    assert entry["inputs"]["units"] == ["a1"]
    assert entry["inputs"]["first_unit_observed_ticks"] == 10
    assert entry["inputs"]["trial_passed"] is False
    assert entry["verdicts"]["at_time"]["action"] == "deny"
    assert entry["verdicts"]["at_time"]["reason"] == "trial not passed"
    early = result["trial"]["before_trial_complete"]
    assert [r["decision"]["tick"] for r in early] == [120]
    assert result["trial"]["orbits"]["orb_a"]["trial_end_tick"] == 150


def test_nearest_sample_and_repair_parameter(result):
    entry = _launch(result, 200)
    assert entry["inputs"]["units_in_orbit"] == 2 and entry["inputs"]["trial_passed"]
    at, near = entry["verdicts"]["at_time"], entry["verdicts"]["nearest"]
    assert at["world"]["sample_tick"] == 50 and at["world"]["age_ticks"] == 150
    assert near["world"]["sample_tick"] == 240 and near["world"]["age_ticks"] == -40
    assert near["world"]["debris_kg"] == 20000 and near["world"]["risk_permille"] == 1000
    assert at["allow"] and near["allow"]                  # repair is on site
    flips = result["sensitivity"]["repair_on_site_false"]
    assert [(f["decision"]["tick"], f["basis"], f["without_repair"]) for f in flips] == [
        (200, "nearest", "deny")]


def test_unsampled_orbit_is_unknown_not_denied(result):
    entry = _launch(result, 95)
    verdict = entry["verdicts"]["at_time"]
    assert verdict["evaluated"] is False and verdict["allow"] is None
    assert verdict["reason"].startswith("unknown")


def test_units_leave_the_count_when_lost(result):
    # a1 was lost at 260; g1's orbit is separate anyway. Check via the engine.
    rec = engine.Recording(make_data(), make_params())
    assert rec.units_in_orbit("orb_a", 250, 10 ** 6) == ["a1", "a2", "a3"]
    assert rec.units_in_orbit("orb_a", 300, 10 ** 6) == ["a2", "a3"]


# ---------------------------------------------------------------- revenue

def test_revenue_is_split_equally_among_live_stations(result):
    units = {u["label"]: u for u in result["units"]}
    assert units["a1"]["revenue_apportioned_usd"] == 148   # ticks 110..257
    assert units["a2"]["revenue_apportioned_usd"] == 230   # ticks 120..349
    assert units["a3"]["revenue_apportioned_usd"] == 401   # ticks 200..600
    assert units["g1"]["revenue_apportioned_usd"] == 171   # ticks 430..600
    assert result["meta"]["revenue"]["unattributed_usd"] == 0
    assert units["a1"]["death_tick"] == 258
    assert units["a1"]["runaway_tick"] == 258
    assert units["a1"]["runaway_source"] == "decision log note"
    assert units["a2"]["death_tick"] == 350 and units["a2"]["runaway_tick"] is None


# ---------------------------------------------------------------- shelter

def test_shelter_pack_tick_health_and_lead(result):
    shelter = {s["label"]: s for s in result["shelter"]}
    a1 = shelter["a1"]["pack"]
    assert a1["tick"] == 214 and a1["health_permille"] == 297
    assert a1["driver"] == "health"
    assert a1["lead_ticks_before_death"] == 44
    assert a1["debris_sample_tick"] == 50 and a1["debris_sample_age_ticks"] == 164
    # packed from 214 until death at 258: ticks 214..257 at 1 usd each
    assert shelter["a1"]["revenue_forgone_while_packed_usd"] == 44

    a3 = shelter["a3"]["pack"]
    assert a3["tick"] == 240 and a3["driver"] == "debris sample"
    assert a3["debris_kg"] == 20000 and a3["debris_prev_kg"] == 0
    assert "sample of tick 240" in a3["sampling_note"] and "tick 50" in a3["sampling_note"]
    assert shelter["a3"]["debris_trigger_first_seen"] == {
        "tick": 240, "debris_sample_tick": 240, "debris_kg": 20000,
        "health_permille": 1000, "answer_then": "pack", "reason_then": "debris",
        "previous_debris_sample_tick": 50}
    # a1 packed on health before any debris trigger showed: no sampling caveat
    assert "sampling_note" not in a1
    assert shelter["a1"]["debris_trigger_first_seen"]["tick"] == 240


def test_shelter_reports_a_trigger_the_rule_could_not_act_on(data):
    # Like the real rule: a station under half health cannot be packed.
    rules = make_rules()
    plain = rules.shelter_decision

    def shelter_decision(**kw):
        out = plain(**dict(kw, health_permille=1000))
        if out["action"] == "pack" and kw["health_permille"] < 500:
            return _out(False, "health_low", "hold")
        return out

    rules.shelter_decision = shelter_decision
    out = engine.run_replay(params=make_params(), data=data, rules=rules)
    a2 = next(s for s in out["shelter"] if s["label"] == "a2")
    assert a2["pack"] is None                      # health 47.8 % when debris shows
    seen = a2["debris_trigger_first_seen"]
    assert seen["tick"] == 240 and seen["answer_then"] == "hold"
    assert seen["reason_then"] == "health_low" and seen["health_permille"] == 478
    assert "tick 240" in a2["note"] and "hold (health_low)" in a2["note"]
    assert "no tick is guessed" in a2["note"]
    assert "hold (health_low)" in report.render_markdown(out)


def test_shelter_says_so_when_data_cannot_trigger(result):
    g1 = next(s for s in result["shelter"] if s["label"] == "g1")
    assert g1["pack"] is None
    assert g1["debris_samples_in_life"] == []
    assert "no tick is guessed" in g1["note"]
    assert g1["revenue_forgone_while_packed_usd"] is None


# ----------------------------------------------------------------- retire

def test_retire_tick_temperature_and_debris(result):
    retire = result["retire"]
    assert retire["evaluated"] is True
    stations = {s["label"]: s for s in retire["stations"]}
    a1 = stations["a1"]["cases"]
    assert a1["can_pack"]["action"] == "pack" and a1["cannot_pack"]["action"] == "scrap"
    assert a1["can_pack"]["tick"] == 224
    assert a1["can_pack"]["temp_k"] == 380 and a1["can_pack"]["health_permille"] == 230
    assert a1["can_pack"]["ticks_before_runaway"] == 34
    assert a1["can_pack"]["debris_not_added_t"] == 8.0
    a2 = stations["a2"]["cases"]["can_pack"]          # died without shattering
    assert a2["tick"] == 297 and a2["debris_not_added_t"] == 0.0
    assert a2["ticks_before_runaway"] is None
    assert stations["a3"]["cases"] == {"can_pack": None, "cannot_pack": None}
    summary = {s["case"]: s for s in retire["summary"]}
    assert summary["can_pack"]["stations_retired"] == 2
    assert summary["can_pack"]["stations_retired_before_runaway"] == 1
    assert summary["can_pack"]["debris_not_added_t"] == 8.0


def test_retire_is_skipped_when_the_bridge_lacks_it(data):
    out = engine.run_replay(params=make_params(), data=data,
                            rules=make_rules(with_retire=False))
    assert out["retire"]["evaluated"] is False
    assert "retire_decision" in out["retire"]["note"]
    assert "not evaluated" in report.render_markdown(out)


# -------------------------------------------------------------- borrowing

def test_borrowing_inputs_and_verdicts(result):
    draws = {b["decision"]["tick"]: b for b in result["borrowing"]}
    first = draws[400]
    assert first["inputs"]["amount"] == 1000 and first["inputs"]["fee"] == 20
    assert first["inputs"]["debt_before"] == 0
    assert first["inputs"]["mission"] == "g1" and first["inputs"]["mission_cost"] == 1500
    assert first["inputs"]["ticks_left"] == 2600
    at = first["inputs"]["revenue_at_time"]
    assert at["rev_per_station_per_tick"] == 1.0 and at["earning_stations"] == 1
    assert at["sample_tick"] == 400 and at["stations_since_lost"] is False
    assert first["payback_ticks"] == {"at_time": 1500, "realised": 1500}
    assert first["verdicts"]["at_time/approved"]["allow"] is True
    assert first["verdicts"]["at_time/not_approved"]["reason"] == "no approval"

    assert draws[405]["inputs"]["debt_before"] == 1000
    assert draws[405]["inputs"]["mission_cost"] == 1650
    assert draws[405]["verdicts"]["at_time/approved"]["allow"] is True

    third = draws[420]
    assert third["inputs"]["debt_before"] == 1200 and third["inputs"]["mission_cost"] == 2130
    assert third["verdicts"]["at_time/approved"]["reason"] == "over debt cap"


def test_fixed_approval_parameter_evaluates_one_case(data):
    out = engine.run_replay(params=make_params(human_approved=True), data=data,
                            rules=make_rules())
    assert set(out["borrowing"][0]["verdicts"]) == {"at_time/approved", "realised/approved"}
    assert len(out["counterfactual"]["scenarios"]) == 2


# ------------------------------------------------ irreversible, reservation

def test_irreversible_step_and_follow_on_cost(result):
    steps = {x["decision"]["tick"]: x for x in result["irreversible"]}
    step = steps[410]
    assert step["inputs"] == {"depends_on_step": True, "dependency_verified": False,
                              "source": "decision-log note"}
    assert step["verdict"]["allow"] is False
    follow = step["follow_on"]
    assert follow["spend_usd"] == 480 and follow["credit_drawn_usd"] == 500
    assert follow["fee_usd"] == 10
    assert follow["interest_to_match_end_usd"] == 1290   # 500 * 0.001 * 2580


def test_reservation_flags_batches_that_ran_out(result, data):
    batches = {tuple(b["ticks"]): b for b in result["reservation"]}
    batch = batches[(400, 405)]
    assert batch["ran_out_mid_batch"] is True
    assert batch["later_draws"] == [{"tick": 405, "gross": 200, "fee": 4}]
    assert batch["cost_usd"] == 1650 and batch["ticks_to_complete"] == 5
    assert batch["log_matches_recorded_cash"] is True
    assert batch["inputs"] == {"cash": round(data.cash_at[399]) + 980,
                               "reserved": 0, "cost": 1650}
    assert batch["verdict"]["action"] == "deny"
    single = batches[(100,)]
    assert single["ran_out_mid_batch"] is False and single["verdict"]["allow"] is True


def test_reservation_not_evaluated_when_cash_does_not_show_the_spend():
    # Same recording, but the log claims a spend the cash series never shows.
    data = make_data()
    extra = list(DECISIONS) + [(550, "geo", "repair", "repair mission", "orb_b", -400, "")]
    logged = make_data(extra)
    data.load_decisions = logged.load_decisions
    out = engine.run_replay(params=make_params(), data=data, rules=make_rules())
    batch = next(b for b in out["reservation"] if b["ticks"] == [550])
    assert batch["log_matches_recorded_cash"] is False
    assert batch["verdict"]["evaluated"] is False
    assert batch["verdict"]["reason"].startswith("not evaluated")


def test_reservation_window_moves_back_to_the_cash_movement():
    # Cash moved at tick 547; the receipt is logged three ticks later.
    paid = list(DECISIONS) + [(547, "geo", "repair", "repair mission", "orb_b", -400, "")]
    logged = list(DECISIONS) + [(550, "geo", "repair", "repair mission", "orb_b", -400, "")]
    data = make_data(paid)
    data.load_decisions = make_data(logged).load_decisions
    out = engine.run_replay(params=make_params(), data=data, rules=make_rules())
    batch = next(b for b in out["reservation"] if b["ticks"] == [550])
    assert batch["log_matches_recorded_cash"] is True
    assert batch["window_moved_back_ticks"] == 3
    assert batch["cash_before_sample_tick"] == 546
    assert batch["verdict"]["evaluated"] is True


# ---------------------------------------------------------- counterfactual

def test_counterfactual_with_approval(result):
    s = _scenario(result, "at_time", True)
    stopped = {m["mission"]: m for m in s["missions_denied"]}
    assert set(stopped) == {"a2", "g1"}
    assert stopped["a2"]["denied_by"] == "launch gate"
    assert stopped["g1"]["denied_by"] == "borrowing" and stopped["g1"]["denied_at_tick"] == 420
    assert stopped["g1"]["spend_already_made_usd"] == 1650
    assert s["spend_avoided_usd"] == 500 + 480
    assert s["credit_not_drawn_usd"] == 500 and s["fees_avoided_usd"] == 10
    assert s["interest_avoided_high_usd"] == 1290         # 500 * 0.001 * 2580
    assert s["interest_avoided_low_usd"] == 540           # less 300 * 0.001 * 2500
    assert s["revenue_forgone_usd"] == 230 + 171
    assert s["net_low_usd"] == 980 + 10 + 540 - 401
    assert s["net_high_usd"] == 980 + 10 + 1290 - 401
    # The follow-on rows of the irreversible step are the same two rows that
    # the borrowing denial already removed: counted once.
    assert s["irreversible_follow_on"] == [
        {"tick": 410, "rows_added": [], "already_counted": 2}]


def test_counterfactual_without_approval(result):
    s = _scenario(result, "at_time", False)
    g1 = next(m for m in s["missions_denied"] if m["mission"] == "g1")
    assert g1["denied_at_tick"] == 400 and g1["spend_already_made_usd"] == 0
    assert s["spend_avoided_usd"] == 500 + 2130
    assert s["credit_not_drawn_usd"] == 1700 and s["fees_avoided_usd"] == 34
    assert s["interest_avoided_high_usd"] == 2600 + 519 + 1290
    assert s["interest_avoided_low_usd"] == 2600 + 519 + 1290 - 750
    assert s["net_high_usd"] == 2630 + 34 + 4409 - 401
    cf = result["counterfactual"]
    assert cf["label"] == "estimate"
    assert cf["net_low_usd"] == min(x["net_low_usd"] for x in cf["scenarios"])
    assert cf["net_high_usd"] == max(x["net_high_usd"] for x in cf["scenarios"])


def test_follow_on_is_added_when_the_mission_was_not_stopped(data):
    # Lift the debt cap so borrowing with approval is allowed throughout.
    rules = make_rules()
    rules.borrow_decision = lambda **kw: _out(True, "ok")
    out = engine.run_replay(params=make_params(human_approved=True), data=data, rules=rules)
    s = _scenario(out, "at_time", True)
    assert [m["mission"] for m in s["missions_denied"]] == ["a2"]
    assert len(s["irreversible_follow_on"][0]["rows_added"]) == 2
    assert s["spend_avoided_usd"] == 500 + 480 and s["credit_not_drawn_usd"] == 500
    assert s["revenue_forgone_usd"] == 230            # g1 still flies


def test_draw_at_the_tick_of_a_denied_build_is_not_drawn(data):
    # Borrowing is allowed, but the launch gate refuses the tick-400 build
    # (cash after 159 is under a floor of 200). The draw logged just before
    # the build at the same tick funded it, so it is counted as not drawn.
    rules = make_rules()
    rules.borrow_decision = lambda **kw: _out(True, "ok")
    plain = rules.launch_decision
    rules.launch_decision = lambda **kw: (
        _out(False, "cash below floor") if kw["cash_after"] < 200 else plain(**kw))
    out = engine.run_replay(params=make_params(human_approved=True), data=data, rules=rules)
    s = _scenario(out, "at_time", True)
    g1 = next(m for m in s["missions_denied"] if m["mission"] == "g1")
    assert g1["denied_by"] == "launch gate" and g1["denied_at_tick"] == 400
    assert g1["spend_avoided_usd"] == 2130 and g1["spend_already_made_usd"] == 0
    assert s["credit_not_drawn_usd"] == 1700 and s["fees_avoided_usd"] == 34


def test_recorded_net_value_cross_check_is_absent_without_nev(result):
    assert result["counterfactual"]["recorded_net_value"] is None


# ------------------------------------------------------------- mechanics

def test_decider_batches_and_deduplicates():
    rules = make_rules(with_batch=True)
    decider = engine.Decider(rules)
    rows = [{"health_permille": 900 - (i % 10), "debris_kg": 0, "debris_prev_kg": 0,
             "packed": False, "clear_ticks": 0} for i in range(40)]
    outs = decider.many("shelter", rows)
    assert len(outs) == 40 and all(o["action"] == "hold" for o in outs)
    assert rules.batch_calls == [("shelter", 10)]         # 10 distinct inputs, one call
    decider.many("shelter", rows)
    assert rules.batch_calls == [("shelter", 10)]         # all cached
    decider.one("irreversible", depends_on_step=False, dependency_verified=False)
    assert len(rules.batch_calls) == 1                    # small calls go one by one


def test_decider_rejects_malformed_rule_output():
    rules = make_rules()
    rules.irreversible_decision = lambda **kw: {"allow": True}
    with pytest.raises(ValueError, match="irreversible_decision"):
        engine.Decider(rules).one("irreversible", depends_on_step=False,
                                  dependency_verified=False)


def test_fail_closed_answers_stop_the_replay(data):
    rules = make_rules()
    rules.irreversible_decision = lambda **kw: _out(False, "engine_error")
    with pytest.raises(engine.RuleEngineError, match="irreversible_decision"):
        engine.run_replay(params=make_params(), data=data, rules=rules)

    rules = make_rules()
    rules.limits = lambda: dict(LIMITS, engine="unavailable", engine_error="no binary")
    with pytest.raises(engine.RuleEngineError, match="no binary"):
        engine.run_replay(params=make_params(), data=data, rules=rules)


def test_every_decision_is_listed_with_the_rules_that_saw_it(result):
    index = {d["tick"]: d for d in result["decisions"] if d["kind"] != "borrow"}
    assert len(result["decisions"]) == len(DECISIONS)
    assert index[120]["evaluated_by"] == ["launch gate", "trial", "reservation"]
    assert index[410]["evaluated_by"] == ["irreversible step"]
    assert index[260]["evaluated_by"] == []           # a loss is not a decision


def test_unit_conversions():
    assert engine.kg(21.7) == 21700 and engine.kg(None) is None
    assert engine.permille_from_pct(15.9) == 159 and engine.permille_from_pct(100) == 1000
    assert engine.permille_from_fraction(0.297) == 297
    assert engine.permille_from_fraction(None) is None
    assert engine.unit_label("geo1 (salvage test at 30 percent health)") == "geo1"


def test_result_is_json_serialisable_and_report_renders(result):
    json.dumps(result)
    text = report.render_markdown(result)
    assert text.startswith("# Match replay against the operating rules")
    for rule in ("Launch gate", "Trial", "Shelter", "Retire", "Borrowing",
                 "Irreversible step", "Reservation"):
        assert "| %s |" % rule in text
    assert "the operator" in text
    assert "unknown" in text
