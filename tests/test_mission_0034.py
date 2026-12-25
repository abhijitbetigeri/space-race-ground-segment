"""ast-mine-5 to ast_s_0034: held without an approval; with one bought, fuelled and landed in the world as measured."""
import copy
from types import SimpleNamespace

import pytest

from company import depot, evidence, fuel, routes
from tests.measured_world import DRY_T, KNOWN, LOSS, burnable, paid, service
from tests.test_company import CFG as LIVE, run

NAME, BODY = "ast-mine-5", "ast_s_0034"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)
GRANT = {"ships": 1, "tankers": 6, "max_usd": 5_500_000, "share_supply": True, "kits": ["mn_seed_v3"]}
GUESSES = {
    "longest night, ticks", "how the yield of a drill follows the ore grade", "units one fabricator may build per tick on the surface",
    "charging of a surface battery at a given sunlight", "score of a unit built on the surface", "heat loss of an assembly of many units",
    "wear and cooling of the ship in months of flight", "machines on a body without gravity", "orders across the solar system",
    "hydrogen that boils off per tick on the way", "ore that is still there", "hull left at the landing", "wear of machines at the warmest",
    "the world after tick 151,200"}


def book(accepted):
    """The evidence with every guess accepted for this mission, or none, whatever the file says today."""
    out = copy.deepcopy(evidence.BOOK)
    for f in out["missions"][SPEC["evidence"]].values():
        if f and "open" in f:
            f["accepted_by"] = f.get("accepted_by") or "a person"
            f["accepted_for"] = [n for n in f.get("accepted_for", ()) if n != NAME] + [NAME] * accepted
    return out


def cfg(granted=True, **k):
    grants = {n: g for n, g in LIVE["approved_missions"].items() if n != NAME}
    return dict(LIVE, expeditions=[dict(SPEC, **k)], approved_missions=dict(grants, **({NAME: GRANT} if granted else {})))


def test_every_guess_is_named_and_each_one_holds_the_ship():
    ok, why = evidence.ready(SPEC, KNOWN[BODY], book(False))
    assert not ok and "rosier" not in why and why.count("(guessed)") == len(GUESSES) and all(f"{g} (guessed)" in why for g in GUESSES)
    all_taken = book(True)
    assert evidence.ready(SPEC, KNOWN[BODY], all_taken) == (True, "")
    for ore, least in SPEC["mine"]["least_ore_t"].items():
        there = KNOWN[BODY]["ore_left_t"]
        assert least < 0.85 * there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(KNOWN[BODY], ore_left_t=dict(there, **{ore: least - 1.0})), all_taken)[1]


@pytest.mark.parametrize("granted,accepted", [(False, False), (False, True), (True, False)])
def test_without_the_money_or_the_guesses_no_ship_is_bought(tmp_path, monkeypatch, granted, accepted):
    monkeypatch.setattr(evidence, "BOOK", book(accepted))
    w, c, led = service(tmp_path, SPEC["not_before_tick"] - 125, cfg(granted))
    run(c, 60)
    assert not led.get("expeditions") and not led.get("mission_spend")
    assert not [a for x in w.keys.values() for a in x if a.get("label") == SPEC["labels"]["mn_seed_v3"]]


def test_every_flight_the_service_may_choose_lands_with_fuel_to_burn():
    """The planner counts 31.2 t of stage and 0.40% of loss; here it is 27.35 t, the charge of the server and 0.57%."""
    load, seen = depot.payload(SPEC), []
    for dv, t, h in routes.flights(KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], SPEC["not_before_tick"] + SPEC["look_ticks"]):
        if routes.lands(SPEC, load, h) and routes.fits(SPEC, load, dv):
            need = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
            _, lh2, lox = paid(0.857 * need, 0.143 * need, DRY_T + load, dv)
            seen.append((burnable(lh2, lox, routes.arrival(0, h)), t, routes.arrival(0, h)))
    assert min(seen)[0] > 2.0 and max(n for _, _, n in seen) <= 348             # at most 348 ticks: a hull of 0.82 or better
    assert {t for _, t, _ in seen} >= set(range(155_990, 156_040, 10))


