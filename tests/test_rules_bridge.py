"""Tests for rules/bridge.py, the Python face of the Bend gates. Run:
    .venv/bin/python -m pytest tests/test_rules_bridge.py -q

What is checked here is the bridge, not the rules: the rules are proved in
rules/PROOF.bend. These tests ask whether a question put through Python reaches
the Bend code with every field in the right place, and whether anything that
goes wrong on the way comes back as a refusal.

    SAMPLES       one or more inputs per branch of every rule, with the answer the
                  rule text gives. The same inputs sit in rules/selfcheck.bend as
                  direct calls of the Bend functions, and the two are compared.
    the oracle    a second, test-only statement of the rules, compared with the
                  bridge on a few thousand seeded random inputs per rule.
"""
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rules import bridge  # noqa: E402

DEFAULTS = {
    "cash_floor": 150000, "debt_cap": 600000, "debris_gate_kg": 5000, "risk_gate_permille": 500,
    "trial_ticks": 40, "pack_at_kg": 5000, "debris_jump_kg": 3000, "clear_at_kg": 2000, "clear_ticks": 30,
    "payback_safety_num": 2, "payback_safety_den": 1, "retire_health_permille": 250, "retire_temp_k": 345,
    "unpack_light_ticks": 10, "build_light_ticks": 18, "night_spare_ticks": 5,
}
SHIPPED_LIMITS = bridge.LIMITS_PATH


@pytest.fixture(autouse=True)
def default_limits(tmp_path, monkeypatch):
    """Every test runs against the default limits, whatever limits.json holds today."""
    path = tmp_path / "limits.json"
    path.write_text(json.dumps(DEFAULTS))
    monkeypatch.setattr(bridge, "LIMITS_PATH", path)
    return path


def launch(cash_after, debris_kg, risk_permille, repair_on_site, units_in_orbit, trial_passed):
    return "launch", dict(cash_after=cash_after, debris_kg=debris_kg, risk_permille=risk_permille,
                          repair_on_site=repair_on_site, units_in_orbit=units_in_orbit, trial_passed=trial_passed)


def shelter(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks):
    return "shelter", dict(health_permille=health_permille, debris_kg=debris_kg, debris_prev_kg=debris_prev_kg,
                           packed=packed, clear_ticks=clear_ticks)


def borrow(amount, debt, payback_ticks, ticks_left, human_approved):
    return "borrow", dict(amount=amount, debt=debt, payback_ticks=payback_ticks, ticks_left=ticks_left,
                          human_approved=human_approved)


def irreversible(depends_on_step, dependency_verified):
    return "irreversible", dict(depends_on_step=depends_on_step, dependency_verified=dependency_verified)


def reserve(cash, reserved, cost):
    return "reserve", dict(cash=cash, reserved=reserved, cost=cost)


def retire(health_permille, temp_k, can_pack):
    return "retire", dict(health_permille=health_permille, temp_k=temp_k, can_pack=can_pack)


def light(state, ticks_left, need_ticks):
    return "light", dict(state=state, ticks_left=ticks_left, need_ticks=need_ticks)


def night(battery_kwh, idle_kwh, dark_ticks):
    return "night", dict(battery_kwh=battery_kwh, idle_kwh=idle_kwh, dark_ticks=dark_ticks)


def charge(kwh, gain_kwh, cap_kwh, state="read"):
    return "charge", dict(state=state, kwh=kwh, gain_kwh=gain_kwh, rest_ticks=8, cap_kwh=cap_kwh, draw_kwh=100, dark_ticks=28)


def evidence(*facts):
    return "evidence", dict(facts=list(facts))


def spend(used, granted, spent, cost, max_usd):
    return "spend", dict(used=used, granted=granted, spent=spent, cost=cost, max_usd=max_usd)


