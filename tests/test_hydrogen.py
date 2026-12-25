"""No ship leaves for an asteroid without the hydrogen its landing needs, and none goes without top-ups while it waits."""

import pytest

from company import depot, evidence, expedition, routes

SPEC = {"tof_hours": [800, 3000, 100], "land": True}


def test_the_forecast_agrees_with_the_ship_that_ran_dry():
    """ast-mine-3 left with 204.8 t of oxygen and 30.47 t of hydrogen for 5.80 km/s; 0.175 t of hydrogen was read soon after, none later."""
    assert routes.hydrogen_at_landing(SPEC, 29.35, 5.80, 1e-6, 204.8, 30.47) == pytest.approx(0.175, abs=0.1)
    assert routes.hydrogen_at_landing(SPEC, 29.35, 5.80, 2900, 204.8, 30.47) < 1.0


def test_surplus_oxygen_costs_hydrogen_and_other_missions_are_left_alone():
    left = lambda lox: routes.hydrogen_at_landing(SPEC, 29.35, 5.5, 1300, lox, 32.0)
    assert left(205.0) < left(190.0) - 0.5
    assert routes.hydrogen_at_landing({"land": True}, 29.35, 5.5, 1300, 190.0, 32.0) is None


def test_top_ups_go_on_longer_than_other_orders():
    assert expedition.TOP_UPS >= 60


@pytest.mark.parametrize("lacks,sent", [(0.0, True), (30.0, False)])
def test_a_ship_short_of_hydrogen_stays(tmp_path, monkeypatch, lacks, sent):
    from tests.test_mission_0034 import NAME, book, cfg, service
    monkeypatch.setattr(evidence, "BOOK", book(True))
    w, c, led = service(tmp_path, 155_850, cfg(True))
    real = routes.hydrogen_at_landing
    monkeypatch.setattr(routes, "hydrogen_at_landing", lambda s, p, dv, h, lox, lh2: real(s, p, dv, h, lox, lh2 - lacks))
    e = {}
    while w.tick < 156_100 and not e.get("sent"):
        c.cycle()
        e = next((e for e in led.get("expeditions") or [] if e["name"] == NAME), {})
    assert bool(e.get("sent")) is sent


def test_leftover_oxygen_is_not_pumped_into_a_ship_that_has_enough(monkeypatch):
    ship, stage = {"fuel_lox_t": 180.0, "fuel_lh2_t": 28.0}, {"assembly_id": "s", "fuel_lox_t": 20.0, "fuel_lh2_t": 3.0}
    V = type("V", (), {"asm": lambda self, i: ship})()
    row = {"rocket": "r", "reserve": {"lox": 0.0, "lh2": 1.0}}
    monkeypatch.setattr(depot, "waiting", lambda *a: [(row, SPEC)])
    assert "lox_tonnes" not in depot.leftover(V, None, "n", stage) and depot.leftover(V, None, "n", stage)["lh2_tonnes"] > 1.0
    monkeypatch.setattr(depot, "waiting", lambda *a: [(row, {})])
    assert depot.leftover(V, None, "n", stage)["lox_tonnes"] > 1.0


def test_every_mission_after_the_lost_one_has_the_limit():
    from tests.test_company import CFG
    new = [s for s in CFG["expeditions"] if s.get("tof_hours") and s.get("land") and s["name"] not in ("ast-mine-1", "ast-mine-2", "ast-mine-3", "ast-mine-4")]
    assert new and all(s.get("least_lh2_t", 0.0) >= 1.0 for s in new)


# ---- the rule is on unless a mission says otherwise, and the plan knows it
from types import SimpleNamespace

from company import fuel
from tests.test_company import CFG

NEW = next(s for s in CFG["expeditions"] if s["name"] == "ast-mine-5")
BARE = {k: x for k, x in NEW.items() if k != "least_lh2_t"}


def test_a_mission_that_forgets_the_rule_still_has_it():
    assert routes.least_lh2(BARE) == 1.0 and routes.least_lh2({"land": True}) == 0.0
    assert {s["name"] for s in CFG["expeditions"] if s.get("tof_hours") and routes.least_lh2(s) < 1.0} <= {f"ast-mine-{n}" for n in range(1, 5)}
    lost = {"fuel_lox_t": 204.8, "fuel_lh2_t": 30.47}                        # ast-mine-3 as it left
    assert "of hydrogen would be left" in routes.refused(BARE, 29.35, 5.80, 2900, lost)


@pytest.mark.parametrize("tank", ["fuel_lox_t", "fuel_lh2_t"])
@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), -1.0, "30", True])
def test_a_tank_that_was_not_read_holds_the_ship(tank, bad):
    full = {"fuel_lox_t": 187.0, "fuel_lh2_t": 33.9}
    assert routes.refused(BARE, 29.35, 4.8, 1400, full) == ""
    assert "could not be read" in routes.refused(BARE, 29.35, 4.8, 1400, dict(full, **{tank: bad}))


def test_every_flight_a_ship_is_bought_for_keeps_its_hydrogen():
    from tests.measured_world import DRY_T, KNOWN, burnable, paid
    load, seen = depot.payload(NEW), set()
    for tick in range(155_800, 156_300, 10):
        w = depot.window_near(SimpleNamespace(nodes=KNOWN, tick=tick, cfg={}), NEW, ())
        if w:
            q = fuel.departure_fuel(load, True, w[0], **routes.terms(NEW))
            _, lh2, lox = paid(0.857 * q, 0.143 * q, DRY_T + load, w[0])       # the stand-in server's sum
            assert 0.143 * burnable(lh2, lox, routes.arrival(0, w[2])) >= 1.0
            seen.add(w[1])
    assert seen
