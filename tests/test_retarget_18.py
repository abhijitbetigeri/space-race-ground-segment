"""methane-18 stands in orbit with 296.3 t, 68 t short of ast_c_0081 and with its seven tankers used (tick 160,308). It goes to ast_s_0169 on what it has, 6 t of parts lighter: with the full cargo 0.95 t of methane would be left at the landing, and 1 t is the rule."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_mission_methane34 as Two
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book
from tools import native_ore as N

SHIP, NAME, BODY = fuel.METHANE, "methane-18", "ast_s_0169"
SPEC = next(x for x in LIVE["expeditions"] if x["name"] == NAME)
NODE, TANKS = M.KNOWN[BODY], {"lox": 231.4, "lch4": 64.9}
UP = [dict(Two.FIRST, sent=159_060), dict(Two.FIRST, id="f-7", name="methane-7", label="mx-7", sent=159_780)]
WAITS = {"id": "f1225", "name": NAME, "rocket": "asm-18", "label": "mx-18", "kits": ["mn-parts-s-1018"], "since": 160_002, "tries": {}, "tankers": 7, "built": 160_004}


@pytest.fixture
def world(tmp_path, monkeypatch):
    def go(start, tanks=TANKS, up=UP, **k):
        monkeypatch.setitem(Two.SPECS, NAME, SPEC)
        w, c, led = Two.world(tmp_path, monkeypatch, start, SPEC, flown=[*up, WAITS], **k)
        w.asm["asm-18"] = dict(w._asm("asm-18", "mx-18", "leo_freeflyer", SHIP.blueprint), fuel_lox_t=tanks["lox"], fuel_lch4_t=tanks["lch4"])
        w.kits["kit-18"] = {"kit_id": "kit-18", "label": "mn-parts-s-1018", "node_id": "leo_freeflyer", "blueprint_id": next(i for i, b in w.bps.items() if b["name"] == "mn_seed_v3") if any(b["name"] == "mn_seed_v3" for b in w.bps.values()) else "mn_seed_v3"}
        for c_, q in SPEC["cargo"].items():
            w.inv["leo_freeflyer"][c_] = max(w.inv["leo_freeflyer"].get(c_, 0.0), q + 6.0)
        w.pace = 3
        return w, c, led
    return go


SHORT = {"lox": 200.0, "lch4": 55.0}            # read shortly before the departure: about 3 t would still burn at the landing, 4.5 t are needed


def tanks(tick, lost=0.0):
    """What is aboard at a tick: methane boils off from the reading at 160,308 on."""
    return {"fuel_lox_t": TANKS["lox"] * (1 - lost), "fuel_lch4_t": TANKS["lch4"] * (1 - lost) * math.exp(-SHIP.boil * (tick - 160_308))}


def ways(spec, lost=0.0):
    """Departures the service's own rules allow on the fuel aboard, with what still burns at the landing."""
    load, out = depot.payload(spec), {}
    for dv, t, h in routes.flights(M.KNOWN, spec, spec["from"], spec["not_before_tick"], 162_300):
        q = tanks(t, lost)
        if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and not routes.refused(spec, load, dv, h, q):
            out[t] = max(out.get(t, 0.0), routes.usable_at_landing(spec, load, dv, h, q["fuel_lox_t"], q["fuel_lch4_t"]))
    return out


def test_the_ground_is_cool_and_missing_ore_or_open_guesses_hold_it():
    assert 298 < bodies.hottest_k(NODE) < 302 < evidence.HOT_K
    assert not evidence.ready(SPEC, NODE, book(False, SPEC))[0] and evidence.ready(SPEC, NODE, book(True, SPEC)) == (True, "")
    there = NODE["ore_left_t"]
    for ore, q in SPEC["mine"]["least_ore_t"].items():
        assert 0.43 * there[ore] < q < 0.47 * there[ore] and f"of {ore} are left" in evidence.ready(SPEC, dict(NODE, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, SPEC))[1]


def test_the_lighter_cargo_is_what_leaves_a_tonne_of_methane_at_the_landing():
    now, worse, full = ways(SPEC), ways(SPEC, 0.005), ways(dict(SPEC, cargo=dict(SPEC["cargo"], structural_parts=33.4)))
    print(sorted(now.items()), sorted(worse), full)
    assert SPEC["max_tankers"] == 7 and SPEC["least_lh2_t"] == 1.0 and len(now) >= 7 and len(worse) >= 5 and not full
    assert 161_780 <= min(now) and max(now) <= 161_860 and max(now.values()) >= 5.5


@pytest.mark.parametrize("start", [160_700, 161_600, 161_770])
def test_it_leaves_and_lands_there_without_another_tanker_or_dollar(world, start):
    w, c, led = world(start, tanks={"lox": TANKS["lox"], "lch4": tanks(start)["fuel_lch4_t"]})
    before = copy.deepcopy(led.get("mission_spend"))
    while w.tick < 162_800 and not w.landings:
        run(c, 5)
    print(w.landings, Two.entry(led, NAME))
    assert [x["body"] for x in w.landings] == [BODY] and w.landings[0]["burns_t"] >= 4.5 and 161_780 <= w.landings[0]["sent"] <= 161_860
    assert Two.entry(led, NAME)["tankers"] == 7 and led.get("mission_spend") == before


@pytest.mark.parametrize("change", [dict(tanks=SHORT), dict(up=[dict(UP[0], lost=True, done=True)])], ids=["too little fuel", "a lost ship"])
def test_it_stays_with_too_little_fuel_or_after_a_loss(world, change):
    w, c, led = world(161_720, **change)
    if "tanks" in change:
        load, q = depot.payload(SPEC), {f"fuel_{c}_t": x for c, x in SHORT.items()}
        assert all(routes.refused(SPEC, load, dv, h, q) for dv, _, h in routes.flights(M.KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], 162_300))
    while w.tick < 161_950:
        run(c, 5)
    assert not w.landings and not Two.entry(led, NAME).get("sent") and "asm-18" in w.asm


@pytest.mark.parametrize("land", [162_580, 162_670])
@pytest.mark.parametrize("hull", [0.01, 0.6])
def test_the_mine_starts_with_the_least_ore_under_the_light_of_its_true_orbit(monkeypatch, land, hull):
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != BODY), NODE]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(BODY, 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
    more, grades = {k: SPEC["mine"][k] for k in ("sun", "preserve", "spare")}, {o: SPEC["mine"]["grades"].get(o, 0.0) for o in N.ORES}
    out, _ = N.run({o: float(SPEC["mine"]["least_ore_t"].get(o, 0.0)) for o in N.ORES}, grades, ticks=420, units=SPEC["mine"]["night_units"], switch=8000, nozzles=True, dark=28, look=3, orbit=light, more=more, stop=lambda i, o: o[-1][0] >= 300)
    N.A._FLUX.clear()
    assert out[-1][0] >= 300, out[-1]
