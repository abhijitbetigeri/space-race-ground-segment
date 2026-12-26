"""Lifts at the pace of the live service: several side by side, nothing sent twice, whatever is lost or restarted on the way."""
import copy

import pytest

from company import depot, evidence, fuel, planners
from company.ledger import Ledger
from company.service import Company
from tests import measured_world as M, test_methane as T, test_nuclear as N
from tests.test_company import CFG as LIVE, run
from tests.test_mission_0155 import as_measured, book, cfg

LIVE_PACE = 3
SLOW_PACE = 7               # a round with five to seven orders, each waiting a tick for its receipt, as measured on 24 December
BOOK = evidence.BOOK
GRANT = {"ships": 1, "tankers": 6, "max_usd": 5_500_000, "share_supply": True, "kits": ["mn_seed_v3"]}


def spec(name):
    return next(x for x in LIVE["expeditions"] if x["name"] == name)


def chemical(tmp_path, monkeypatch, name="ast-mine-7", early=140, pace=LIVE_PACE):
    s = spec(name)
    monkeypatch.setattr(evidence, "BOOK", book(True, s))
    w, c, led = M.service(tmp_path, s["not_before_tick"] - early, cfg(True, s), 0.0050)
    w.pace = pace
    return s, w, c, led


def fly(w, c, until):
    while w.tick < until and not w.landings:
        run(c, 1)


@pytest.mark.parametrize("name,early", [("ast-mine-7", 140), ("ast-mine-7", 150), ("ast-mine-6", 140)])
def test_a_ship_too_late_for_its_fuel_at_seven_ticks_a_round_is_kept_not_sent_short(tmp_path, monkeypatch, name, early):
    """Known limit: bought 140 ticks ahead it docks too late for its tankers at this pace, and may then miss its windows."""
    s, w, c, led = chemical(tmp_path, monkeypatch, name, early, SLOW_PACE)
    fly(w, c, s["not_before_tick"] + 300)
    used = led.get("mission_spend")[name]
    assert all(x["lh2_down"] >= 1.0 for x in w.landings) and used["ships"] == 1 and used["tankers"] <= 6 and used["usd"] <= 5_500_000


def launched(w, what):
    return sum(1 for ok, text in w.log if ok and text == what)


def lone_lift(tmp_path, monkeypatch, pace):
    """Ticks from the approval of one tanker to its end when nothing flies beside it."""
    monkeypatch.setattr(planners, "SLOTS", 1)
    s, w, c, led = chemical(tmp_path, monkeypatch, pace=pace)
    seen = {}
    while w.tick < s["not_before_tick"] + 20:
        run(c, 1)
        for f in c.flight.flights():
            if f.get("feeds") and not f["supply"]:
                seen.setdefault(f["name"], [f["approved_tick"], 0])[1] = w.tick
    return [b - a for a, b in seen.values()]


def test_the_stand_in_lifts_as_slowly_as_the_game_did(tmp_path, monkeypatch):
    took = lone_lift(tmp_path, monkeypatch, LIVE_PACE)
    assert took and all(24 <= t <= 36 for t in took), took


@pytest.mark.parametrize("pace", [2, LIVE_PACE])
def test_the_hydrogen_ship_is_filled_in_time_at_the_live_pace(tmp_path, monkeypatch, pace):
    w, c, led = N.world(tmp_path, monkeypatch, 157_620)
    w.pace = pace
    fly(w, c, 158_400)
    used = led.get("mission_spend")["nuclear-1"]
    assert w.landings and w.landings[0]["lh2"] >= 3.0 and w.landings[0]["sent"] <= 157_840, (w.landings, w.tick, used)
    assert used["ships"] == 1 and used["tankers"] <= 6 and used["usd"] <= N.GRANT["max_usd"]


