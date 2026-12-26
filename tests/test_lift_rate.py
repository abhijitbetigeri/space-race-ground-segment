"""How fast tankers leave. Against a server that works through its queue in sequence, holds 2,624 t on a pad, and lets four rockets a tick leave the Earth, as the real
one does. One order builds, fuels and guides a rocket; it leaves in a later round, once it was seen ready; and the launches of a round leave together."""
import json
from pathlib import Path

import pytest

from company import depot, designs as D, fuel, planners as P
from company.dispatcher import Dispatcher
from company.ledger import Ledger

CFG = json.loads((Path(P.__file__).parent / "config.json").read_text())
CAPE, LEO = "earth_cape_canaveral", "leo_freeflyer"


class Server:
    class Rejected(RuntimeError):
        pass

    def __init__(self):
        self.tick, self.t, self.queue, self.out, self.keys = 1000, 0.0, [], [], {}
        self.asm, self.kits, self.inv, self.n, self.cash, self.weather = {}, {}, {CAPE: {}, LEO: {}}, 0, 1e9, "clear"
        self.most, self.peak, self.left, self.paid, self.same_order_fuel, self.lose, self.dark = 4, 0.0, [], 0.0, True, 0, False
        self.cap = 2624.0

    def latest_seq(self):
        return len(self.out)

    def receipts_after(self, mark):
        return self.out[mark:]

    def submit(self, actions, key):
        known = key in self.keys
        if not known:
            self.keys[key] = actions
            self.queue.append(actions)
        if self.lose:
            self.lose -= 1
            raise OSError("answer lost")
        return {"queued": len(actions), "deduplicated": known}

    def sleep(self, s):
        self.t += s
        if self.t >= 5.0:
            self.t = 0.0
            self.advance()

    def advance(self):
        self.tick += 1
        flying, queue, self.queue = 0, self.queue, []
        for acts in queue:
            new = set()
            for a in acts:
                ok, text = self.do(a, new, flying)
                flying += ok and a["kind"] == "launch_transit"
                self.out.append({"ok": ok, "summary": text, "tick": self.tick})

    def find(self, x):
        return next((a for a in self.asm.values() if x in (a["assembly_id"], a["label"])), None)

    def do(self, a, new, flying):
        k, r = a["kind"], self.find(a.get("assembly_id"))
        if k == "build_assembly":
            self.n += 1
            i = f"{'kit' if a.get('packed') else 'asm'}-{self.n}"
            if a.get("packed"):
                self.kits[i] = {"kit_id": i, "label": a["label"], "node_id": a["node_id"]}
                return True, f"packed '{a['label']}' ({i})"
            self.asm[i] = {"assembly_id": i, "label": a["label"], "node_id": a["node_id"], "health": 1.0, "unit_count": 1, "flight_programs": {}, **{f"fuel_{c}_t": 0.0 for c in ("lox", "lch4", "lh2")}}
            new.add(i)
            return True, f"built '{a['label']}' ({i}) at {a['node_id']} for $358845"
        if k == "spot_trade":
            box = self.inv[a["node_id"]]
            if sum(box.values()) + a["delta_tonnes"] > self.cap:
                return False, f"Earth pad storage full at '{a['node_id']}'"
            box[a["commodity"]] = box.get(a["commodity"], 0.0) + a["delta_tonnes"]
            self.peak, self.paid = max(self.peak, sum(box.values())), self.paid + a["delta_tonnes"]
            return True, f"bought {a['delta_tonnes']:.2f}t {a['commodity']} at {a['node_id']} for $1"
        if k == "refuel_assembly":
            if r is None or r["assembly_id"] in new and not self.same_order_fuel:
                return False, "unknown assembly"
            box = self.inv[r["node_id"]]
            if any(box.get(c, 0.0) + 1e-9 < a.get(f"{c}_tonnes", 0.0) for c in ("lox", "lch4", "lh2")):
                return False, "insufficient propellant"
            for c in ("lox", "lch4", "lh2"):
                box[c] = box.get(c, 0.0) - a.get(f"{c}_tonnes", 0.0)
                r[f"fuel_{c}_t"] += a.get(f"{c}_tonnes", 0.0)
            return True, f"refueled {r['assembly_id']} at {r['node_id']}: onboard now 890.00t"
        if k == "bind_flight_software":
            r["flight_programs"][a["phase"]] = a["program_id"]
            return True, f"bound Ascent GNC to {r['assembly_id']}"
        if k == "launch_transit":
            if self.weather != "clear":
                return False, "WEATHER SCRUB at 'earth_cape_canaveral'"
            if flying >= self.most:
                return False, "too many launches this tick"
            assert P.fuel_t(r) >= 889.0 and r["flight_programs"].get("ascent")
            for c, q in a.get("cargo", {}).items():
                if self.inv[CAPE].get(c, 0.0) + 1e-9 < q:
                    return False, "insufficient cargo"
                self.inv[CAPE][c] -= q
                self.inv[LEO][c] = self.inv[LEO].get(c, 0.0) + q
            r.update(node_id=LEO, fuel_lox_t=0.0, fuel_lch4_t=0.0, fuel_lh2_t=0.0)
            self.left.append((self.tick, r["label"]))
            return True, "ORBIT ACHIEVED (flt-1): Orbit achieved at T+406.5s"
        if k == "scrap_assembly":
            del self.asm[r["assembly_id"]]
            return True, f"scrapped '{r['label']}'"
        raise AssertionError(k)


