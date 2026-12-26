"""ast-mine-8 to ast_m_0051, which has neither regolith nor silicon: how it flies, and how the mine opens with the nozzle recipe alone."""
import json

import pytest

from company import depot, evidence, mine as P, routes
from tests.measured_world import HERE, KNOWN, service
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import GRANT, as_measured, book, cfg
from tools import native_ore as N

NAME, BODY = "ast-mine-8", "ast_m_0051"
SPEC = json.loads((HERE / "ast-mine-8.json").read_text())
GRADES = {"metals": 2.43, "pgms": 2.59, "rare_earths": 1.99, "regolith": 0.81}
TANKER = 28                 # ticks from one tanker's launch to the next one's, at least: read on 24 December


def test_the_guesses_hold_the_ship_and_so_does_every_ore_the_mine_needs():
    there, taken = KNOWN[BODY]["ore_left_t"], book(True, SPEC)
    ok, why = evidence.ready(SPEC, KNOWN[BODY], book(False, SPEC))
    assert not ok and "rosier" not in why and why.count("(guessed)") == 14 and evidence.ready(SPEC, KNOWN[BODY], taken) == (True, "")
    assert there["regolith"] == 0.0 and not there.get("silicon") and set(SPEC["mine"]["least_ore_t"]) == {"metals", "pgms", "rare_earths"}
    for ore, q in SPEC["mine"]["least_ore_t"].items():
        assert q <= 0.5 * there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(KNOWN[BODY], ore_left_t=dict(there, **{ore: q - 1.0})), taken)[1]


@pytest.mark.parametrize("granted,accepted", [(False, True), (True, False)])
def test_without_the_money_or_the_guesses_no_ship_is_bought(tmp_path, monkeypatch, granted, accepted):
    monkeypatch.setattr(evidence, "BOOK", book(accepted, SPEC))
    w, c, led = service(tmp_path, 158_985, cfg(granted, SPEC))
    run(c, 40)
    assert not led.get("expeditions") and not led.get("mission_spend")


def test_every_flight_that_is_looked_at_keeps_a_tonne_of_hydrogen():
    load, first = depot.payload(SPEC), SPEC["not_before_tick"]
    good = {t for dv, t, h in routes.flights(KNOWN, SPEC, SPEC["from"], first, first + 400) if routes.lands(SPEC, load, h) and routes.fits(SPEC, load, dv) and routes.keeps(SPEC, load, dv, h)}
    assert SPEC["least_lh2_t"] == 1.0 and good >= set(range(159_190, 159_260, 10))


def flown(tmp_path, monkeypatch, start, lox, loss):
    monkeypatch.setattr(evidence, "BOOK", book(True, SPEC))
    w, c, led = service(tmp_path, start, cfg(True, SPEC), loss)
    as_measured(w)
    w.inv["leo_freeflyer"]["lox"] = lox
    seen = set()
    while w.tick < 159_600 and not w.landings:
        run(c, 1)
        for k, r in w.asm.items():
            if "fuel_lox_t" in r and r.get("in_transit") and k not in seen and not str(r["node_id"]).startswith("site"):
                seen.add(k)
                r["eta"] = max(r["eta"], w.tick + TANKER - 8)        # the pad takes the other eight
    return w, led


@pytest.mark.parametrize("start,lox,loss", [(158_900, 10.0, 0.0057), (158_990, 10.0, 0.0057), (159_060, 60.0, 0.0057), (159_060, 120.0, 0.0057)])
def test_with_both_it_lands_with_a_tonne_of_hydrogen_on_slow_tankers(tmp_path, monkeypatch, start, lox, loss):
    w, led = flown(tmp_path, monkeypatch, start, lox, loss)
    used = led.get("mission_spend")[NAME]
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["lh2_down"] >= 1.0 and 159_130 <= w.landings[0]["sent"] <= 159_300
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"]


def test_too_late_for_the_oxygen_at_hand_it_is_not_even_bought(tmp_path, monkeypatch):
    """Tankers for another ship hold the pad until about tick 159,060. With 10 t of oxygen in the depot a ship bought then never left, for $2.1M."""
    w, led = flown(tmp_path, monkeypatch, 159_060, 10.0, 0.0050)
    assert not w.landings and not (led.get("mission_spend") or {}).get(NAME)


def grown(monkeypatch, health, more, ore=None, cargo=SPEC["cargo"], goal=300):
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * health, "structural_parts": 24.3 * health})
    monkeypatch.setattr(N, "CARGO", cargo)
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    out, srv = N.run({c: float(q) for c, q in (ore or SPEC["mine"]["least_ore_t"]).items()}, GRADES, 0.8, ticks=220, units=200, switch=8000, nozzles=True, dark=28, more=more, stop=lambda i, o: o[-1][0] >= goal)
    return out[-1][0], srv


@pytest.mark.parametrize("health", [0.62, 0.78, 0.95])
def test_the_mine_starts_on_a_worn_hull_with_the_least_ore_alone(monkeypatch, health):
    n, srv = grown(monkeypatch, health, {"nozzle_start": True})
    assert n >= 300 and {x.task for x in srv.cx.asms} <= {"metal", "ore", "rare", "pgm", "refine", "alloy", "parts"}      # nothing for ores that are not there


def test_without_the_setting_it_stalls(monkeypatch):
    assert SPEC["mine"]["nozzle_start"] is True and grown(monkeypatch, 0.78, {})[0] <= 5


def test_no_other_mine_opens_this_way():
    assert SPEC["mine"]["nozzle_start"] and {x["name"] for x in LIVE["expeditions"] if (x.get("mine") or {}).get("nozzle_start") is True} <= {"methane-4", "methane-5"}      # ast-mine-8 itself was cancelled: its body was dug out


def test_the_jobs_open_in_order_and_the_factory_waits_for_all_three_inputs():
    row = lambda i, label, task: {"id": i, "task": task, "a": {"label": label}, "units": 1, "health": 1.0}
    shop, drill, mem = row("f", "mn-parts-s-959", "parts"), row("d", "mn-metal-s-1", "metal"), {}
    assert P._nozzle_start([shop], {"silicon": 3.3, "metals": 20.0}, mem) == "metal" and shop["task"] == "parts"
    assert P._nozzle_start([shop, drill], {"silicon": 0.0, "metals": 20.0}, mem) == "refine" and drill["task"] in ("rare", "pgm") and shop["task"] == "parts"
    full = {"metals": 20.0, "pgms": 2.0, "refined_rare": 1.0, "rare_earths": 3.0}
    rig = row("r", "mn-refine-s-1", "refine")
    assert P._nozzle_start([shop, drill, rig], full, mem) == "rare" and shop["task"] == "alloy"
    rest = [shop, row("d", "mn-metal-s-1", "metal"), rig, row("e", "mn-rare-s-1", "rare"), row("p", "mn-pgm-s-1", "pgm")]
    assert P._nozzle_start(rest, {}, mem) is None and [x["task"] for x in rest] == ["alloy", "metal", "refine", "rare", "pgm"]