def test_a_service_slower_than_live_keeps_the_ship_rather_than_send_it_short(tmp_path, monkeypatch):
    """At 36 ticks for a lone tanker six of them are not enough for the narrow window of ast_s_0060. Then nothing leaves."""
    w, c, led = N.world(tmp_path, monkeypatch, 157_620)
    w.pace = 4
    fly(w, c, 158_300)
    assert led.get("expeditions") and all(x["lh2"] >= 3.0 for x in w.landings) and led.get("mission_spend")["nuclear-1"]["tankers"] <= 6


@pytest.mark.parametrize("pace", [2, LIVE_PACE, 4, 5])
def test_the_present_ship_keeps_its_window_at_the_live_pace(tmp_path, monkeypatch, pace):
    s, w, c, led = chemical(tmp_path, monkeypatch, pace=pace)
    fly(w, c, 160_700)
    used = led.get("mission_spend")[s["name"]]
    assert w.landings and w.landings[0]["lh2_down"] >= 1.0 and used["ships"] == 1 and used["tankers"] <= 6 and used["usd"] <= 5_500_000


@pytest.mark.parametrize("kind,at", [("lose_receipts", 12), ("cut_after_send", 18), ("cut_before_send", 24), ("cut_after_send", 25), ("lose_receipts", 28)])
def test_a_lost_message_or_a_restart_never_pays_a_tanker_twice(tmp_path, monkeypatch, kind, at):
    w, c, led = N.world(tmp_path, monkeypatch, 157_620)
    w.pace, most = LIVE_PACE, 0
    for i in range(at + 3):
        if i == at:
            setattr(w, kind, 2)
        run(c, 1)
        most = max(most, len(c.flight.flights()))
    again = Company(w, Ledger(tmp_path / "l.db"), c.cfg, log=lambda *a, **k: None, dispatcher=c.d)
    again.expedition.sleep = lambda s: w.advance()
    while w.tick < 158_400 and not w.landings:
        run(again, 1)
        most = max(most, len(again.flight.flights()))
    built = [a["label"] for acts in w.keys.values() for a in acts if a["kind"] == "build_assembly" and str(a.get("label")).startswith("lift-")]
    e = led.get("expeditions")[0]
    assert most >= 2 and len(set(built)) == len(built), built
    assert w.landings and w.landings[0]["lh2"] >= 3.0 and e["tankers"] == led.get("mission_spend")["nuclear-1"]["tankers"] <= 6


@pytest.mark.parametrize("early", [142, 144, 146, 148])
def test_the_last_hydrogen_goes_aboard_although_the_plan_calls_the_ship_ready(tmp_path, monkeypatch, early):
    """0.6 t under the rule four ticks before the departure, with 2.3 t in the depot: the look after that came too late. What decides is
    a fresh reading of the tanks, not the order: counted from the order alone, two of these ships landed with 0.6 and 0.8 t."""
    s = spec("ast-mine-7")
    monkeypatch.setattr(evidence, "BOOK", book(True, s))
    w, c, led = M.service(tmp_path, s["not_before_tick"] - early, cfg(True, s))
    w.pace = 2
    fly(w, c, 160_700)
    assert w.landings and w.landings[0]["lh2_down"] >= 1.0 and w.landings[0]["sent"] <= 160_300


@pytest.mark.parametrize("ship,aboard,stock,most", [("heavy", {"lox": 190.0, "lh2": 31.0}, {"lh2": 2.0}, 1.9), ("heavy", {"lox": 100.0, "lh2": 18.0}, {"lh2": 9.0}, 0.1),
                                                    ("nuclear", {"lh2": 319.0}, {"lh2": 9.0}, 0.999), ("nuclear", {"lh2": 10.0}, {"lh2": 0.1}, 0.0)])
def test_the_last_hydrogen_stays_within_tank_and_mix(ship, aboard, stock, most):
    q = depot.last_drop(aboard, stock, {"heavy": fuel.CHEMICAL, "nuclear": fuel.NUCLEAR}[ship])
    assert 0.0 <= q <= most + 0.02