T, F = True, False
# name -> ((rule, keyword arguments), "<action> <reason>" as the rule text gives it).
# The names and inputs are those of rules/selfcheck.bend; an overdrawn balance is -1 here.
SAMPLES = {
    # launch: allow, and each denial in priority order
    "launch_clear": (launch(400000, 1200, 80, F, 0, F), "allow ok"),
    "launch_at_floor": (launch(150000, 1200, 80, F, 0, F), "allow ok"),
    "launch_under_floor": (launch(149999, 1200, 80, T, 0, T), "deny cash_floor"),
    "launch_overdrawn": (launch(-1, 1200, 80, T, 0, T), "deny cash_floor"),
    "launch_debris_gate": (launch(400000, 5000, 80, F, 0, F), "deny debris"),
    "launch_under_debris_gate": (launch(400000, 4999, 80, F, 0, F), "allow ok"),
    "launch_risk_gate": (launch(400000, 1200, 500, F, 0, F), "deny debris"),
    "launch_under_risk_gate": (launch(400000, 1200, 499, F, 0, F), "allow ok"),
    "launch_gate_with_repair": (launch(400000, 9000, 900, T, 0, F), "allow ok"),
    "launch_second_untried": (launch(400000, 1200, 80, F, 1, F), "deny trial"),
    "launch_second_tried": (launch(400000, 1200, 80, F, 1, T), "allow ok"),
    "launch_floor_before_debris": (launch(1000, 9000, 900, F, 3, F), "deny cash_floor"),
    "launch_debris_before_trial": (launch(400000, 9000, 80, F, 3, F), "deny debris"),
    # shelter: both pack triggers, deploy, and each reason to hold
    "shelter_level": (shelter(800, 5000, 4900, F, 0), "pack debris_level"),
    "shelter_jump": (shelter(800, 4000, 1000, F, 0), "pack debris_jump"),
    "shelter_small_rise": (shelter(800, 3999, 1000, F, 0), "hold no_threat"),
    "shelter_half_health": (shelter(500, 5000, 4900, F, 0), "pack debris_level"),
    "shelter_weak_level": (shelter(499, 5000, 4900, F, 0), "hold health_low"),
    "shelter_weak_jump": (shelter(499, 4000, 1000, F, 0), "hold health_low"),
    "shelter_falling": (shelter(800, 1000, 4000, F, 0), "hold no_threat"),
    "shelter_packed_dirty": (shelter(800, 2000, 2500, T, 99), "hold debris_not_clear"),
    "shelter_packed_early": (shelter(800, 1999, 2500, T, 29), "hold clear_wait"),
    "shelter_packed_clear": (shelter(800, 1999, 2500, T, 30), "deploy clear"),
    "shelter_packed_weak_clear": (shelter(100, 0, 0, T, 500), "deploy clear"),
    "shelter_packed_level": (shelter(900, 9000, 1000, T, 0), "hold debris_not_clear"),
    # borrow: allow, and each denial in priority order
    "borrow_ok": (borrow(100000, 200000, 50, 100, T), "allow ok"),
    "borrow_unapproved": (borrow(100000, 200000, 50, 100, F), "deny not_approved"),
    "borrow_at_cap": (borrow(400000, 200000, 50, 100, T), "allow ok"),
    "borrow_over_cap": (borrow(400001, 200000, 50, 100, T), "deny debt_cap"),
    "borrow_slow": (borrow(100000, 200000, 51, 100, T), "deny payback"),
    "borrow_slow_odd": (borrow(100000, 200000, 50, 99, T), "deny payback"),
    "borrow_cap_before_payback": (borrow(900000, 0, 500, 10, T), "deny debt_cap"),
    "borrow_unapproved_first": (borrow(900000, 0, 500, 10, F), "deny not_approved"),
    # irreversible
    "irreversible_unverified": (irreversible(T, F), "deny unverified_dependency"),
    "irreversible_verified": (irreversible(T, T), "allow ok"),
    "irreversible_free": (irreversible(F, F), "allow ok"),
    "irreversible_free_verified": (irreversible(F, T), "allow ok"),
    # reserve
    "reserve_ok": (reserve(400000, 100000, 150000), "allow ok"),
    "reserve_one_short": (reserve(400000, 100000, 150001), "deny insufficient"),
    "reserve_all_reserved": (reserve(400000, 250000, 1), "deny insufficient"),
    "reserve_overdrawn": (reserve(-1, 0, 0), "deny insufficient"),
    "reserve_under_floor_free": (reserve(100000, 0, 0), "deny insufficient"),
    # retire
    "retire_fine": (retire(900, 300, T), "hold within_limits"),
    "retire_hot_packs": (retire(500, 345, T), "pack temp_high"),
    "retire_hot_weak": (retire(499, 345, T), "scrap temp_high"),
    "retire_hot_cannot_pack": (retire(900, 400, F), "scrap temp_high"),
    "retire_worn": (retire(249, 300, T), "scrap health_low"),
    "retire_at_retire_health": (retire(250, 344, F), "hold within_limits"),
    "retire_worn_and_hot": (retire(100, 395, F), "scrap temp_high"),
    "light_unknown": (light("unknown", 0, 10), "deny unknown_light"),
    "light_dark": (light("dark", 14, 10), "deny no_light"),
    "light_dusk": (light("lit", 9, 10), "deny dusk"),
    "light_enough": (light("lit", 10, 10), "allow ok"),
    "light_always": (light("always", 0, 10), "allow ok"),
    "night_empty": (night(0, 31, 28), "deny no_power"),
    "night_no_spare": (night(868, 31, 28), "deny no_power"),
    "night_exact": (night(1023, 31, 28), "allow ok"),
    "night_one_short": (night(1022, 31, 28), "deny no_power"),
    "charge_unread": (charge(0, 100, 9000, "unknown"), "deny unknown_charge"),
    "charge_exact": (charge(2500, 100, 5100), "allow ok"),
    "charge_one_short": (charge(2499, 100, 5100), "deny uncharged"),
    "charge_small_batteries": (charge(3000, 900, 3299), "deny uncharged"),
    "evidence_none": (evidence(), "deny no_evidence"),
    "evidence_guess_last": (evidence(("measured", 0, 0, T), ("guess", 0, 0, F)), "deny guessed"),
    "evidence_low_rosier": (evidence(("measured", 90, 0, T)), "deny rosier"),
    "evidence_high_rosier": (evidence(("accepted", 0, 0, F), ("measured", 20, 300, F)), "deny rosier"),
    "evidence_sound": (evidence(("measured", 0, 5, T), ("measured", 300, 300, F), ("accepted", 0, 0, F)), "allow ok"),
    "spend_exact": (spend(4, 5, 60, 40, 100), "allow ok"),
    "spend_over": (spend(4, 5, 60, 41, 100), "deny budget"),
    "spend_units": (spend(5, 5, 0, 1, 100), "deny units"),
}
SINGLE = {
    "launch": bridge.launch_decision, "shelter": bridge.shelter_decision, "borrow": bridge.borrow_decision,
    "irreversible": bridge.irreversible_decision, "reserve": bridge.reserve_decision, "retire": bridge.retire_decision,
    "light": bridge.light_decision, "night": bridge.night_decision, "charge": bridge.charge_decision, "evidence": bridge.evidence_decision, "spend": bridge.spend_decision,
}
GO = {"allow", "pack", "deploy", "scrap"}


