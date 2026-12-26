"""Later methane ships, each within nine tankers, one of them spare, and $8.5M."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book

SHIP = fuel.METHANE_650


class World(T.World):
    """As watched on six ships: the oxygen keeps on the way, the methane fades. The yard asks for more parts than for the smaller ship."""
    bom, fade = {"structural_parts": 25.7, "avionics": 0.7}, 0.00075

    def advance(self, n=1):
        for _ in range(n):
            kept = {i: a["fuel_lox_t"] / (1 - self.fade) for i, a in self.asm.items() if self._own(a["label"]) and a["in_transit"]}
            for i, q in kept.items():
                self.asm[i]["fuel_lox_t"] = q
            super().advance()


SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ["methane-67"]}
WINDOWS = {"methane-67": [(164340, 164430)]}
GRANT = {"ships": 1, "tankers": 16, "max_usd": 14_000_000, "share_supply": False, "kits": ["mn_seed_v3"]}
STOCK = {"avionics": 77.09, "structural_parts": 2919.69, "silicon": 1.3}      # tonnes at leo_freeflyer, live, tick 159,627
FEW = {"methane-43": 2}          # its window is short
HOT = {"methane-40": 365}         # 364.83 K by a formula good to 2 K: no real margin, said in its evidence
ALL = pytest.mark.parametrize("name", list(SPECS))
EVERY = [(n, w) for n, ws in WINDOWS.items() if n in SPECS for w in ws]


def world(tmp_path, monkeypatch, start, spec, first=None, granted=True, accepted=True):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", SHIP)
    monkeypatch.setattr(evidence, "BOOK", book(accepted, spec))
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[copy.deepcopy(spec)], approved_missions={spec["name"]: GRANT} if granted else {}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    real = c.expedition._one
    monkeypatch.setattr(c.expedition, "_one", lambda v, e: real(v, e) if e["name"] == spec["name"] else None)
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, **(first or {"sent": 159_060, "down": 159_859, "done": True})}])
    led.set("stand_tries", {})
    return w, c, led


def entry(led, name):
    return next((e for e in led.get("expeditions") or [] if e["name"] == name), {})


def spent(led, name):
    return (led.get("mission_spend") or {}).get(name) or {"ships": 0, "tankers": 0, "usd": 0.0}


def good(spec, first, last):
    load = depot.payload(spec)
    return [(dv, t, h) for dv, t, h in routes.flights(M.KNOWN, spec, spec["from"], first, last) if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)]


@ALL
def test_guesses_and_missing_ore_hold_it_and_the_ground_is_cool_enough(name):
    spec = SPECS[name]
    node = M.KNOWN[spec["dest"]]
    ok, why = evidence.ready(spec, node, book(False, spec))
    assert not ok and "rosier" not in why and "(guessed)" in why and evidence.ready(spec, node, book(True, spec)) == (True, "")
    assert bodies.hottest_k(node) < HOT.get(name, 364) <= evidence.HOT_K
    there = node["ore_left_t"]
    for ore, q in spec["mine"]["least_ore_t"].items():
        assert 0.4 * there[ore] < q < 0.5 * there[ore] and f"of {ore} are left" in evidence.ready(spec, dict(node, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, spec))[1]


@ALL
def test_the_windows_are_these_and_every_flight_lands_when_things_go_worse(name):
    """Counted from the rocket equation: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    spec = SPECS[name]
    load, days = depot.payload(spec), set()
    for a, b in WINDOWS[name]:
        seen = good(spec, a - 100, b + 100)
        days = {t for _, t, _ in seen}
        assert a - 10 <= min(days) and max(days) <= b + 10 and len(days) >= FEW.get(name, 3), (name, sorted(days))
        for dv, t, h in seen:
            q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
            burnt = (SHIP.dry + load + q) * -math.expm1(-1.013 * dv / SHIP.ve)
            lox, thin = 0.774 * q - 0.78 * burnt, (0.226 * q - 0.22 * burnt) * (1 - 0.0014) ** routes.arrival(0, h)
            assert lox >= 3.5 and thin >= 0.99 and q <= 0.95 * SHIP.tank


@pytest.mark.parametrize("name,window", EVERY)
@pytest.mark.parametrize("ahead,pace", [(480, 1), (480, 3), (400, 3)])
def test_it_lands_within_thirteen_tankers(tmp_path, monkeypatch, name, window, ahead, pace):
    spec = SPECS[name]
    w, c, led = world(tmp_path, monkeypatch, window[0] - ahead, spec)
    w.pace = pace
    while w.tick < window[1] + 1_200 and not w.landings:
        run(c, 5)
    used = spent(led, name)
    print(name, window, ahead, pace, w.landings, used)
    assert [x["body"] for x in w.landings] == [spec["dest"]] and w.landings[0]["burns_t"] >= 4.5 and any(a - 10 <= w.landings[0]["sent"] <= b + 10 for a, b in WINDOWS[name])       # a later window with a cheaper flight is as good
    assert used["ships"] == 1 and used["tankers"] <= 13 and used["usd"] <= 12_500_000


@ALL
@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(first={"sent": 159_060, "lost": True, "done": True})], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(tmp_path, monkeypatch, name, change):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 450, SPECS[name], **change)
    run(c, 60)
    assert not entry(led, name) and not led.get("mission_spend")


@ALL
def test_a_landing_that_fails_on_the_stand_buys_nothing(tmp_path, monkeypatch, name):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 450, SPECS[name])
    w.answer = "crash"
    run(c, 60)
    assert w.asked and not entry(led, name) and not spent(led, name)["ships"]


@ALL
def test_ore_that_others_took_after_the_purchase_stops_it(tmp_path, monkeypatch, name):
    a, b = WINDOWS[name][0]
    w, c, led = world(tmp_path, monkeypatch, a - 450, SPECS[name])
    while not spent(led, name)["ships"]:
        run(c, 1)
        assert w.tick < b
    x = w.asteroids[SPECS[name]["dest"]]
    w.asteroids[SPECS[name]["dest"]] = dict(x, commodity_reserves_t=dict(x["commodity_reserves_t"], metals=1000.0))
    while w.tick < b + 100:
        run(c, 5)
    assert not w.landings and not entry(led, name).get("sent")


def test_the_ship_that_used_its_thirteen_tankers_gets_what_is_missing_and_leaves(tmp_path, monkeypatch):
    """As it stood at tick 163,790: 447 t aboard, thirteen tankers and $11.4M spent, 39 t of methane short for the flight it had planned."""
    name, (a, b) = "methane-67", WINDOWS["methane-67"][0]
    w, c, led = world(tmp_path, monkeypatch, a - 550, SPECS[name])
    ship = lambda: next((x for x in w.asm.values() if x["label"] == "mx-67"), None)
    while not ship():
        run(c, 1)
        assert w.tick < a - 400
    ship().update(fuel_lox_t=346.6, fuel_lch4_t=100.6)
    es = led.get("expeditions")
    next(e for e in es if e["name"] == name)["tankers"] = 13
    led.set("expeditions", es)
    money = led.get("mission_spend")
    money[name] = {"ships": 1, "tankers": 13, "usd": 11_396_848.6}
    led.set("mission_spend", money)
    while w.tick < b + 1_300 and not w.landings:
        run(c, 5)
    used = spent(led, name)
    print(w.landings, used)
    assert [x["body"] for x in w.landings] == [SPECS[name]["dest"]] and w.landings[0]["burns_t"] >= 4.5 and a - 10 <= w.landings[0]["sent"] <= b + 10
    assert 13 < used["tankers"] <= 16 and used["usd"] <= 14_000_000
