"""The standing approval: what passes its checks flies within the limits, and nothing else does."""
import copy

import pytest

from company import approvals, evidence, mandate
from company.ledger import Ledger
from tools import auto_approve as A

M = {"words": "yes for all", "since_tick": 155_500, "until_tick": 171_360, "ships": 8, "per_body": 2, "tankers": 6, "max_usd_each": 5_500_000,
     "max_usd": 44_000_000, "kits": ["seed"], "counts": ["own"], "cleared": ["ast-mine-3"]}
MINE = lambda n, body="ast_s_1": {"name": n, "land": True, "body": body, "dest": body, "mine": {}, "least_lh2_t": 1.0}
CFG = {"mandate": M, "expeditions": [MINE(f"m{i}", f"ast_s_{i // 2}") for i in range(20)] + [MINE("own", "ast_s_90"), dict(MINE("moon"), body="moon")],
       "approved_missions": {"own": {"ships": 1, "tankers": 6, "max_usd": 5_500_000}}}
T = 156_000


def book(cfg=CFG, tick=T, **k):
    return {s["name"]: dict({"passed": True, "spec": mandate.digest(s), "tick": tick}, **k) for s in cfg["expeditions"]}


@pytest.fixture
def led(tmp_path):
    return Ledger(tmp_path / "a.db")


def ok(led, name="m0", cfg=CFG, tick=T, usd=8e5, kind="ships", b=None):
    return mandate.grant(led, cfg, name, tick, kind, usd, book(cfg) if b is None else b)[0] is not None


def test_a_checked_mission_is_covered_and_an_unchecked_one_is_not(led):
    assert ok(led)
    assert not ok(led, b={}) and not ok(led, b=book(passed=False)) and not ok(led, b=book(passed="yes"))
    assert not ok(led, cfg={k: v for k, v in CFG.items() if k != "mandate"})


def test_one_changed_setting_or_a_check_without_a_date_does_not_count(led):
    cfg = copy.deepcopy(CFG)
    cfg["expeditions"][0]["landing_share"] = 0.1
    assert not ok(led, cfg=cfg, b=book())
    assert ok(led, tick=T + 5_000) and not ok(led, tick=T - 1) and not ok(led, b=book(tick=None))


@pytest.mark.parametrize("least", [None, 0.0, 0.5])
def test_a_mission_that_could_leave_with_too_little_hydrogen_is_never_covered(led, least):
    cfg = copy.deepcopy(CFG)
    cfg["expeditions"][0]["least_lh2_t"] = least
    assert not ok(led, cfg=cfg)


def test_time_moon_and_missions_with_their_own_approval_are_outside(led):
    late = book(tick=171_361)
    assert not ok(led, tick=171_361, b=late) and ok(led, tick=171_360, b=book(tick=171_360)) and not ok(led, tick=None)
    assert not ok(led, "moon") and not ok(led, "own") and not ok(led, "nobody")


def test_eight_ships_counting_the_one_approved_by_itself(led):
    led.set("mission_spend", {**{f"m{2 * i}": {"ships": 1, "usd": 1e6} for i in range(6)}, "own": {"ships": 1, "usd": 1e6}})
    assert ok(led, "m14")
    led.set("mission_spend", {**led.get("mission_spend"), "m14": {"ships": 1, "usd": 1e6}})
    assert not ok(led, "m16")


def test_two_ships_to_one_body(led):
    led.set("mission_spend", {"m0": {"ships": 1, "usd": 1e6}})
    assert ok(led, "m1")
    cfg = dict(CFG, expeditions=[*CFG["expeditions"], MINE("third", "ast_s_0")])
    led.set("mission_spend", {"m0": {"ships": 1, "usd": 1e6}, "m1": {"ships": 1, "usd": 1e6}})
    assert not ok(led, "third", cfg=cfg) and ok(led, "m2", cfg=cfg)


def test_the_total_and_the_price_of_each(led):
    led.set("mission_spend", {f"m{2 * i}": {"ships": 1, "usd": 10.9e6} for i in range(4)})
    assert ok(led, "m10", usd=4e5) and not ok(led, "m10", usd=4.1e5) and not ok(led, "m10", usd=float("nan")) and not ok(led, "m10", usd=-1.0)
    led.set("mission_spend", {})
    ship = lambda usd: {"expedition": "m0", "cost": usd, "kits": ["seed"], "cargo": {}}
    real, mandate.checked = mandate.checked, lambda: book()
    try:
        assert approvals.mission(led, ship(8e5), CFG, T) == "m0"
        assert approvals.mission(led, ship(5.6e6), CFG, T) is None and approvals.mission(led, dict(ship(8e5), kits=["x"]), CFG, T) is None
        assert approvals.mission(led, ship(8e5), CFG) is None                   # no clock, no ship
        approvals.spend(led, "m0", ship(8e5))
        assert approvals.mission(led, ship(8e5), CFG, T) is None                # never a second one of the same name
    finally:
        mandate.checked = real


