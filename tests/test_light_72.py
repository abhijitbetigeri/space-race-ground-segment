"""Later methane ships, each within nine tankers, one of them spare, and $8.5M."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book

SHIP = fuel.METHANE_1290


class World(T.World):
    """As watched on six ships: the oxygen keeps on the way, the methane fades. The yard asks for more parts than for the smaller ship."""
    bom, fade = {"structural_parts": 48.4, "avionics": 1.0}, 0.00075

    def advance(self, n=1):
        for _ in range(n):
            kept = {i: a["fuel_lox_t"] / (1 - self.fade) for i, a in self.asm.items() if self._own(a["label"]) and a["in_transit"]}
            for i, q in kept.items():
                self.asm[i]["fuel_lox_t"] = q
            super().advance()


SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in ["methane-72"]}
SPECS = {n: {**s, **s["either"]["leo_return"], "from": "leo_return", "either": {"leo_return": s["either"]["leo_return"]}} if s.get("either") else s for n, s in SPECS.items()}       # the other orbit: test_start_node.py
WINDOWS = {"methane-72": [(165910, 165950)]}
GRANT = {"ships": 1, "tankers": 27, "max_usd": 25_000_000, "share_supply": False, "kits": ["mn_seed_v3"]}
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
    w.inv["leo_return"] = {"structural_parts": 681.0, "avionics": 6.74, "lox": 20.0, "silicon": 0.0, "metals": 12_583.0}        # as read live at tick 164,520
    w.dodging = 0.0405                          # nine stations, one yard stands for them here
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
            assert lox >= 3.5 and thin >= 0.99 and q <= SHIP.room * SHIP.tank


@pytest.mark.parametrize("name,window", EVERY)
@pytest.mark.parametrize("ahead,pace", [(1200, 1), (1200, 3), (800, 3)])
def test_it_lands_within_twenty_seven_tankers(tmp_path, monkeypatch, name, window, ahead, pace):
    spec = SPECS[name]
    w, c, led = world(tmp_path, monkeypatch, window[0] - ahead, spec)
    w.pace = pace
    while w.tick < window[1] + 1_900 and not w.landings:
        run(c, 5)
    used = spent(led, name)
    print(name, window, ahead, pace, w.landings, used)
    assert [x["body"] for x in w.landings] == [spec["dest"]] and w.landings[0]["burns_t"] >= 4.5 and any(a - 10 <= w.landings[0]["sent"] <= b + 10 for a, b in WINDOWS[name])       # a later window with a cheaper flight is as good
    assert used["ships"] == 1 and used["tankers"] <= 27 and used["usd"] <= 25_000_000


@ALL
@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(first={"sent": 159_060, "lost": True, "done": True})], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(tmp_path, monkeypatch, name, change):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 600, SPECS[name], **change)
    run(c, 60)
    assert not entry(led, name) and not led.get("mission_spend")


@ALL
def test_a_landing_that_fails_on_the_stand_buys_nothing(tmp_path, monkeypatch, name):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 600, SPECS[name])
    w.answer = "crash"
    run(c, 60)
    assert w.asked and not entry(led, name) and not spent(led, name)["ships"]


@ALL
def test_ore_that_others_took_after_the_purchase_stops_it(tmp_path, monkeypatch, name):
    a, b = WINDOWS[name][0]
    w, c, led = world(tmp_path, monkeypatch, a - 600, SPECS[name])
    while not spent(led, name)["ships"]:
        run(c, 1)
        assert w.tick < b
    x = w.asteroids[SPECS[name]["dest"]]
    w.asteroids[SPECS[name]["dest"]] = dict(x, commodity_reserves_t=dict(x["commodity_reserves_t"], metals=1000.0))
    while w.tick < b + 100:
        run(c, 5)
    assert not w.landings and not entry(led, name).get("sent")


@pytest.mark.parametrize("tank", ["650.0t", None])
def test_no_fuel_is_bought_unless_the_server_names_both_tanks(tmp_path, monkeypatch, tank):
    name = next(iter(SPECS))
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 600, SPECS[name])
    ask = w._solar

    def solar(r, a):
        out, why = ask(r, a)
        return out, why and why.replace("exceeding active tank capacity 1290.0t", f"exceeding active tank capacity {tank}" if tank else "more than it holds")
    monkeypatch.setattr(w, "_solar", solar)
    run(c, 120)
    e = entry(led, name)
    assert e["quote"]["tank_t"] == (650.0 if tank else None) and e["quote"]["ve_km_s"], e
    assert spent(led, name)["ships"] == 1 and not spent(led, name)["tankers"] and not w.landings


@pytest.mark.parametrize("cloud", [None, 60])
def test_the_ship_stands_there_only_while_it_is_filled(tmp_path, monkeypatch, cloud):
    """Fuel first, ship last: four ships that waited with their fuel were lost in one cloud (tick 164,411). And none is built while the node is shut."""
    name = next(iter(SPECS)); a, b = WINDOWS[name][0]
    w, c, led = world(tmp_path, monkeypatch, a - 1200, SPECS[name])
    w.pace, stood, shut = 3, [], []
    label = SPECS[name]["vessel"]["label"]
    while w.tick < b + 20 and not entry(led, name).get("sent"):
        if cloud:                               # 12 t for a while, twice: over the gate of 5 t, under what makes the stations pack
            w.debris["leo_return"] = 12.0 if a - 900 < w.tick < a - 900 + cloud or a - 400 < w.tick < a - 400 + cloud else 0.0
        before = w._find(label) is not None, spent(led, name)["tankers"]
        run(c, 1)
        stands = w._find(label) is not None
        if stands:
            stood.append(w.tick)
        if w.debris["leo_return"] and a - 900 + 5 < w.tick:
            shut.append((not before[0] and stands, spent(led, name)["tankers"] - before[1]))
    e = entry(led, name)
    late = [t for t in stood if t > a - 300]
    print(name, "sent", e.get("sent"), "stood", len(stood) and (stood[0], stood[-1]), "last stand from", late[:1], spent(led, name))
    assert e.get("sent") and a - 10 <= e["sent"] <= b + 10 and late[0] >= e["sent"] - depot.STAND - 5
    assert not any(built for built, _ in shut)                      # tankers may come: a yard stands there, and their load is taken over within a few ticks
    assert len([t for t in stood if t <= a - 300]) <= 60            # for its price