def as_dict(text):
    action, reason = text.split(" ")
    return {"allow": action in GO, "action": action, "reason": reason}


def as_text(answer):
    return f"{answer['action']} {answer['reason']}"


# ------------------------------------------------------------------ the engine

def test_engine_is_the_bend_code():
    assert bridge.limits()["engine"] == "bend"
    assert bridge.BINARY.is_file()


def test_shipped_limits_are_the_approved_numbers():
    """Shelter limits differ from the test defaults: with a yard on site, moderate debris is repaired, not hidden from."""
    approved = dict(DEFAULTS, pack_at_kg=30000, debris_jump_kg=20000, clear_at_kg=8000, clear_ticks=10)
    assert json.loads(SHIPPED_LIMITS.read_text()) == approved


def test_limits_reports_the_numbers_in_use():
    got = bridge.limits()
    assert {k: got[k] for k in DEFAULTS} == DEFAULTS


# -------------------------------------------------- every branch of every rule

@pytest.mark.parametrize("name", SAMPLES)
def test_sample(name):
    (kind, args), want = SAMPLES[name]
    assert SINGLE[kind](**args) == as_dict(want)


def test_samples_cover_every_answer_the_bend_code_can_give():
    seen = {(kind, want) for (kind, _), want in SAMPLES.values()}
    every = {(kind, line) for kind, lines in bridge._ANSWERS.items() for line in lines}
    assert seen == every


def test_samples_match_direct_calls_of_the_bend_functions():
    """rules/selfcheck.bend calls the decision functions with literal values, with no
    row parsing in between. Same inputs, same answers, or a field is in the wrong place."""
    bend = bridge._find_bend()
    if bend is None:
        pytest.skip("bend is not installed")
    r = subprocess.run([bend, "selfcheck.bend"], cwd=bridge.HERE, capture_output=True, text=True, timeout=120,
                       env={"BEND_NO_TELEMETRY": "1", "PATH": "/usr/bin:/bin", "HOME": str(Path.home())})
    assert r.returncode == 0, r.stdout + r.stderr
    direct = dict(line.split(" ", 1) for line in r.stdout.splitlines())
    assert set(direct) == set(SAMPLES)
    by_kind = {}
    for name, ((kind, args), _) in SAMPLES.items():
        by_kind.setdefault(kind, []).append((name, args))
    for kind, items in by_kind.items():
        answers = bridge.decide_many(kind, [args for _, args in items])
        for (name, _), answer in zip(items, answers):
            assert as_text(answer) == direct[name], name