class Fleet:
    def __init__(self, tmp_path, monkeypatch, weather=None):
        self.s, self.led, self.said = Server(), Ledger(tmp_path / "l.db"), []
        log = lambda e, **k: self.said.append((e, k))
        self.d = Dispatcher(self.s, self.led, log, sleep=self.s.sleep, clock=lambda: self.s.tick * 5.0 + self.s.t)
        self.f = P.FlightPlanner(self.led, self.d, log, lambda *a: True)
        self.debris = 0.0
        monkeypatch.setattr(P.depot, "arrived", lambda *a: None)
        monkeypatch.setattr(P.depot, "leftover", lambda *a: {})
        monkeypatch.setattr(P.View, "debris", lambda v, n: (int(self.debris), 0), raising=False)

    def look(self):
        s = self.s
        snap = {"tick": s.tick, "cash": s.cash, "assemblies": json.loads(json.dumps(list(s.asm.values()))), "inventories": json.loads(json.dumps(s.inv)), "payload_kits": list(s.kits.values()),
                "earth_pads": {CAPE: {"operational_tick": 0, "weather": {"clearance": s.weather}}}, "home_spaceport_id": "earth_jiuquan", "blueprints": {}}
        return P.View(snap, None, {}, {}, CFG, {})

    def approve(self, v, cargo={"lox": 54.3}, kits=()):
        self.f.approve(v, {"rocket": D.HEAVY, "kits": list(kits), "cargo": dict(cargo), "dest": LEO, "port": CAPE, "azimuth": 90.0, "cost": 2e6, "reason": "tanker"})

    def rounds(self, n, want=0, busy=4):
        """`busy`: ticks the other planners take in each round. `want`: tankers to send in all."""
        for _ in range(n):
            for _ in range(busy):
                self.s.advance()
            v = self.look()
            self.d.reconcile(v.tick, 24)
            self.f.claimed, self.f.buying = {}, {}
            self.f.step(v)
            known = {x["name"] for x in self.f.flights()}
            while (self.led.get("next_flight") or 1) <= want and sum(not x["launched"] for x in self.f.flights()) < P.SLOTS:
                self.approve(v)
            self.f.start(v, known)
        return self


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    return Fleet(tmp_path, monkeypatch)


kinds = lambda s: [[a["kind"] for a in acts] for acts in s.keys.values()]


def test_one_order_makes_a_rocket_ready_and_another_one_launches_it(fleet):
    fleet.rounds(4, want=1)
    k = kinds(fleet.s)
    assert k[0][0] == "build_assembly" and k[0][-2:] == ["refuel_assembly", "bind_flight_software"] and set(k[0][1:-2]) == {"spot_trade"} and k[1:] == [["launch_transit"], ["scrap_assembly"]]
    assert not fleet.f.flights() and len(fleet.s.left) == 1


def test_a_big_ship_is_served_in_a_few_rounds_with_one_pad(fleet):
    fleet.rounds(6, want=26)
    assert len(fleet.s.left) == 26 and fleet.s.peak <= P.PAD_T and fleet.s.left[-1][0] - fleet.s.left[0][0] <= 35
    per = [sum(t == u for u, _ in fleet.s.left) for t in {t for t, _ in fleet.s.left}]
    assert max(per) == P.MOST_LAUNCHES and len({n for _, n in fleet.s.left}) == 26


