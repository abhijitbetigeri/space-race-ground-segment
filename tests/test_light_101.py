"""methane-101: one later methane ship within 20 tankers, one of them spare, and $18.5M."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book

SHIP = fuel.METHANE_970


class World(T.World):
    """As watched on six ships: the oxygen keeps on the way, the methane fades. The yard asks for more parts than for the smaller ship."""
    bom, fade = {"structural_parts": 36.9, "avionics": 1.0}, 0.00075

    def advance(self, n=1):
        for _ in range(n):
            kept = {i: a["fuel_lox_t"] / (1 - self.fade) for i, a in self.asm.items() if self._own(a["label"]) and a["in_transit"]}
            for i, q in kept.items():
                self.asm[i]["fuel_lox_t"] = q
            super().advance()


SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ["methane-101"]}
WINDOWS = {"methane-101": [[174560, 174640]]}
GRANT = {"ships": 1, "tankers": 20, "max_usd": 18_500_000, "share_supply": False, "kits": ["mn_seed_v3"]}
STOCK = {"avionics": 77.09, "structural_parts": 2919.69, "silicon": 1.3}      # tonnes at leo_freeflyer, live, tick 159,627
FEW = {}
HOT = {"methane-40": 365}         # 364.83 K by a formula good to 2 K: no real margin, said in its evidence
ALL = pytest.mark.parametrize("name", list(SPECS))
EVERY = [(n, w) for n, ws in WINDOWS.items() if n in SPECS for w in ws]


def world(tmp_path, monkeypatch, start, spec, first=None, granted=True, accepted=True, before={"sent": 174_200}):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", SHIP)
    monkeypatch.setattr(evidence, "BOOK", book(accepted, spec))
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[copy.deepcopy(spec)], approved_missions={spec["name"]: GRANT} if granted else {}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    real = c.expedition._one
    monkeypatch.setattr(c.expedition, "_one", lambda v, e: real(v, e) if e["name"] == spec["name"] else None)
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, **(first or {"sent": 159_060, "down": 159_859, "done": True})}])
    if before:
        led.set("expeditions", led.get("expeditions") + [{"id": "f-104", "name": "methane-104", "rocket": "gone", "label": "mx-104", "kits": [], "since": 174_100, "tries": {}, **before}])
    led.set("stand_tries", {})
    w.dodging = 0.0405                          # nine stations: where a hundred burn the stored methane this way is refused (test_burnt_methane.py)
    c.cfg["propellant_per_station_tick"], c.cfg["parts_per_station_tick"] = 0.0405, 0.36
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
        assert 0.88 * there[ore] < q < 0.91 * there[ore] and f"of {ore} are left" in evidence.ready(spec, dict(node, ore_left_t=dict(there, **{ore: q - 1.0})), book(True, spec))[1]


@ALL
def test_the_windows_are_these_and_every_flight_lands_when_things_go_worse(name):
    """Counted from the rocket equation: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    spec = SPECS[name]
    load, days = depot.payload(spec), set()
    for a, b in WINDOWS[name]:
        seen = good(spec, max(a - 100, spec["not_before_tick"]), b + 100)
        days = {t for _, t, _ in seen}
        assert a - 10 <= min(days) and max(days) <= b + 10 and len(days) >= FEW.get(name, 3), (name, sorted(days))
        for dv, t, h in seen:
            q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
            burnt = (SHIP.dry + load + q) * -math.expm1(-1.013 * dv / SHIP.ve)
            lox, thin = 0.774 * q - 0.78 * burnt, (0.226 * q - 0.22 * burnt) * (1 - 0.0014) ** routes.arrival(0, h)
            assert lox >= 3.5 and thin >= 0.99 and q <= 0.95 * SHIP.tank


@pytest.mark.parametrize("name,window", EVERY)
@pytest.mark.parametrize("ahead,pace", [(330, 3), (200, 3)])
def test_it_lands_within_its_tankers(tmp_path, monkeypatch, name, window, ahead, pace):
    spec = SPECS[name]
    w, c, led = world(tmp_path, monkeypatch, window[0] - ahead, spec)
    w.pace = pace
    while w.tick < window[1] + 1_900 and not w.landings:
        run(c, 5)
    used = spent(led, name)
    print(name, window, ahead, pace, w.landings, used)
    assert [x["body"] for x in w.landings] == [spec["dest"]] and w.landings[0]["burns_t"] >= 4.5 and any(a - 10 <= w.landings[0]["sent"] <= b + 10 for a, b in WINDOWS[name])       # a later window with a cheaper flight is as good
    assert used["ships"] == 1 and used["tankers"] <= 20 and used["usd"] <= 18_500_000


@ALL
@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(first={"sent": 159_060, "lost": True, "done": True})], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(tmp_path, monkeypatch, name, change):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 270, SPECS[name], **change)
    run(c, 60)
    assert not entry(led, name) and not led.get("mission_spend")


@ALL
def test_a_landing_that_fails_on_the_stand_buys_nothing(tmp_path, monkeypatch, name):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 270, SPECS[name])
    w.answer = "crash"
    run(c, 60)
    assert w.asked and not entry(led, name) and not spent(led, name)["ships"]


@ALL
def test_ore_that_others_took_after_the_purchase_stops_it(tmp_path, monkeypatch, name):
    a, b = WINDOWS[name][0]
    w, c, led = world(tmp_path, monkeypatch, a - 270, SPECS[name])
    while not spent(led, name)["ships"]:
        run(c, 1)
        assert w.tick < b
    x = w.asteroids[SPECS[name]["dest"]]
    w.asteroids[SPECS[name]["dest"]] = dict(x, commodity_reserves_t=dict(x["commodity_reserves_t"], metals=1000.0))
    while w.tick < b + 100:
        run(c, 5)
    assert not w.landings and not entry(led, name).get("sent")


@ALL
@pytest.mark.parametrize("before", [None, {}, {"sent": 174_380, "lost": True, "done": True}, {"worn": True, "done": True}], ids=["not bought", "still in orbit", "lost", "given up"])
def test_it_is_not_bought_before_the_first_ship_of_its_kind_is_on_its_way(tmp_path, monkeypatch, name, before):
    """No ship of 970 t has flown to an asteroid yet: methane-104 goes first, and this one must not follow a failure."""
    assert SPECS[name]["beside"]["left"] == "methane-104"
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 270, SPECS[name], before=before)
    run(c, 60)
    assert not entry(led, name) and not spent(led, name)["ships"]