def test_the_server_charges_the_oxygen_nobody_can_burn():
    """ast-mine-2 at tick 145,560: 173.2 t paid, 16.7 t kept, of which 0.88 t was hydrogen."""
    cruise, lh2, _ = paid(164.24, 25.66, DRY_T + 23.35, 5.785)
    assert cruise == pytest.approx(173.2, abs=0.3) and lh2 == pytest.approx(0.88, abs=0.06)


def test_the_ship_is_bought_130_ticks_before_its_first_window_and_only_while_a_planned_flight_keeps_its_hydrogen():
    near = lambda t: depot.window_near(SimpleNamespace(nodes=KNOWN, tick=t, cfg={}), SPEC, ())
    seen = [t for t in range(155_000, 156_400, 5) if near(t)]
    assert seen[0] == 155_865 and 155_960 <= seen[-1] <= 155_970 and len(seen) == (seen[-1] - seen[0]) // 5 + 1


@pytest.mark.parametrize("start,loss,kind,at", [
    (155_840, LOSS, None, 0), (155_840, 0.0022, None, 0), (155_840, 0.0070, None, 0), (155_900, LOSS, None, 0), (155_950, LOSS, None, 0),
    (155_840, LOSS, "lose_receipts", 30), (155_840, LOSS, "cut_after_send", 60), (155_840, LOSS, "cut_before_send", 90)])
def test_with_both_it_flies_and_lands_within_what_was_approved(tmp_path, monkeypatch, start, loss, kind, at):
    monkeypatch.setattr(evidence, "BOOK", book(True))
    w, c, led = service(tmp_path, start, cfg(), loss)
    run(c, at)
    if kind:
        setattr(w, kind, 2)
    for _ in range(14):
        run(c, 60)
        e = (led.get("expeditions") or [{}])[0]
        if e.get("done"):
            break
    used = led.get("mission_spend")[NAME]
    print(w.landings, used)
    assert e.get("done") and not e.get("lost") and [x["body"] for x in w.landings] == [BODY], (e, w.landings, used)
    assert w.landings[0]["burn_t"] * 0.143 >= 1.0 and 155_990 <= w.landings[0]["sent"] <= 156_210 and w.landings[0]["down"] - w.landings[0]["sent"] <= 350
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"]
    assert any(a["label"] == SPEC["labels"]["mn_seed_v3"] and a["node_id"] == f"site:{BODY}:0.0:0.0" for a in w.asm.values())


@pytest.mark.parametrize("start,ships", [(155_950, 1), (156_000, 0), (156_080, 0)])
def test_too_late_no_ship_leaves_with_too_little_and_none_is_bought(tmp_path, monkeypatch, start, ships):
    monkeypatch.setattr(evidence, "BOOK", book(True))
    w, c, led = service(tmp_path, start, cfg(), LOSS)
    run(c, 400)
    used = (led.get("mission_spend") or {}).get(NAME) or {"ships": 0, "usd": 0}
    assert used["ships"] == ships and used["usd"] <= GRANT["max_usd"] and not any(e.get("lost") for e in led.get("expeditions") or [])
    assert all(x["burn_t"] * 0.143 >= 0.9 for x in w.landings)


@pytest.mark.parametrize("health", [0.62, 0.70, 0.78, 0.86, 0.95])
def test_the_mine_starts_on_a_worn_hull(monkeypatch, health):
    """A hull taken apart gives 36.3 t of metals and 24.3 t of parts times its health; the 6 t of parts aboard make up for a poor one."""
    from tools import mine as M, native_ore as N
    monkeypatch.setattr(M, "SCRAP", {"metals": 36.3 * health, "structural_parts": 24.3 * health})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    grades = {"metals": 1.36, "pgms": 1.10, "rare_earths": 1.42, "regolith": 1.74, "silicon": 1.81}            # the scan at tick 143,726
    out, _ = N.run(KNOWN[BODY]["ore_left_t"], grades, 0.8, ticks=220, units=200, switch=8000, nozzles=True, dark=28, stop=lambda i, o: o[-1][0] >= 300)
    assert out[-1][0] >= 300, (health, out[-1])


def test_the_draft_grant_is_the_one_every_flight_above_was_tested_with():
    assert LIVE["approved_missions"][NAME] == GRANT