def test_what_is_on_its_way_counts_until_it_is_seen_in_orbit(tmp_path):
    led, e = Ledger(tmp_path / "l.db"), {"id": "f1"}
    led.set("flight", {"name": "f2", "feeds": {"id": "f1", "cargo": {"lh2": 50.0}}})
    led.set("lifts", [{"name": "f3", "feeds": {"id": "f1", "cargo": {"lh2": 4.0, "lox": 1.0}}}, {"name": "f4", "feeds": {"id": "f9", "cargo": {"lh2": 7.0}}}, {"name": "f5"}])
    assert depot.coming(led, e) == {"lh2": 54.0, "lox": 1.0}
    led.set("flight", {"name": "f2", "in": 9, "feeds": {"id": "f1", "cargo": {"lh2": 50.0}}})
    assert depot.coming(led, e) == {"lh2": 4.0, "lox": 1.0}


@pytest.mark.parametrize("rocket,counted", [({"node_id": "leo_return"}, False), ({"node_id": "leo_return", "in_transit": True}, True), ({"node_id": "earth_cape_canaveral"}, True), (None, True)])
def test_a_tanker_that_docked_since_the_last_look_is_not_counted_twice(tmp_path, rocket, counted):
    """Seven docked in one tick: for a round nothing seemed to be missing, the eighth brought the wrong mix, and methane-77 stayed 20 t short of oxygen."""
    led, v = Ledger(tmp_path / "l.db"), type("V", (), {"asm": lambda self, label: rocket if label == "lift-2" else None})()
    led.set("flight", {"name": "f2", "rocket": "lift-2", "dest": "leo_return", "feeds": {"id": "f1", "cargo": {"lox": 42.0}}})
    led.set("lifts", [{"name": "f3", "rocket": "lift-3", "dest": "leo_return", "feeds": {"id": "f1", "cargo": {"lox": 12.0}}}])
    assert depot.coming(led, {"id": "f1"}, v) == {"lox": 54.0 if counted else 12.0} and depot.coming(led, {"id": "f1"}) == {"lox": 54.0}


def test_a_lift_record_of_the_version_before_this_one_is_finished(tmp_path, monkeypatch):
    """No "lifts", no "feeds" and no "in" there: a tanker under way in its ledger comes in, and the ship leaves."""
    s, w, c, led = chemical(tmp_path, monkeypatch)
    while not (led.get("flight") or {}).get("feeds"):
        run(c, 1)
    old = {k: x for k, x in led.get("flight").items() if k not in ("feeds", "supply")}
    led.set("flight", old)
    led.db.execute("DELETE FROM kv WHERE k='lifts'")
    led.db.commit()
    fly(w, c, 160_700)
    assert w.landings and w.landings[0]["lh2_down"] >= 1.0 and old["name"] not in [f["name"] for f in c.flight.flights()]


def test_a_store_is_not_promised_to_two_lifts(tmp_path, monkeypatch):
    """Lifts side by side share the pad's store: none launches short, and none is bought for with another's propellant."""
    w, c, led = N.world(tmp_path, monkeypatch, 157_620)
    w.pace = LIVE_PACE
    fly(w, c, 158_400)
    assert w.landings and all(q > -1e-6 for box in w.inv.values() for q in box.values())
    assert not [t for ok, t in w.log if not ok and ("insufficient" in t or "not ready" in t)]


# ---- the methane ship: two propellants, 78 to 22, brought by eight tankers
class Convoy(T.World):
    """What a tanker brings is in the store when its stage arrives, not before. One of them may be held up, or lost with its load."""
    late, gone = (), ()

    def _apply(self, a):
        r = self._find(a["assembly_id"]) if a["kind"] == "launch_transit" else None
        lifts = r is not None and str(r["node_id"]).startswith("earth")
        out = super()._apply(a)
        if lifts and out["ok"]:
            box = self.inv[a["destination_node"]]
            r["cargo_aboard"] = dict(a.get("cargo") or {})
            for c, q in r["cargo_aboard"].items():
                box[c] -= q
            if not a.get("kits") and "lch4" in r["cargo_aboard"]:
                self.convoy = getattr(self, "convoy", 0) + 1
                r["eta"] += 30 * (self.convoy in self.late)
                if self.convoy in self.gone:
                    del self.asm[r["assembly_id"]]
        return out