def test_a_lost_ship_stops_the_next_until_a_person_clears_it_but_not_the_tankers(led):
    led.set("expeditions", [{"id": "f1", "name": "ast-mine-3", "lost": True, "done": True}])
    assert ok(led)
    led.set("mission_spend", {"m0": {"ships": 1, "usd": 1e6}})
    led.set("expeditions", [{"id": "f2", "name": "m2", "lost": True, "done": True}])
    assert not ok(led, "m4") and ok(led, "m0", kind="tankers", usd=7e5, tick=171_400) and not ok(led, "m4", kind="tankers")
    assert ok(led, "m4", cfg=dict(CFG, mandate=dict(M, cleared=["ast-mine-3", "m2"])))


@pytest.mark.parametrize("key,bad", [("ships", "8"), ("max_usd", 4.4e7), ("until_tick", None), ("per_body", -1), ("max_usd_each", True)])
def test_a_standing_approval_that_cannot_be_read_covers_nothing(led, key, bad):
    assert not ok(led, cfg=dict(CFG, mandate=dict(M, **{key: bad})))


# ---- the checks themselves
SPEC = {"name": "x", "evidence": "e", "body": "ast_s_0", "land": True, "mine": {"least_ore_t": {"metals": 5e4}}}
STATE = {"tick": T, "ore": {"ast_s_0": {"metals": 1e5}}}


def judge(monkeypatch, tests=lambda: (True, "ran"), state=STATE, grades={"metals": 1.0}, **k):
    parts = dict(guess_check=(True, "", ["a"]), fuel_check=(True, ""), mine_check=(True, ""))
    for n, v in {**parts, **{f"{a}_check": b for a, b in k.items() if a != "ready"}}.items():
        monkeypatch.setattr(A, n, lambda *a, v=v: v)
    monkeypatch.setattr(evidence, "ready", lambda *a: k.get("ready", (True, "")))
    out, _ = A.verdict("x", {"expeditions": [SPEC]}, state, {"ast_s_0": {}}, grades, None, tests)
    return "tests" in out and all(o for o, _ in out.values())


def test_all_checks_must_pass(monkeypatch):
    assert judge(monkeypatch)
    for bad in (dict(guess=(False, "", ["new"])), dict(fuel=(False, "")), dict(mine=(False, "")), dict(ready=(False, "dug out")), dict(tests=lambda: (False, ""))):
        assert not judge(monkeypatch, **bad)


def test_what_was_not_read_is_a_refusal(monkeypatch):
    assert not judge(monkeypatch, state={"tick": T, "ore": {}}) and not judge(monkeypatch, grades={}) and not judge(monkeypatch, state={"tick": T, "ore": {"ast_s_0": {"metals": float("nan")}}})


def test_the_mine_is_simulated_with_the_least_ore_and_a_mission_without_one_fails(monkeypatch):
    assert judge(monkeypatch)
    seen = []
    monkeypatch.setattr(A, "mine_check", lambda spec, ore, *a: seen.append(ore) or (True, ""))
    run = lambda spec: A.verdict("x", {"expeditions": [spec]}, STATE, {"ast_s_0": {}}, {"metals": 1.0, "regolith": 1.0}, None, lambda: (True, ""))[0]
    assert "tests" in run(SPEC) and seen == [{"metals": 5e4, "regolith": 0.0}]
    for bad in ({}, {"metals": 0}, {"metals": float("nan")}):
        assert "tests" not in run(dict(SPEC, mine={"least_ore_t": bad}))


def test_the_flight_that_was_lost_today_would_not_have_passed():
    assert A.hydrogen(29.35, 5.80, 2900.0, 0.2) < 0.5                            # ast-mine-3: dry in flight
    assert A.hydrogen(29.35, 5.27, 1500.0, 0.35) >= A.LH2_T


def test_a_question_nobody_has_accepted_fails():
    known, new = {"longest night, ticks": {"open": "?"}}, {"something else": {"open": "?"}}
    real = evidence.BOOK
    try:
        evidence.BOOK = dict(real, missions={"e": known}, site_fields=[])
        assert A.guess_check(SPEC, {})[0] is False                               # a site never read
        evidence.BOOK = dict(real, missions={"e": known}, site_fields=["id"])
        assert A.guess_check(SPEC, {"id": 1})[0] is True
        evidence.BOOK = dict(real, missions={"e": {**known, **new}}, site_fields=["id"])
        assert A.guess_check(SPEC, {"id": 1})[0] is False
    finally:
        evidence.BOOK = real


def test_the_state_of_the_hull_reaches_the_simulated_mine():
    """It once went to another copy of the module, and every hull looked alike."""
    from tools import native_ore as N
    kept = N.M.SCRAP, N.CARGO, N.P.MAX_SITE
    ore, grades = {"metals": 5e5, "pgms": 5e5, "rare_earths": 5e5, "regolith": 5e5, "silicon": 5e5}, {"metals": 1.36, "pgms": 1.10, "rare_earths": 1.42, "regolith": 1.74, "silicon": 1.81}
    try:
        poor, good = (A._mine((ore, grades, {"avionics": 4.7, "silicon": 3.3}, h, A.START[1], {"dark_ticks": 28}))[0] for h in (0.62, 0.95))
    finally:
        N.M.SCRAP, N.CARGO, N.P.MAX_SITE = kept
    assert poor < 10 and good >= A.START[0]
