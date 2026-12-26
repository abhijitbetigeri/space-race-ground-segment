"""methane-9 to methane-16: eight later methane ships, each on at most eight tankers."""
import copy
import math

import pytest

from company import bodies, depot, evidence, fuel, routes
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import book

SHIP = fuel.METHANE
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in [f"methane-{i}" for i in (*range(10, 17), 24, 25)]}
WINDOWS = {"methane-10": [(165_310, 165_430)], "methane-11": [(163_550, 163_570), (165_550, 165_590), (167_560, 167_600)], "methane-12": [(161_720, 161_910)],
           "methane-14": [(161_960, 162_170), (162_520, 162_890)], "methane-13": [(163450, 163520), (164380, 164660), (164890, 165140)], "methane-16": [(165_240, 165_270), (167_290, 167_390)], "methane-24": [(162_020, 162_110)], "methane-25": [(161_430, 161_530)]}
GRANT = {"ships": 1, "tankers": 9, "max_usd": 8_500_000, "share_supply": False, "kits": ["mn_seed_v3"]}
STOCK = {"avionics": 77.09, "structural_parts": 2919.69, "silicon": 1.3}      # tonnes at leo_freeflyer, live, tick 159,627
ALL = pytest.mark.parametrize("name", list(SPECS))
EVERY = [(n, w) for n, ws in WINDOWS.items() if n in SPECS for w in ws]


def world(tmp_path, monkeypatch, start, spec, first=None, granted=True, accepted=True):
    monkeypatch.setattr(M, "MeasuredWorld", T.World)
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
    assert bodies.hottest_k(node) < 350 < evidence.HOT_K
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
        assert a - 10 <= min(days) and max(days) <= b + 10 and len(days) >= 3, (name, sorted(days))
        for dv, t, h in seen:
            q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
            after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / SHIP.ve) - SHIP.dry - load
            assert after * (1 - 0.0014) ** routes.arrival(0, h) >= 4.6 and q <= 0.9 * SHIP.tank


@pytest.mark.parametrize("name,window", EVERY)
@pytest.mark.parametrize("ahead,pace", [(300, 1), (300, 3), (230, 3)])
def test_it_lands_within_eight_tankers(tmp_path, monkeypatch, name, window, ahead, pace):
    spec = SPECS[name]
    w, c, led = world(tmp_path, monkeypatch, window[0] - ahead, spec)
    w.pace = pace
    while w.tick < window[1] + 1_200 and not w.landings:
        run(c, 5)
    used = spent(led, name)
    print(name, window, ahead, pace, w.landings, used)
    assert [x["body"] for x in w.landings] == [spec["dest"]] and w.landings[0]["burns_t"] >= 4.5 and any(a - 10 <= w.landings[0]["sent"] <= b + 10 for a, b in WINDOWS[name])       # a later window with a cheaper flight is as good
    assert used["ships"] == 1 and used["tankers"] <= 9 and used["usd"] <= 8_500_000


@ALL
@pytest.mark.parametrize("change", [dict(granted=False), dict(accepted=False), dict(first={"sent": 159_060, "lost": True, "done": True})], ids=["no money", "open guesses", "a lost ship"])
def test_nothing_is_bought_without_money_or_guesses_or_after_a_loss(tmp_path, monkeypatch, name, change):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 250, SPECS[name], **change)
    run(c, 60)
    assert not entry(led, name) and not led.get("mission_spend")


@ALL
def test_a_landing_that_fails_on_the_stand_buys_nothing(tmp_path, monkeypatch, name):
    w, c, led = world(tmp_path, monkeypatch, WINDOWS[name][0][0] - 250, SPECS[name])
    w.answer = "crash"
    run(c, 60)
    assert w.asked and not entry(led, name) and not spent(led, name)["ships"]


@ALL
def test_ore_that_others_took_after_the_purchase_stops_it(tmp_path, monkeypatch, name):
    a, b = WINDOWS[name][0]
    w, c, led = world(tmp_path, monkeypatch, a - 250, SPECS[name])
    while not spent(led, name)["ships"]:
        run(c, 1)
        assert w.tick < b
    x = w.asteroids[SPECS[name]["dest"]]
    w.asteroids[SPECS[name]["dest"]] = dict(x, commodity_reserves_t=dict(x["commodity_reserves_t"], metals=1000.0))
    while w.tick < b + 100:
        run(c, 5)
    assert not w.landings and not entry(led, name).get("sent")


