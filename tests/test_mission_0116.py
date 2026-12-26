"""ast-mine-7 to ast_s_0116: held without a grant; with one it lands with more than a tonne of hydrogen, charged for everything aboard."""
import pytest

from company import depot, evidence, routes
from tests.measured_world import KNOWN, service
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import GRANT, as_measured, book, cfg

NAME, BODY = "ast-mine-7", "ast_s_0116"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)


def test_the_guesses_hold_the_ship_and_so_does_every_ore_the_mine_needs():
    there, taken = KNOWN[BODY]["ore_left_t"], book(True, SPEC)
    ok, why = evidence.ready(SPEC, KNOWN[BODY], book(False, SPEC))
    assert not ok and "rosier" not in why and why.count("(guessed)") == 14 and evidence.ready(SPEC, KNOWN[BODY], taken) == (True, "")
    least = SPEC["mine"]["least_ore_t"]
    assert set(least) == {"metals", "pgms", "rare_earths", "silicon", "regolith"}
    for ore, q in least.items():
        assert q <= 0.5 * there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(KNOWN[BODY], ore_left_t=dict(there, **{ore: q - 1.0})), taken)[1]


@pytest.mark.parametrize("granted,accepted", [(False, True), (True, False)])
def test_without_the_money_or_the_guesses_no_ship_is_bought(tmp_path, monkeypatch, granted, accepted):
    monkeypatch.setattr(evidence, "BOOK", book(accepted, SPEC))
    w, c, led = service(tmp_path, SPEC["not_before_tick"] - 125, cfg(granted, SPEC))
    run(c, 40)
    assert not led.get("expeditions") and not led.get("mission_spend")


def test_full_tanks_keep_a_tonne_on_every_departure_of_the_window():
    """31.5 t of hydrogen at the departure; the plan counts more delta-v than the server has charged, up to 1.5% over the published transfer."""
    load, first = depot.payload(SPEC), SPEC["not_before_tick"]
    assert SPEC["least_lh2_t"] == 1.0 and SPEC["route_margin"] * 1.01 > 1.015
    flights = [x for x in routes.flights(KNOWN, SPEC, SPEC["from"], first, first + 70) if routes.lands(SPEC, load, x[2]) and routes.fits(SPEC, load, x[0])]
    assert {t for dv, t, h in flights if routes.hydrogen_at_landing(SPEC, load, dv, h, 183.0, 31.5) >= 1.0} >= set(range(160_270, 160_340, 10))


@pytest.mark.parametrize("start,loss", [(160_130, 0.0050), (160_190, 0.0050), (160_190, 0.0043)])
def test_with_both_it_lands_with_a_tonne_of_hydrogen(tmp_path, monkeypatch, start, loss):
    monkeypatch.setattr(evidence, "BOOK", book(True, SPEC))
    w, c, led = service(tmp_path, start, cfg(True, SPEC), loss)
    as_measured(w)
    while w.tick < 160_700 and not w.landings:
        run(c, 5)
    used = led.get("mission_spend")[NAME]
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["lh2_down"] >= 1.0 and 160_270 <= w.landings[0]["sent"] <= 160_385
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"]


@pytest.mark.parametrize("health", [0.62, 0.78, 0.95])
def test_the_mine_starts_on_a_worn_hull_with_the_least_ore_alone(monkeypatch, health):
    from tools import native_ore as N
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * health, "structural_parts": 24.3 * health})                 # N.M: the simulator's own copy of tools.mine
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    grades = {"metals": 1.08, "pgms": 0.88, "rare_earths": 1.13, "regolith": 1.39, "silicon": 1.44}
    out, _ = N.run({c: float(q) for c, q in SPEC["mine"]["least_ore_t"].items()}, grades, 0.8, ticks=220, units=200, switch=8000, nozzles=True, dark=28, stop=lambda i, o: o[-1][0] >= 300)
    assert out[-1][0] >= 300, (health, out[-1])