# ------------------------------------------------------- limits and overrides

def test_none_takes_the_floor_and_cap_from_limits():
    _, args = launch(150000, 0, 0, F, 0, F)
    assert bridge.launch_decision(**args)["allow"] is True
    assert bridge.launch_decision(cash_floor=None, **args)["allow"] is True
    assert bridge.launch_decision(cash_floor=150001, **args) == as_dict("deny cash_floor")
    assert bridge.launch_decision(cash_floor=0, **{**args, "cash_after": 0})["allow"] is True
    _, args = borrow(600001, 0, 1, 100, T)
    assert bridge.borrow_decision(**args) == as_dict("deny debt_cap")
    assert bridge.borrow_decision(debt_cap=600001, **args)["allow"] is True
    _, args = reserve(100, 40, 60)
    assert bridge.reserve_decision(**args) == as_dict("deny insufficient")
    assert bridge.reserve_decision(cash_floor=0, **args)["allow"] is True
    assert bridge.reserve_decision(cash_floor=1, **args) == as_dict("deny insufficient")


def test_a_changed_limits_file_changes_the_answers(default_limits):
    edited = dict(DEFAULTS, debris_gate_kg=1000, pack_at_kg=100, payback_safety_num=1, retire_temp_k=500,
                  clear_ticks=5)
    default_limits.write_text(json.dumps(edited))
    assert as_text(bridge.launch_decision(**launch(400000, 1200, 80, F, 0, F)[1])) == "deny debris"
    assert as_text(bridge.shelter_decision(**shelter(800, 100, 90, F, 0)[1])) == "pack debris_level"
    assert as_text(bridge.shelter_decision(**shelter(800, 0, 0, T, 5)[1])) == "deploy clear"
    assert as_text(bridge.borrow_decision(**borrow(1, 0, 100, 100, T)[1])) == "allow ok"
    assert as_text(bridge.retire_decision(**retire(900, 400, F)[1])) == "hold within_limits"


def test_a_broken_limits_file_fails_closed(default_limits):
    default_limits.write_text(json.dumps({k: v for k, v in DEFAULTS.items() if k != "debris_gate_kg"}))
    assert bridge.launch_decision(**launch(400000, 0, 0, F, 0, F)[1]) == as_dict("deny engine_error")
    with pytest.raises(KeyError):
        bridge.limits()
    default_limits.write_text(json.dumps(dict(DEFAULTS, payback_safety_den=0)))
    assert bridge.borrow_decision(**borrow(1, 0, 1, 100, T)[1]) == as_dict("deny invalid_input")
    default_limits.write_text(json.dumps(dict(DEFAULTS, cash_floor=150000.0)))
    assert bridge.reserve_decision(**reserve(10**9, 0, 0)[1]) == as_dict("deny engine_error")


# ---------------------------------------------------------------- fail closed

