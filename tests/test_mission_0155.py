"""ast-mine-6 to ast_m_0155: held without an approval; with one it lands with more than a tonne of hydrogen, charged the dear way."""
import copy

import pytest

from company import depot, evidence, routes
from tests.measured_world import KNOWN, service
from tests.test_company import CFG as LIVE, run

NAME, BODY = "ast-mine-6", "ast_m_0155"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)
GRANT = {"ships": 1, "tankers": 6, "max_usd": 5_500_000, "share_supply": True, "kits": ["mn_seed_v3"]}


def book(accepted, spec=SPEC):
    """The evidence with every guess accepted for this mission, or none, whatever the file says today."""
    out = copy.deepcopy(evidence.BOOK)
    part = spec["evidence"]
    while part:
        for f in out["missions"][part].values():
            if f and "open" in f:
                f["accepted_by"] = f.get("accepted_by") or "a person"
                f["accepted_for"] = [n for n in f.get("accepted_for", ()) if n != spec["name"]] + [spec["name"]] * accepted
        part = out["based_on"].get(part)
    return out


def cfg(granted=True, spec=SPEC):
    grants = {n: g for n, g in LIVE["approved_missions"].items() if n != spec["name"]}
    return {k: x for k, x in dict(LIVE, expeditions=[spec], approved_missions=dict(grants, **({spec["name"]: GRANT} if granted else {}))).items() if k != "mandate"}


def as_measured(w, charge_over=None):
    """Up to 1.5% more delta-v than planned, oxygen that boils off too, and one of the two charges on record."""
    w.solar_factor, w.lox_loss, w.charge_over = 1.015, 0.0007, charge_over


def test_the_ore_it_cannot_do_without_is_named():
    assert set(SPEC["mine"]["least_ore_t"]) == {"metals", "pgms", "rare_earths", "regolith"}            # no silicon there: it comes from the regolith


def test_the_guesses_hold_the_ship_and_so_does_the_ore():
    ok, why = evidence.ready(SPEC, KNOWN[BODY], book(False))
    assert not ok and "rosier" not in why and why.count("(guessed)") == 14
    assert evidence.ready(SPEC, KNOWN[BODY], book(True)) == (True, "")
    there = KNOWN[BODY]["ore_left_t"]
    for ore, least in SPEC["mine"]["least_ore_t"].items():
        assert least < 0.5 * there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(KNOWN[BODY], ore_left_t=dict(there, **{ore: least - 1.0})), book(True))[1]


@pytest.mark.parametrize("granted,accepted", [(False, True), (True, False)])
def test_without_the_money_or_the_guesses_no_ship_is_bought(tmp_path, monkeypatch, granted, accepted):
    monkeypatch.setattr(evidence, "BOOK", book(accepted))
    w, c, led = service(tmp_path, SPEC["not_before_tick"] - 125, cfg(granted))
    run(c, 40)
    assert not led.get("expeditions") and not led.get("mission_spend")


def test_no_ship_leaves_with_less_than_a_tonne_for_the_landing():
    load = depot.payload(SPEC)
    assert SPEC["least_lh2_t"] == 1.0
    flights = [x for x in routes.flights(KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], SPEC["not_before_tick"] + 110) if routes.lands(SPEC, load, x[2]) and routes.fits(SPEC, load, x[0])]
    good = {t for dv, t, h in flights if routes.hydrogen_at_landing(SPEC, load, dv, h, 185.0, 31.0) >= 1.0}
    assert good >= set(range(157_380, 157_470, 10))
    dry = routes.hydrogen_at_landing(dict(SPEC), load, 5.80, 2900, 204.8, 30.35)                   # ast-mine-3 as it left
    assert dry == pytest.approx(0.0, abs=0.1)


@pytest.mark.parametrize("start,loss", [(157_240, 0.0050), (157_300, 0.0050), (157_330, 0.0043)])
def test_with_both_it_lands_with_a_tonne_of_hydrogen(tmp_path, monkeypatch, start, loss):
    monkeypatch.setattr(evidence, "BOOK", book(True))
    w, c, led = service(tmp_path, start, cfg(), loss)
    as_measured(w)
    while w.tick < 157_700 and not w.landings:
        run(c, 5)
    used = led.get("mission_spend")[NAME]
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["lh2_down"] >= 1.0 and 157_380 <= w.landings[0]["sent"] <= 157_480
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"]


@pytest.mark.parametrize("health", [0.62, 0.78, 0.95])
def test_the_mine_starts_on_a_worn_hull_with_the_least_ore_alone(monkeypatch, health):
    from tools import native_ore as N
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * health, "structural_parts": 24.3 * health})                 # N.M: the simulator's own copy of tools.mine
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    grades = {"metals": 2.33, "pgms": 2.49, "rare_earths": 1.92, "regolith": 0.78, "thorium_isotopes": 0.98}
    ore = {c: float(SPEC["mine"]["least_ore_t"].get(c, 0.0)) for c in grades}
    out, _ = N.run(ore, grades, 0.8, ticks=220, units=200, switch=8000, nozzles=True, dark=28, stop=lambda i, o: o[-1][0] >= 300)
    assert out[-1][0] >= 300, (health, out[-1])