def test_nothing_is_bought_twice(fleet):
    fleet.rounds(6, want=26)
    each = sum(D.ROCKETS[D.HEAVY][c] for c in ("lox", "lch4", "lh2")) + 54.3
    assert 26 * each <= fleet.s.paid <= 26 * each * 1.002


def test_a_pad_that_is_nearly_full_gets_the_rocket_alone_and_no_order_is_refused(fleet):
    fleet.s.inv[CAPE] = {"metals": 1_450.0}
    fleet.rounds(12, want=8)
    assert len(fleet.s.left) >= 4 and fleet.s.peak <= P.PAD_T and all(r["ok"] for r in fleet.s.out)


def test_what_lies_on_the_pad_is_used_first(fleet):
    fleet.s.inv[CAPE] = {"lox": 700.0}
    fleet.rounds(3, want=2)
    assert len(fleet.s.left) == 2 and fleet.s.paid < 2 * 945 - 690


def test_if_the_server_does_not_fuel_a_rocket_in_the_order_that_built_it_all_go_step_by_step(fleet):
    fleet.s.same_order_fuel = False
    fleet.rounds(12, want=10)
    assert len(fleet.s.left) == 10 and fleet.led.get("lift:apart") and len({n for _, n in fleet.s.left}) == 10 and not fleet.led.get("dispatch:apart")
    built = [a["label"] for acts in fleet.s.keys.values() for a in acts if a["kind"] == "build_assembly"]
    assert len(built) == len(set(built)) == 10
    before = len(fleet.s.keys)
    fleet.rounds(1, want=11)
    assert [len(a) for a in list(fleet.s.keys.values())[before:]] == [1]     # only the rocket


def test_a_server_that_takes_fewer_launches_a_tick_is_asked_for_fewer(fleet):
    fleet.s.most = 2
    fleet.rounds(9, want=16)
    assert fleet.led.get("lift:most") == 2 and len(fleet.s.left) == 16
    assert sum(not r["ok"] for r in fleet.s.out) == 2        # once


@pytest.mark.parametrize("weather", ["scrub", "caution"])
def test_nothing_leaves_in_bad_weather_and_all_do_after_it(fleet, weather):
    fleet.rounds(1, want=4)
    fleet.s.weather = weather
    fleet.rounds(4)
    assert not fleet.s.left and not [k for k in fleet.s.keys if "launch" in k]
    fleet.s.weather = "clear"
    fleet.rounds(1)
    assert len(fleet.s.left) == 4


def test_a_storm_that_comes_after_the_look_does_not_make_the_groups_smaller(fleet):
    fleet.rounds(1, want=4)
    advance = fleet.s.advance
    def storm():
        fleet.s.weather = "scrub" if any(a[0]["kind"] == "launch_transit" for a in fleet.s.queue) else "clear"
        advance()
    fleet.s.advance = storm
    fleet.rounds(1)
    assert not fleet.s.left and not fleet.led.get("lift:most")
    fleet.s.advance = advance
    fleet.s.weather = "clear"
    fleet.rounds(1)
    assert len(fleet.s.left) == 4


def test_debris_holds_every_launch(fleet):
    fleet.rounds(1, want=4)
    fleet.debris = 1e6
    fleet.rounds(3)
    assert not fleet.s.left and all(f["blocked"] for f in fleet.f.flights())


@pytest.mark.parametrize("at", [0, 1, 2, 3])
def test_a_lost_answer_never_builds_or_launches_twice(fleet, at):
    for i in range(12):
        if i == at:
            fleet.s.lose = 1
        fleet.rounds(1, want=8)
    built = [a["label"] for acts in fleet.s.keys.values() for a in acts if a["kind"] == "build_assembly"]
    assert len(fleet.s.left) == 8 and len({n for _, n in fleet.s.left}) == 8 and len(built) == len(set(built)) == 8


def test_no_launch_goes_out_in_the_order_that_fuels(fleet):
    fleet.rounds(6, want=12)
    assert all("launch_transit" not in k or k == ["launch_transit"] for k in kinds(fleet.s))


def test_a_storm_between_two_launches_of_a_tick_does_not_make_the_groups_smaller(fleet):
    fleet.rounds(1, want=4)
    do = fleet.s.do
    def gust(a, new, flying):
        fleet.s.weather = "scrub" if a["kind"] == "launch_transit" and flying >= 2 else "clear"
        return do(a, new, flying)
    fleet.s.do = gust
    fleet.rounds(1)
    assert len(fleet.s.left) == 2 and not fleet.led.get("lift:most")
    fleet.s.do, fleet.s.weather = do, "clear"
    fleet.rounds(1)
    assert len(fleet.s.left) == 4