BAD_VALUES = [
    ("launch", "cash_after", 400000.0), ("launch", "cash_after", "400000"), ("launch", "cash_after", None),
    ("launch", "cash_after", True), ("launch", "cash_after", 10**12 + 1), ("launch", "debris_kg", -1),
    ("launch", "risk_permille", 1001), ("launch", "risk_permille", 80.0), ("launch", "repair_on_site", 0),
    ("launch", "repair_on_site", None), ("launch", "trial_passed", "False"), ("launch", "units_in_orbit", -1),
    ("launch", "cash_floor", -1), ("launch", "cash_floor", 1.5),
    ("shelter", "health_permille", 1001), ("shelter", "health_permille", -1), ("shelter", "debris_kg", 4999.9),
    ("shelter", "debris_prev_kg", -5), ("shelter", "packed", 1), ("shelter", "clear_ticks", 10**9 + 1),
    ("borrow", "amount", -100), ("borrow", "debt", -1), ("borrow", "debt_cap", -1), ("borrow", "payback_ticks", -1),
    ("borrow", "ticks_left", -1), ("borrow", "ticks_left", 10**9 + 1), ("borrow", "human_approved", 1),
    ("borrow", "human_approved", "yes"),
    ("irreversible", "depends_on_step", ""), ("irreversible", "depends_on_step", 1.0),
    ("irreversible", "dependency_verified", None), ("irreversible", "dependency_verified", 1),
    ("reserve", "cash", 1e6), ("reserve", "reserved", -1), ("reserve", "cost", -1), ("reserve", "cost", 10**13),
    ("reserve", "cash_floor", -1),
    ("retire", "health_permille", 1001), ("retire", "temp_k", -1), ("retire", "temp_k", 300.5),
    ("retire", "can_pack", None),
    ("light", "state", "noon"), ("light", "state", None), ("light", "state", "lit 99"), ("light", "ticks_left", -1), ("light", "ticks_left", None),
    ("night", "battery_kwh", 850.5), ("night", "idle_kwh", 0), ("night", "dark_ticks", None), ("night", "night_spare_ticks", -1),
    ("charge", "state", None), ("charge", "state", "full"), ("charge", "kwh", 10.5), ("charge", "kwh", -1), ("charge", "gain_kwh", -1),
    ("charge", "rest_ticks", 1001), ("charge", "cap_kwh", None), ("charge", "draw_kwh", 0), ("charge", "dark_ticks", None),
    ("evidence", "facts", None), ("evidence", "facts", [("hearsay", 1, 1, True)]), ("evidence", "facts", [("measured", 1.5, 1, True)]),
    ("evidence", "facts", [("measured", 1, 1, 1)]), ("evidence", "facts", [("measured", 1, 1)]), ("evidence", "facts", ["guess"]),
    ("spend", "cost", 10.5), ("spend", "cost", -5), ("spend", "used", None),
]
GOOD = {
    "launch": launch(400000, 1200, 80, F, 0, F)[1], "shelter": shelter(800, 5000, 4900, F, 0)[1],
    "borrow": borrow(100000, 200000, 50, 100, T)[1], "irreversible": irreversible(F, F)[1],
    "reserve": reserve(400000, 100000, 150000)[1], "retire": retire(500, 345, T)[1],
    "light": light("lit", 20, 10)[1], "night": night(1700, 44, 28)[1], "charge": charge(2500, 100, 5100)[1], "evidence": evidence(("measured", 0, 0, T))[1],
    "spend": spend(0, 1, 0, 10, 100)[1],
}
CLOSED = {"shelter": "hold", "retire": "hold"}


@pytest.mark.parametrize("kind,field,value", BAD_VALUES)
def test_a_bad_value_is_refused(kind, field, value):
    assert SINGLE[kind](**GOOD[kind])["allow"] is True     # the same question, well formed, gets a yes
    answer = SINGLE[kind](**{**GOOD[kind], field: value})
    assert answer == {"allow": False, "action": CLOSED.get(kind, "deny"), "reason": "invalid_input"}


def test_a_wrong_argument_name_raises():
    with pytest.raises(TypeError):
        bridge.launch_decision(cash_after=1, debris_kg=1, risk_permille=1, repair_on_site=False, units_in_orbit=0)
    with pytest.raises(TypeError):
        bridge.decide_many("reserve", [dict(cash=1, reserved=0, cost=0, floor=0)])
    with pytest.raises(TypeError):
        bridge.decide_many("retire", [dict(health_permille=900, temp_k=300)])
    with pytest.raises(ValueError):
        bridge.decide_many("sell", [])


def test_no_engine_means_no_permission(monkeypatch):
    def gone():
        raise bridge.EngineError("no binary")
    monkeypatch.setattr(bridge, "_engine", gone)
    for kind in SINGLE:
        assert SINGLE[kind](**GOOD[kind]) == {"allow": False, "action": CLOSED.get(kind, "deny"), "reason": "engine_error"}
    got = bridge.limits()
    assert got["engine"] == "unavailable" and "no binary" in got["engine_error"]


@pytest.mark.parametrize("script", ["exit 3", "echo 'allow ok'; echo extra", "echo ALLOW", "echo 'allow debris'",
                                    "echo 'pack ok'", "true", "sleep 5"])