def methane(tmp_path, monkeypatch, start=157_960, **k):
    monkeypatch.setattr(T, "World", Convoy)
    w, c, led = T.world(tmp_path, monkeypatch, start, **k)
    w.pace = LIVE_PACE
    return w, c, led


def follow(w, c, led, name="methane-1", until=159_100, grant=T.GRANT):
    """Run on; at every look the promise holds, lifts in the air included. Returns the most lifts seen side by side."""
    most, mixed = 0, []
    while w.tick < until and not w.landings:
        run(c, 1)
        most = max(most, len(c.flight.flights()))
        used = (led.get("mission_spend") or {}).get(name) or {"ships": 0, "tankers": 0, "usd": 0.0}
        bought = sum(1 for acts in w.keys.values() for a in acts if a["kind"] == "launch_transit" and "lch4" in (a.get("cargo") or {}))
        e = next((e for e in led.get("expeditions") or [] if e["name"] == name), {})
        assert used["tankers"] <= grant["tankers"] and used["usd"] <= grant["max_usd"] and e.get("tankers", 0) == used["tankers"]
        ship = w._find("mx-1")
        if ship and ship["fuel_lox_t"] and ship["fuel_lch4_t"] and ship["node_id"] == "leo_freeflyer":
            mixed.append(ship["fuel_lox_t"] / (ship["fuel_lox_t"] + ship["fuel_lch4_t"]))
    assert mixed and all(abs(x - 0.78) <= 0.015 for x in mixed), (min(mixed), max(mixed))
    assert not [t for ok, t in w.log if not ok and ("mass ratio" in t or "refused load" in t)]
    built = [a["label"] for acts in w.keys.values() for a in acts if a["kind"] == "build_assembly" and str(a.get("label")).startswith("lift-")]
    assert len(set(built)) == len(built)
    return most


@pytest.mark.parametrize("late,gone", [((), ()), ((1,), ()), ((2, 4), ()), ((), (1,)), ((3,), (2,))])
def test_the_methane_ship_keeps_its_mix_whatever_lands_first(tmp_path, monkeypatch, late, gone):
    w, c, led = methane(tmp_path, monkeypatch)
    w.late, w.gone = late, gone
    most = follow(w, c, led)
    print(late, gone, most, w.landings, led.get("mission_spend"), w.tick)
    assert most >= 2 and w.landings and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 158_340


def test_the_methane_ship_leaves_in_time_when_a_round_takes_seven_ticks(tmp_path, monkeypatch):
    w, c, led = methane(tmp_path, monkeypatch)
    w.pace = SLOW_PACE
    most = follow(w, c, led)
    assert most >= 3 and w.landings and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 158_230
    assert all(t <= depot.DELIVER[0] for t in led.get("tanker_ticks")) and depot.took(led) == depot.DELIVER[0]     # they took longer when each step had a round of its own


def test_step_by_step_they_take_longer_and_the_plan_counts_on_it(tmp_path, monkeypatch):
    w, c, led = methane(tmp_path, monkeypatch)
    w.pace = SLOW_PACE
    led.set("lift:apart", "f1")
    follow(w, c, led)
    assert w.landings and all(t > depot.DELIVER[0] for t in led.get("tanker_ticks")) and depot.took(led) > depot.DELIVER[0]