def test_a_rocket_that_was_refused_is_built_step_by_step_with_what_was_bought(fleet):
    do = fleet.s.do
    fleet.s.do = lambda a, new, flying: (False, "refused") if a["kind"] == "build_assembly" else do(a, new, flying) if a["kind"] == "spot_trade" else (False, "unknown assembly")
    fleet.rounds(1, want=1)
    fleet.s.do = do
    fleet.rounds(5)
    assert [k.split("-")[-2] for k in fleet.s.keys] == ["prepare", "build", "ready", "launch", "scrap"] and len(fleet.s.left) == 1 and not fleet.led.get("lift:apart")


def test_the_order_costs_what_its_parts_cost(fleet):
    fleet.rounds(1, want=1)
    fleet.led.set("lift:apart", "x")
    fleet.rounds(3, want=2)
    cost = {k.split("-")[-2]: fleet.led.order(k)["cost"] for k in fleet.s.keys}
    assert cost["prepare"] == pytest.approx(cost["build"] + cost["supply"], rel=0.01) and cost["build"] > 3e5 and cost["supply"] > 2e5


def test_hydrogen_keeps_its_pace(fleet):
    v = fleet.look()
    fleet.approve(v, {"lox": 40.0, "lh2": 6.0})
    fleet.rounds(5)
    assert [k.split("-")[-2] for k in fleet.s.keys] == ["build", "supply", "ready", "launch", "scrap"]


@pytest.mark.parametrize("state,slow", [({}, True), ({"sent": 5}, False), ({"lost": True}, False), ({"done": True}, False)])
def test_a_supply_flight_to_the_depot_of_a_waiting_hydrogen_ship_keeps_that_pace_too(fleet, state, slow):
    """What it has left is pumped into the ship. One that has left, or was lost, holds nothing up."""
    spec = next(s for s in CFG["expeditions"] if fuel.ship_of(s).burns == "lh2" and s.get("from"))
    fleet.led.set("expeditions", [dict({"id": "f0", "name": spec["name"], "since": 1}, **state)])
    f = {"cargo": {"lox": 40.0}, "dest": spec["from"]}
    assert fleet.f._for_hydrogen(fleet.look(), f) == slow and not fleet.f._for_hydrogen(fleet.look(), dict(f, dest="elsewhere"))


def test_two_hydrogen_lifts_leave_one_after_the_other(fleet):
    """Launched in one tick, the second load boiled off beside the first and the ship missed its window (test_lifts.py, 148)."""
    v = fleet.look()
    for _ in range(2):
        fleet.approve(v, {"lox": 40.0, "lh2": 6.0})
    fleet.rounds(6)
    assert len(fleet.s.left) == 2 and len({t for t, _ in fleet.s.left}) == 2


def test_the_plan_counts_on_the_new_pace_only_after_it_was_seen(fleet):
    apart = lambda ship=fuel.METHANE: depot.apart(fleet.led, ship)
    assert apart() == depot.APART
    fleet.rounds(3, want=depot.PROVED - 1)
    assert fleet.led.get("lift:fast") == depot.PROVED - 1 and apart() == depot.APART
    fleet.rounds(3, want=depot.PROVED)
    assert apart() == depot.CLOSE and apart(fuel.CHEMICAL) == depot.APART and depot.lead(26, 28, apart()) == fuel.MIN_LEAD + 28 + 75
    fleet.led.set("lift:apart", "f1")
    assert apart() == depot.APART


def test_the_oxygen_for_a_ship_that_burns_hydrogen_keeps_its_pace_too(fleet):
    names = {s["name"]: s for s in CFG["expeditions"]}
    thin, methane = next(n for n, s in names.items() if fuel.ship_of(s).burns == "lh2"), next(n for n, s in names.items() if fuel.ship_of(s).burns == "lch4")
    fleet.led.set("expeditions", [{"id": "a", "name": thin}, {"id": "b", "name": methane}])
    v = fleet.look()
    slow = lambda to, **k: fleet.f._for_hydrogen(v, {"cargo": {"lox": 54.3}, "dest": to, **k})
    assert slow(names[thin]["from"]) and not slow("elsewhere") and not slow("elsewhere", expedition=methane) and slow("elsewhere", expedition=thin)