WAVE = [n for n in ("methane-25", "methane-14", "methane-24") if n in SPECS]        # by departure


@pytest.mark.skipif(len(WAVE) < 2, reason="one ship alone has its own test")
@pytest.mark.parametrize("start,pace", [(161_060, 1), (161_060, 3), (161_160, 3)])
def test_the_wave_side_by_side_all_leave_and_land(tmp_path, monkeypatch, start, pace):
    """One yard, one depot, one row of pads: every ship gets its own tankers and cargo in time, and none takes another's."""
    monkeypatch.setattr(M, "MeasuredWorld", T.World)
    for n in WAVE:
        monkeypatch.setattr(evidence, "BOOK", book(True, SPECS[n]))
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[copy.deepcopy(SPECS[n]) for n in WAVE], approved_missions={n: GRANT for n in WAVE}, mandate=None, trials=None))
    w.pace = pace
    w.inv["leo_freeflyer"].update(avionics=STOCK["avionics"], structural_parts=STOCK["structural_parts"], silicon=STOCK["silicon"])         # as read live at tick 159,627
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    while w.tick < 163_900 and len(w.landings) < len(WAVE):
        run(c, 5)
    print(start, pace, [(x["body"], x["sent"], x["down"], x["burns_t"]) for x in w.landings], {n: spent(led, n) for n in WAVE})
    assert {x["body"] for x in w.landings} == {SPECS[n]["dest"] for n in WAVE} and len(w.landings) == len(WAVE) and min(x["burns_t"] for x in w.landings) >= 4.5
    for n in WAVE:
        used, there = spent(led, n), next(x for x in w.landings if x["body"] == SPECS[n]["dest"])
        assert used["ships"] == 1 and used["tankers"] <= 9 and used["usd"] <= 8_500_000 and any(a - 10 <= there["sent"] <= b + 10 for a, b in WINDOWS[n]), (n, used, there)


def test_labels_are_their_own():
    every = [v for x in LIVE["expeditions"] for v in [*(x.get("labels") or {}).values(), (x.get("vessel") or {}).get("label")] if v and x["name"].startswith("methane-")]
    assert len(every) == len(set(every)) and all(s["max_tankers"] == 9 and "after" not in s and s["beside"] == {"cleared": ["ast-mine-3"]} for s in SPECS.values())


def test_a_tanker_beyond_its_approval_holds_no_other_ship(tmp_path, monkeypatch):
    """Tick 161,579: methane-14 asked for a tanker its approval did not cover, again every round, and for 130 ticks no other ship got fuel."""
    monkeypatch.setattr(M, "MeasuredWorld", T.World)
    first, ninth = SPECS["methane-14"], next(x for x in LIVE["expeditions"] if x["name"] == "methane-9")
    other = dict(copy.deepcopy(first), name="methane-9", dest="ast_s_0040", body="ast_s_0040", vessel=ninth["vessel"], labels=ninth["labels"], tof_hours=[4300, 5400, 100], landing_share=0.18, max_dv_km_s=6.12, not_before_tick=161_880)
    monkeypatch.setattr(evidence, "ready", lambda *a, **k: (True, ""))
    w, c, led = M.service(tmp_path, 161_500, dict(LIVE, expeditions=[copy.deepcopy(first), other], approved_missions={"methane-14": dict(GRANT, tankers=2), "methane-9": GRANT}, mandate=None, trials=None))
    w.inv["leo_freeflyer"].update(avionics=STOCK["avionics"], structural_parts=STOCK["structural_parts"], silicon=STOCK["silicon"])
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    while w.tick < 161_960 and not entry(led, "methane-9").get("sent"):
        run(c, 5)
    assert spent(led, "methane-14")["tankers"] == 2 and not entry(led, "methane-14").get("sent") and 161_880 <= entry(led, "methane-9")["sent"] <= 161_930