def test_an_engine_that_misbehaves_means_no_permission(tmp_path, monkeypatch, script):
    fake = tmp_path / "fake_cli"
    fake.write_text("#!/bin/sh\n" + script + "\n")
    fake.chmod(0o755)
    monkeypatch.setattr(bridge, "_engine", lambda: fake)
    monkeypatch.setattr(bridge, "TIMEOUT_S", 1)
    for kind in ("launch", "shelter"):
        assert SINGLE[kind](**GOOD[kind]) == {"allow": False, "action": CLOSED.get(kind, "deny"), "reason": "engine_error"}


def test_the_binary_is_rebuilt_when_the_sources_change(tmp_path, monkeypatch):
    if bridge._find_bend() is None or shutil.which("clang") is None:
        pytest.skip("needs bend and clang")
    for name in ("gates.bend", "cli.bend"):
        shutil.copy(bridge.HERE / name, tmp_path / name)
    monkeypatch.setattr(bridge, "HERE", tmp_path)
    monkeypatch.setattr(bridge, "SOURCES", (tmp_path / "gates.bend", tmp_path / "cli.bend"))
    monkeypatch.setattr(bridge, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(bridge, "BINARY", tmp_path / "build" / "rules_cli")
    monkeypatch.setattr(bridge, "STAMP", tmp_path / "build" / "rules_cli.sha256")
    monkeypatch.setattr(bridge, "_engine_ok", None)
    ask = dict(depends_on_step=True, dependency_verified=False)
    assert as_text(bridge.irreversible_decision(**ask)) == "deny unverified_dependency"
    first = (tmp_path / "build" / "rules_cli.sha256").read_text()
    # A different wire text for the same decision: visible only if the binary is rebuilt.
    src = (tmp_path / "gates.bend").read_text()
    assert src.count('"unverified_dependency"') == 1
    (tmp_path / "gates.bend").write_text(src.replace('"unverified_dependency"', '"unverified_dep"'))
    monkeypatch.setattr(bridge, "_engine_ok", None)     # what a new process starts with
    assert bridge.irreversible_decision(**ask) == as_dict("deny engine_error")   # an answer this bridge does not know
    assert (tmp_path / "build" / "rules_cli.sha256").read_text() != first


# ------------------------------------------------------------ depends_on_step

@pytest.mark.parametrize("step,depends", [(True, True), (False, False), (None, False), ("launch-3", True),
                                          (0, True), (7, True)])
def test_depends_on_step_may_be_a_flag_or_a_step_id(step, depends):
    blocked = bridge.irreversible_decision(depends_on_step=step, dependency_verified=False)
    assert blocked == as_dict("deny unverified_dependency" if depends else "allow ok")
    assert bridge.irreversible_decision(depends_on_step=step, dependency_verified=True)["allow"] is True


# ----------------------------------------------------------------- the oracle
# A second statement of the rules, written from the rule text and used only here.

def oracle(kind, a, lim):
    if kind == "launch":
        floor = lim["cash_floor"] if a.get("cash_floor") is None else a["cash_floor"]
        if a["cash_after"] < floor:
            return "deny cash_floor"
        over = a["debris_kg"] >= lim["debris_gate_kg"] or a["risk_permille"] >= lim["risk_gate_permille"]
        if over and not a["repair_on_site"]:
            return "deny debris"
        if a["units_in_orbit"] >= 1 and not a["trial_passed"]:
            return "deny trial"
        return "allow ok"
    if kind == "shelter":
        level = a["debris_kg"] >= lim["pack_at_kg"]
        jump = a["debris_kg"] - a["debris_prev_kg"] >= lim["debris_jump_kg"]
        if not a["packed"]:
            if not (level or jump):
                return "hold no_threat"
            if a["health_permille"] < 500:
                return "hold health_low"
            return "pack debris_level" if level else "pack debris_jump"
        if a["debris_kg"] >= lim["clear_at_kg"]:
            return "hold debris_not_clear"
        return "deploy clear" if a["clear_ticks"] >= lim["clear_ticks"] else "hold clear_wait"
    if kind == "borrow":
        cap = lim["debt_cap"] if a.get("debt_cap") is None else a["debt_cap"]
        if not a["human_approved"]:
            return "deny not_approved"
        if a["debt"] + a["amount"] > cap:
            return "deny debt_cap"
        if a["payback_ticks"] * lim["payback_safety_num"] > a["ticks_left"] * lim["payback_safety_den"]:
            return "deny payback"
        return "allow ok"
    if kind == "irreversible":
        return "deny unverified_dependency" if a["depends_on_step"] and not a["dependency_verified"] else "allow ok"
    if kind == "reserve":
        floor = lim["cash_floor"] if a.get("cash_floor") is None else a["cash_floor"]
        return "deny insufficient" if a["cash"] - a["reserved"] - a["cost"] < floor else "allow ok"
    if kind == "retire":
        hot = a["temp_k"] >= lim["retire_temp_k"]
        if a["can_pack"] and a["health_permille"] >= 500 and hot:
            return "pack temp_high"
        if hot:
            return "scrap temp_high"
        return "scrap health_low" if a["health_permille"] < lim["retire_health_permille"] else "hold within_limits"
    if kind == "light":
        if a["state"] in ("unknown", "dark"):
            return {"unknown": "deny unknown_light", "dark": "deny no_light"}[a["state"]]
        return "deny dusk" if a["state"] == "lit" and a["ticks_left"] < a["need_ticks"] else "allow ok"
    if kind == "night":                 # lived through tick by tick, not multiplied out
        charge = a["battery_kwh"]
        for _ in range(a["dark_ticks"] + lim["night_spare_ticks"]):
            charge -= a["idle_kwh"]
        return "allow ok" if charge >= 0 else "deny no_power"
    if kind == "charge":                # filled up and drained tick by tick
        if a["state"] == "unknown":
            return "deny unknown_charge"
        held = a["kwh"]
        for _ in range(a["rest_ticks"]):
            held += a["gain_kwh"]
        held = min(held, a["cap_kwh"])
        for _ in range(a["dark_ticks"] + lim["night_spare_ticks"]):
            held -= a["draw_kwh"]
        return "allow ok" if held >= 0 else "deny uncharged"
    if kind == "evidence":
        for how, model, seen, low in a["facts"]:
            if how == "guess":
                return "deny guessed"
            if how == "measured" and (model > seen if low else model < seen):
                return "deny rosier"
        return "allow ok" if a["facts"] else "deny no_evidence"
    if kind == "spend":
        if a["granted"] - a["used"] < 1:
            return "deny units"
        return "deny budget" if a["max_usd"] - a["spent"] < a["cost"] else "allow ok"
    raise AssertionError(kind)


def near(rng, *points, spread=3, lo=0, hi=10**12):
    """A value at, just under or just over one of the thresholds, or anywhere at all."""
    if rng.random() < 0.15:
        return rng.randint(lo, min(hi, 2_000_000))
    return min(hi, max(lo, rng.choice(points) + rng.randint(-spread, spread)))


def random_row(kind, rng, lim):
    flag = lambda: rng.random() < 0.5  # noqa: E731
    if kind == "launch":
        row = dict(cash_after=near(rng, lim["cash_floor"], 0, lo=-10**6), debris_kg=near(rng, lim["debris_gate_kg"], 0),
                   risk_permille=near(rng, lim["risk_gate_permille"], 0, 1000, hi=1000), repair_on_site=flag(),
                   units_in_orbit=rng.choice([0, 0, 1, 1, 2, 9]), trial_passed=flag())
        if rng.random() < 0.3:
            row["cash_floor"] = rng.choice([None, 0, near(rng, row["cash_after"] if row["cash_after"] > 0 else 0)])
        return row
    if kind == "shelter":
        prev = near(rng, 0, lim["clear_at_kg"], lim["pack_at_kg"])
        return dict(health_permille=near(rng, 500, 0, 1000, hi=1000),
                    debris_kg=near(rng, lim["clear_at_kg"], lim["pack_at_kg"], prev + lim["debris_jump_kg"], 0),
                    debris_prev_kg=prev, packed=flag(), clear_ticks=near(rng, lim["clear_ticks"], 0, hi=10**9))
    if kind == "borrow":
        debt = near(rng, 0, lim["debt_cap"] // 2, lim["debt_cap"])
        left = near(rng, 0, 100, 1001, hi=10**9)
        row = dict(amount=near(rng, 0, max(0, lim["debt_cap"] - debt), lim["debt_cap"]), debt=debt,
                   payback_ticks=near(rng, 0, left // 2, left, hi=10**9), ticks_left=left,
                   human_approved=rng.random() < 0.8)
        if rng.random() < 0.3:
            row["debt_cap"] = rng.choice([None, 0, debt + row["amount"], max(0, debt + row["amount"] - 1)])
        return row
    if kind == "irreversible":
        return dict(depends_on_step=flag(), dependency_verified=flag())
    if kind == "reserve":
        reserved, cost = near(rng, 0, 50000, 200000), near(rng, 0, 1, 80000)
        row = dict(cash=near(rng, lim["cash_floor"] + reserved + cost, 0, lim["cash_floor"], lo=-10**6),
                   reserved=reserved, cost=cost)
        if rng.random() < 0.3:
            row["cash_floor"] = rng.choice([None, 0, max(0, row["cash"] - reserved - cost), 10**12])
        return row
    if kind == "retire":
        return dict(health_permille=near(rng, 500, lim["retire_health_permille"], 0, 1000, hi=1000),
                    temp_k=near(rng, lim["retire_temp_k"], 395, 0), can_pack=flag())
    if kind == "light":
        need = rng.randint(0, 30)
        return dict(state=rng.choice(["unknown", "dark", "lit", "lit", "lit", "always"]), ticks_left=near(rng, need, 0), need_ticks=need)
    if kind == "night":
        idle, dark = rng.randint(1, 60), rng.randint(0, 60)
        return dict(battery_kwh=near(rng, idle * (dark + lim["night_spare_ticks"]), idle * dark, 0), idle_kwh=idle, dark_ticks=dark)
    if kind == "charge":
        draw, dark, gain, rest = rng.randint(1, 5000), rng.randint(0, 60), rng.randint(0, 3000), rng.randint(0, 10)
        need = draw * (dark + lim["night_spare_ticks"])
        return dict(state=rng.choice(["read"] * 9 + ["unknown"]), kwh=near(rng, max(0, need - gain * rest), need), gain_kwh=gain, rest_ticks=rest,
                    cap_kwh=near(rng, need, need, 2 * need), draw_kwh=draw, dark_ticks=dark)
    if kind == "evidence":
        fact = lambda: (rng.choice(["measured"] * 8 + ["accepted", "guess"]), rng.randint(0, 9), rng.randint(0, 9), flag())  # noqa: E731
        return dict(facts=[fact() for _ in range(rng.choice([0, 1, 1, 2, 3, 6]))])
    if kind == "spend":
        spent, cost = near(rng, 0, 900000), near(rng, 0, 1, 700000)
        return dict(used=rng.randint(0, 6), granted=rng.randint(0, 6), spent=spent, cost=cost, max_usd=near(rng, spent + cost, 0))
    raise AssertionError(kind)


@pytest.mark.parametrize("kind", sorted(SINGLE))
def test_bridge_agrees_with_the_oracle_on_random_inputs(kind):
    rng = random.Random(f"rules-{kind}")
    rows = [random_row(kind, rng, DEFAULTS) for _ in range(3000)]
    answers = bridge.decide_many(kind, rows)
    assert len(answers) == len(rows)
    seen = set()
    for row, answer in zip(rows, answers):
        want = oracle(kind, row, DEFAULTS)
        assert as_text(answer) == want, row
        assert answer["allow"] is (answer["action"] in GO)
        seen.add(want)
    assert seen == set(bridge._ANSWERS[kind])     # the random inputs reached every branch


def test_decide_many_keeps_order_and_isolates_bad_rows():
    rows = [GOOD["reserve"], dict(cash=1.5, reserved=0, cost=0), dict(cash=0, reserved=0, cost=0),
            dict(cash=10**12, reserved=10**12 + 1, cost=0), GOOD["reserve"]]
    got = [as_text(a) for a in bridge.decide_many("reserve", rows)]
    assert got == ["allow ok", "deny invalid_input", "deny insufficient", "deny invalid_input", "allow ok"]
    assert bridge.decide_many("reserve", []) == []
    assert bridge.decide_many("launch", (GOOD["launch"] for _ in range(3))) == [as_dict("allow ok")] * 3


def test_single_call_and_batch_give_the_same_answer():
    for kind, call in SINGLE.items():
        rng = random.Random(f"single-{kind}")
        rows = [random_row(kind, rng, DEFAULTS) for _ in range(12)]
        assert [call(**row) for row in rows] == bridge.decide_many(kind, rows)


def test_the_rules_as_they_stand_were_proved():
    """rules/cloud/submit.sh writes the stamp after ALL PROOFS CHECK. A rule changed since then may not ship."""
    r = subprocess.run(["bash", str(SHIPPED_LIMITS.parent / "cloud" / "stamp.sh"), "check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