def test_two_tankers_of_one_round_do_not_bring_the_same_fuel(tmp_path, monkeypatch):
    w, c, led = methane(tmp_path, monkeypatch)
    w.pace = SLOW_PACE
    while len([f for f in c.flight.flights() if "lch4" in f["cargo"] and f.get("feeds")]) < 2:
        run(c, 1)
    e, lifts = led.get("expeditions")[0], [f for f in c.flight.flights() if "lch4" in f["cargo"] and f.get("feeds")]
    assert len({f["approved_tick"] for f in lifts}) == 1 and e["tankers"] == len(lifts) and all(f["tries"] or w._find(f["rocket"]) for f in lifts)
    ship, there = w._find("mx-1"), w.inv["leo_freeflyer"]
    for x, most in fuel.METHANE.cap.items():
        assert ship[f"fuel_{x}_t"] + there.get(x, 0.0) + sum(f["feeds"]["cargo"].get(x, 0.0) for f in lifts) + e["short"].get(x, 0.0) <= most * 1.05


@pytest.mark.parametrize("at", [0, 1, 2])
def test_a_new_service_takes_over_several_open_lifts(tmp_path, monkeypatch, at):
    w, c, led = methane(tmp_path, monkeypatch)
    while len([f for f in c.flight.flights() if f.get("feeds")]) < 2:
        run(c, 1)
    run(c, at)
    open_ = {f["name"] for f in c.flight.flights()}
    again = Company(w, Ledger(tmp_path / "l.db"), c.cfg, log=lambda *a, **k: None, dispatcher=c.d)
    again.expedition.sleep = lambda s: w.advance()
    assert {f["name"] for f in again.flight.flights()} == open_ and len(open_) >= 2
    follow(w, again, led)
    assert w.landings and w.landings[0]["burns_t"] >= 4.5 and not open_ & {f["name"] for f in again.flight.flights()}


@pytest.mark.parametrize("tankers,at", [(1, 0), (1, 3), (2, 4), (4, 2)])
def test_the_one_open_lift_of_the_version_before_is_finished_first(tmp_path, monkeypatch, tankers, at):
    """That version flies one lift at a time and does not say whose fuel it brings. Until it is in, no other one starts."""
    slots, planners.SLOTS = planners.SLOTS, 1
    monkeypatch.setattr(planners.FlightPlanner, "room", lambda self: False)
    w, c, led = methane(tmp_path, monkeypatch, 157_900)
    led.set("lift:apart", "that version")
    while (led.get("mission_spend") or {}).get("methane-1", {}).get("tankers", 0) < tankers:
        run(c, 1)
    run(c, at)
    f = led.get("flight")
    assert f and f["feeds"] and not led.get("lifts")
    led.set("flight", {k: x for k, x in f.items() if k not in ("feeds", "supply", "in")})
    led.set("lift:apart", None)
    monkeypatch.undo()
    monkeypatch.setitem(M.BODIES, T.BODY, T.RECORD[T.BODY])
    planners.SLOTS = slots
    monkeypatch.setattr(evidence, "BOOK", BOOK)
    while (led.get("flight") or {}).get("name") == f["name"]:
        assert led.get("mission_spend")["methane-1"]["tankers"] == tankers and not led.get("lifts")
        run(c, 1)
    follow(w, c, led)
    assert w.landings and w.landings[0]["burns_t"] >= 4.5


def test_a_ship_whose_departure_was_never_confirmed_counts_as_sent(tmp_path, monkeypatch):
    s, w, c, led = chemical(tmp_path, monkeypatch)
    while w.tick < s["not_before_tick"] + 60 and not led.get("expeditions", [{}])[0].get("leaving"):
        e = (led.get("expeditions") or [{}])[0]
        w.lose_receipts = 2 if e.get("fuel_state") == "ready" and e["window"] and e["window"][1] - w.tick <= 8 else 0
        run(c, 1)
    w.lose_receipts = 0
    fly(w, c, 160_700)
    e = led.get("expeditions")[0]
    assert w.landings and abs(e["sent"] - w.landings[0]["sent"]) <= 2 and e["flight_ticks"] > 100
    assert len([1 for acts in w.keys.values() for a in acts if a["kind"] == "launch_transit" and a.get("target_body")]) == 1
