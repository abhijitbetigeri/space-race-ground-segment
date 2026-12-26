"""The methane ship: built by our yard from parts and avionics alone, filled with oxygen and methane by tankers, and landed on ast_m_0107.

Its design record is computed from the published floor; what the real yard asks for is not known."""
import copy
import json
import math

import pytest

from company import astro, bodies, depot, designs as D, evidence, fuel, routes, service as S
from tests import measured_world as M
from tests.test_company import CFG as LIVE, run

NOW, SECOND = (next(x for x in LIVE["expeditions"] if x["name"] == n) for n in ("methane-1", "methane-2"))
SPEC = dict(copy.deepcopy(SECOND), name="methane-1", vessel=dict(NOW["vessel"], stand_runs=1), labels=NOW["labels"], tof_hours=[4800, 6200, 100], max_dv_km_s=5.5,       # as it was first sent
            landing_share=0.17, ahead_ticks=[60, 600], not_before_tick=158_180)
del SPEC["after"], SPEC["fill_t"]
for _facts in evidence.BOOK["missions"].values():               # who accepted what is tested on the live names alone
    for _f in (_facts or {}).values():
        if _f and "methane-2" in (_f.get("accepted_for") or ()):
            _f["accepted_for"] = [*_f["accepted_for"], "methane-1"]
GRANT, BODY = LIVE["approved_missions"]["methane-1"], "ast_m_0107"
GRANTS = {"methane-1": GRANT, "methane-2": {"ships": 1, "tankers": 8, "max_usd": 7500000, "share_supply": False, "kits": ["mn_seed_v3"]}}          # the second as approved while it could still go
RECORD = json.loads((M.HERE / "ast-m-0107.json").read_text())
KNOWN = {**M.KNOWN, BODY: bodies.node(RECORD[BODY])}
SHIP = fuel.METHANE
BOM = {"structural_parts": 21.0, "avionics": 0.45}
KEYS = ("lox", "lch4")


class World(M.MeasuredWorld):
    """The measured world with a yard that knows the design, and tanks for oxygen and methane."""
    bom, ve, burnt, fade, answer = BOM, SHIP.ve, 3.0, 0.0007, "success"
    wait = 6e-6             # the loss while docked, as measured on 24 December

    def stand(self, body):
        self.asked = getattr(self, "asked", []) + [body]
        return dict(super().stand(body), propellant_used_t=self.burnt, outcome=self.answer)

    def _own(self, ref):
        a = self._find(ref) if ref else None
        return a if a and str(a["label"]).startswith("mx-") else None

    def _apply(self, a):
        r, k = self._own(a.get("assembly_id")), a["kind"]
        if k == "build_assembly" and a["blueprint_id"] == SHIP.blueprint:
            inv = self.inv[a["node_id"]]
            lacks = [c for c, q in self.bom.items() if inv.get(c, 0.0) < q]
            if lacks:
                return self._r(False, f"missing materials {lacks}")
            for c, q in self.bom.items():
                inv[c] -= q
            self.n += 1
            self.asm[f"asm-{self.n}"] = self._asm(f"asm-{self.n}", a["label"], a["node_id"], SHIP.blueprint)
            return self._r(True, "built")
        if r and k == "refuel_assembly":
            q = {c: a.get(f"{c}_tonnes", 0.0) for c in KEYS}
            after = {c: float(r.get(f"fuel_{c}_t") or 0.0) + q[c] for c in KEYS}
            inv = self.inv[r["node_id"]]
            if set(a) - {"kind", "assembly_id", "lox_tonnes", "lch4_tonnes"} or any(after[c] > SHIP.cap[c] + 1e-6 or inv.get(c, 0.0) + 1e-9 < q[c] for c in KEYS):
                return self._r(False, "refused load")
            if abs(after["lox"] / sum(after.values()) - 0.78) > 0.015:
                return self._r(False, "bipropellant LOX:Fuel mass ratio violation")
            for c in KEYS:
                inv[c] = inv.get(c, 0.0) - q[c]
                r[f"fuel_{c}_t"] = after[c]
            return self._r(True, "refueled")
        return super()._apply(a)

    def _solar(self, r, a):
        if not self._own(r["label"]):
            return super()._solar(r, a)
        assert str(r["flight_programs"].get("powered_descent")).startswith("descent_micro_v3")
        body = self.asteroids[a["target_body"]]
        dv = astro.transfer({"nodes": [M.ORBITS[r["node_id"]], dict(body, kind="asteroid", radius_km=0.3)]}, r["node_id"], body["id"], self.tick, a["tof_hours"]).dv_total
        tanks = {c: float(r.get(f"fuel_{c}_t") or 0.0) for c in KEYS}
        bare = SHIP.dry + 15.35 * len(a["kits"]) + sum((a.get("cargo") or {}).values())
        c = bare * math.expm1(dv / self.ve)
        if c > SHIP.tank:
            return None, (f"Lambert mission requires {c + 0.5:.1f}t propellant (cruise {c:.1f}t + arrival EDL reserve 0.5t, \u0394v {1000 * dv:.0f} m/s), "
                          f"exceeding active tank capacity {SHIP.tank:.1f}t")
        cruise = (bare + sum(tanks.values())) * -math.expm1(-dv / self.ve)
        if cruise + 0.5 > sum(tanks.values()):
            return None, f"insufficient propellant aboard: need {cruise + 0.5:.1f}t"
        r.update(fuel_lox_t=tanks["lox"] - 0.78 * cruise, fuel_lch4_t=tanks["lch4"] - 0.22 * cruise, away=(self.tick, dv, body["id"]))
        return f"site:{body['id']}:0.0:0.0", None

    def advance(self, n=1):
        for _ in range(n):
            for a in self.asm.values():
                if self._own(a["label"]):
                    for c in KEYS:
                        a[f"fuel_{c}_t"] = float(a.get(f"fuel_{c}_t") or 0.0) * (1 - (self.fade if a["in_transit"] else self.wait))
            super().advance()
            for i, a in list(self.asm.items()):
                if a.get("away") and not a["in_transit"]:
                    sent, dv, body = a.pop("away")
                    left = min(a["fuel_lch4_t"] / 0.22, a["fuel_lox_t"] / 0.78)
                    self.landings.append({"body": body, "sent": sent, "down": self.tick, "dv": round(dv, 2), "burns_t": round(left, 2)})
                    if left < 4.0:
                        del self.asm[i]


def world(tmp_path, monkeypatch, start, grant=GRANT, known=True, **k):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setitem(M.BODIES, BODY, RECORD[BODY])
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[dict(copy.deepcopy(SPEC), **k)], approved_missions={SPEC["name"]: grant} if grant else {}, mandate=None, trials=None))
    if known:
        w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    return w, c, led


def finish(c, led, looks=26):
    e = {}
    for _ in range(looks):
        run(c, 60)
        e = (led.get("expeditions") or [{}])[0]
        if e.get("done"):
            break
    return e


def orders(w, **want):
    return [x for acts in w.keys.values() for x in acts if all(x.get(k) == q for k, q in want.items())]


@pytest.mark.parametrize("start,fade,kind,at", [(157_900, 0.0007, None, 0), (157_960, 0.0014, None, 0), (157_990, 0.0, None, 0),
                                                (157_900, 0.0007, "lose_receipts", 20), (157_900, 0.0007, "cut_after_send", 60), (157_900, 0.0007, "cut_before_send", 90)])
def test_it_is_built_filled_and_landed_within_the_limit(tmp_path, monkeypatch, start, fade, kind, at):
    w, c, led = world(tmp_path, monkeypatch, start)
    w.fade = fade
    run(c, at)
    if kind:
        setattr(w, kind, 2)
    e = finish(c, led)
    used = led.get("mission_spend")[SPEC["name"]]
    print(w.landings, used)
    assert e.get("done") and not e.get("lost") and [x["body"] for x in w.landings] == [BODY], (e, w.landings, used, w.log[-5:])
    assert w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 158_265
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"] <= 7_500_000
    assert len(orders(w, kind="build_assembly", label="mx-1")) == 1
    assert any(a["label"] == SPEC["labels"]["mn_seed_v3"] and a["node_id"] == f"site:{BODY}:0.0:0.0" for a in w.asm.values())


def test_nothing_is_bought_without_money_a_landing_or_a_known_design(tmp_path, monkeypatch):
    for n, (grant, known, answer, asked) in enumerate([(None, True, "success", 0), (GRANT, True, "crash", 1), (GRANT, False, "success", 0)]):
        (tmp_path / str(n)).mkdir()
        w, c, led = world(tmp_path / str(n), monkeypatch, 157_900, grant=grant, known=known)
        w.answer = answer
        if not known:                                           # the server has not taken the design yet
            w.bps = {k: x for k, x in w.bps.items() if x.get("name") != SHIP.blueprint}
            monkeypatch.setattr(D, "PROTOTYPES", [])
        run(c, 60)
        assert not led.get("expeditions") and not led.get("mission_spend") and len(getattr(w, "asked", [])) == asked, n


@pytest.mark.parametrize("ve,flies", [(SHIP.ve, True), (3.3, False)])
def test_a_ship_that_is_charged_too_much_buys_no_fuel(tmp_path, monkeypatch, ve, flies):
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    w.ve = ve
    run(c, 90)
    assert led.get("expeditions")[0]["quote"]["ve_km_s"] == pytest.approx(ve, rel=0.01)
    assert (led.get("mission_spend")[SPEC["name"]]["tankers"] > 0) is flies


def test_every_flight_it_may_choose_still_lands_when_things_go_worse():
    """Counted from the rocket equation, not with the planner's forecast: 2% more delta-v than charged so far, and twice our oxygen's loss."""
    load, seen = depot.payload(SPEC), []
    for dv, t, h in routes.flights(KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], 158_400):
        if routes.lands(SPEC, load, h) and routes.fits(SPEC, load, dv) and routes.keeps(SPEC, load, dv, h):
            q = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
            after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / (378 * 1.04 * 9.80665e-3)) - SHIP.dry - load
            seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    assert len(seen) >= 15 and min(seen)[0] >= 4.0 and {t for _, t in seen} <= set(range(158_180, 158_280)), (len(seen), min(seen))


def test_the_plan_the_load_and_the_tanker_keep_its_mix():
    assert depot.payload(SPEC) <= min(D.ROCKETS[D.HEAVY]["payload"], 56.0) and SHIP.burns == "lch4" and set(SHIP.cap) == set(KEYS)
    empty = dict.fromkeys(KEYS, 0.0)
    p = fuel.plan(54.05, True, 5.3, 200, empty, {"lox": 40.0, "lch4": 0.0}, 0.1, 1.02, SHIP)
    assert p.state == "supply" and set(p.short) == set(KEYS)
    assert depot.eager(p, empty, {"lox": 40.0, "lch4": 0.0}, SHIP).state != "load"             # oxygen alone does not go aboard
    aboard, stock, flights = dict(empty), {"lox": 40.0, "lch4": 0.0}, 0
    while p.state != "ready" and flights < 12:
        if p.short:
            have = {c: aboard[c] + stock[c] for c in KEYS}
            cargo = depot.tanker(p.short, 200, have=have, last=False, ship=SHIP) or depot.tanker(p.short, 40, have=have, last=False, ship=SHIP)     # a part load waits
            assert cargo and set(cargo) <= set(KEYS) and sum(cargo.values()) <= fuel.TANKER_LOAD + 1e-6
            flights, stock = flights + 1, {c: stock[c] + cargo.get(c, 0.0) for c in KEYS}
        q = depot.eager(fuel.plan(54.05, True, 5.3, 200, aboard, stock, 0.1, 1.02, SHIP), aboard, stock, SHIP)
        if q.state != "load":                                   # what is left is topped up in the last ticks
            break
        for c in KEYS:
            aboard[c], stock[c] = aboard[c] + q.load.get(c, 0.0), stock[c] - q.load.get(c, 0.0)
        assert aboard["lox"] / sum(aboard.values()) == pytest.approx(0.78, abs=0.0111)
        p = fuel.plan(54.05, True, 5.3, 200, aboard, stock, 0.1, 1.02, SHIP)
    assert not p.short and 5 <= flights <= 7 and p.reserve["lox"] == 0.0      # methane for the wait stays in the depot until some has boiled off


def test_a_ship_without_enough_methane_stays():
    say = routes.refused(SPEC, 54.05, 5.2, 5400, {"fuel_lox_t": 200.0, "fuel_lch4_t": 50.0})
    assert "methane" in say and "could not be read" in routes.refused(SPEC, 54.05, 5.2, 5400, {"fuel_lox_t": 200.0})


def test_the_design_is_the_ship_that_is_planned():
    d = next(x for x in D.PROTOTYPES if x["name"] == SHIP.blueprint)
    (s,) = d["stages"]
    dry = s["propellant_mass_t"] * 0.048 * 0.82 + max(300 / 1150, 0.24) + 0.004 * 112 + 0.45 + 5.57
    assert d["vacuum_only"] and s["propellant_mass_t"] == SHIP.tank and d["cargo_capacity_t"] >= depot.payload(SPEC) and SHIP.dry == pytest.approx(dry, abs=0.15)


def test_the_evidence_covers_it_and_every_guess_is_accepted_for_it_by_name():
    ok, why = evidence.ready(SPEC, KNOWN[BODY])
    assert ok, why
    assert {"the flight of a methane ship", "what the ship is built from"} <= set(evidence.BOOK["missions"][SPEC["evidence"]])
    assert not evidence.ready(dict(SPEC, name="another"), KNOWN[BODY])[0]


@pytest.mark.parametrize("hull", [0.12, 0.25, 0.30])
def test_the_mine_starts_even_on_a_hull_that_yields_little(monkeypatch, hull):
    from tools import mine as W, native_ore as N                # noqa: F401
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * hull, "structural_parts": 24.3 * hull})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    grades = {"metals": 2.41, "pgms": 2.57, "rare_earths": 1.98, "regolith": 0.80, "thorium_isotopes": 1.02}
    out, _ = N.run(KNOWN[BODY]["ore_left_t"], grades, 0.8, ticks=280, units=200, switch=8000, nozzles=True, dark=28, stop=lambda i, o: o[-1][0] >= 300)
    assert out[-1][0] >= 300, (hull, out[-1])


OTHER = json.loads((M.HERE / "ast-m-0065.json").read_text())["ast_m_0065"]


@pytest.mark.parametrize("first,ships,flies", [({"sent": 159_080, "down": 159_925, "done": True}, 1, True), ({"sent": 159_080}, 1, False), ({}, 0, False),
                                               ({"sent": 159_080, "lost": True, "done": True}, 0, False)])
def test_the_second_is_bought_when_the_first_has_left_and_leaves_when_it_has_landed(tmp_path, monkeypatch, first, ships, flies):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setitem(M.BODIES, BODY, RECORD[BODY])
    w, c, led = M.service(tmp_path, 162_040, dict(LIVE, expeditions=[copy.deepcopy(SECOND)], approved_missions={"methane-2": GRANTS["methane-2"]}, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    old = {"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 158_930, "tries": {}, **first}
    monkeypatch.setattr(c.expedition, "_one", (lambda one: lambda v, e: None if e["name"] == "methane-1" else one(v, e))(c.expedition._one))
    led.set("expeditions", [old])
    led.set("stand_tries", {})
    run(c, 290)
    used = (led.get("mission_spend") or {}).get("methane-2") or {}
    mine = next((e for e in led.get("expeditions") if e["name"] == "methane-2"), {})
    assert used.get("ships", 0) == ships and bool(mine.get("sent")) is flies, (used, mine, w.log[-3:])
    assert used.get("usd", 0.0) <= 7_500_000


@pytest.mark.parametrize("spec,record,last", [(NOW, OTHER, 159_090), (SECOND, RECORD[BODY], 162_300)])
def test_the_flights_of_both_ships_land(spec, record, last):
    node = bodies.node(record)
    load, seen = depot.payload(spec), []
    for dv, t, h in routes.flights({**M.KNOWN, spec["dest"]: node}, spec, spec["from"], spec["not_before_tick"], spec["not_before_tick"] + 300):
        if routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h):
            q = fuel.departure_fuel(load, True, dv, **routes.terms(spec))
            after = (SHIP.dry + load + q) * math.exp(-1.02 * dv / (378 * 1.04 * 9.80665e-3)) - SHIP.dry - load
            seen.append((after * (1 - 0.0014) ** routes.arrival(0, h), t))
    assert len(seen) >= 15 and min(seen)[0] >= 4.0 and max(t for _, t in seen) >= last


def test_the_live_missions_are_covered_by_name():
    book = json.loads((M.HERE.parent.parent / "company" / "evidence.json").read_text()) if (M.HERE.parent.parent / "company").is_dir() else json.loads((M.HERE.parent / "company" / "evidence.json").read_text())
    for spec, record in ((NOW, OTHER), (SECOND, RECORD[BODY])):
        ok, why = evidence.ready(spec, bodies.node(record), book)
        assert ok, why
        assert not evidence.ready(dict(spec, name="another"), bodies.node(record), book)[0]


# ---- the ship that missed its window: full, in orbit, its money booked
WAITING = {"fuel_lox_t": 246.2, "fuel_lch4_t": 67.2}
SPENT = {"ships": 1, "tankers": 5, "usd": 820_000 + 5 * 700_000}


def stranded(tmp_path, monkeypatch, start=158_620, tanks=WAITING, spent=SPENT, **k):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    for x, y in (("ast_m_0065", OTHER), (BODY, RECORD[BODY])):
        monkeypatch.setitem(M.BODIES, x, y)
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[dict(copy.deepcopy(NOW), **k), copy.deepcopy(SECOND)],
                                                approved_missions=dict(GRANTS), mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": SHIP.blueprint, "import_cost": 300_000.0}
    w.inv["leo_freeflyer"].update(silicon=1.4)
    w.asm["asm-mx"] = dict(w._asm("asm-mx", "mx-1", "leo_freeflyer", SHIP.blueprint), **tanks)
    w.asm["asm-mx"]["flight_programs"] = {"powered_descent": "descent_micro_v3"}
    w.kits["kit-971"] = dict(w._asm("kit-971", "mn-parts-s-971", "leo_freeflyer", "mn_seed_v3"), kit_id="kit-971")
    led.set("expeditions", [{"id": "f1161", "name": "methane-1", "rocket": "asm-mx", "label": "mx-1", "kits": ["mn-parts-s-971"], "since": 157_867, "tries": {}, "tankers": 5,
                             "quote": {"tick": 157_882, "ve_km_s": 3.855}, "window": [5.41, 158_250, 5300], "look_from": 158_261, "payload": 54.45, "bound": BODY, "short": {}, "fuel_state": "wait"}])
    led.set("mission_spend", {"methane-1": dict(spent)})
    led.set("stand_tries", {f"descent@{SHIP.blueprint}/site:{BODY}:0.0:0.0/54:x": 1})
    return w, c, led


def bought(w):
    return [a for acts in w.keys.values() for a in acts if a["kind"] == "launch_transit" and "lch4" in (a.get("cargo") or {})]


@pytest.mark.parametrize("spec,record,land", [(NOW, OTHER, 159_925), (SECOND, RECORD[BODY], 163_040)])
def test_the_mine_starts_under_the_light_of_its_true_orbit(monkeypatch, spec, record, land):
    from tools import native_ore as N
    cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != spec["dest"]), bodies.node(record)]}, {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(spec["dest"], 10 * k, cat)
        return seen[k]
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * 0.2, "structural_parts": 24.3 * 0.2})
    monkeypatch.setattr(N, "CARGO", spec["cargo"])
    grades = {"ast_m_0107": {"metals": 2.41, "pgms": 2.57, "rare_earths": 1.98, "regolith": 0.80, "thorium_isotopes": 1.02},
              "ast_m_0065": {"metals": 2.69, "pgms": 2.87, "rare_earths": 2.22, "regolith": 0.90, "thorium_isotopes": 1.14}}[spec["dest"]]
    out, _ = N.run(dict(bodies.node(record)["ore_left_t"]), grades, 0.8, ticks=640, units=200, switch=8000, nozzles=True, dark=28, orbit=light, stop=lambda i, o: o[-1][0] >= 200)
    N.A._FLUX.clear()
    assert out[-1][0] >= 200, out[-1]


@pytest.mark.parametrize("dv,hours,tonnes", [(5.12, 5800, 252.8), (5.30, 5200, 267.2), (5.50, 4900, 285.3)])
def test_a_ship_short_of_oxygen_stays_too(dv, hours, tonnes):
    """The three loads of the review: 1.1% too rich in methane, each with more than 1 t of methane and less than 3 t that could burn."""
    rich = {"fuel_lox_t": 0.769 * tonnes, "fuel_lch4_t": 0.231 * tonnes}
    assert routes.hydrogen_at_landing(SPEC, 54.05, dv, hours, *rich.values()) >= 1.0
    assert "could still burn" in routes.refused(SPEC, 54.05, dv, hours, rich)


@pytest.mark.parametrize("lean", [-0.01, 0.0, 0.01])
def test_what_burns_at_the_landing_is_counted_from_the_real_tanks(lean):
    """The least load that may leave, in and out of its mix, flown again step by step: at least 4.5 t still burn."""
    s, dv, hours = 0.78 + lean, 5.3, 5400
    q = next(x / 10 for x in range(2000, 4500) if not routes.refused(SPEC, 54.05, dv, hours, {"fuel_lox_t": x / 10 * s, "fuel_lch4_t": x / 10 * (1 - s)}))
    m, o, f = 24.5 + 54.05 + q, q * s, q * (1 - s)
    cruise = m * (1 - math.exp(-dv * 1.013 / (378 * 1.04 * 9.80665e-3)))
    o, f = o - 0.78 * cruise, f - 0.22 * cruise
    for _ in range(math.ceil(hours / astro.TICK_H)):
        o, f = o * (1 - 0.0014), f * (1 - 0.0014)
    assert 4.5 <= min(o / 0.78, f / 0.22) <= 5.0 and q < 0.9 * SHIP.tank


@pytest.mark.parametrize("shift", [-0.012, 0.012])
def test_a_load_out_of_mix_is_topped_up_and_lands(tmp_path, monkeypatch, shift):
    """The tanks are set off their mix between two tankers, as a wrong receipt or an uneven loss would, and the service starts again."""
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    run(c, 150)
    ship = next(a for a in w.asm.values() if a["label"] == "mx-1")
    q = ship["fuel_lox_t"] + ship["fuel_lch4_t"]
    assert q > 40 and not led.get("expeditions")[0].get("sent")
    ship.update(fuel_lox_t=q * (0.78 + shift), fuel_lch4_t=q * (0.22 - shift))
    e = finish(c, led)
    assert e.get("done") and not e.get("lost") and w.landings[0]["burns_t"] >= 4.5 and w.landings[0]["sent"] <= 158_265, (e, w.landings)


def test_a_ledger_of_the_version_before_carries_on(tmp_path, monkeypatch):
    """What was bought under the older settings of the mission is used: no second ship, no second kit, no second paid landing."""
    w, c, led = world(tmp_path, monkeypatch, 157_900, landing_share=0.16, landing_burn_t=2.0)
    run(c, 130)
    before = dict(led.get("mission_spend")["methane-1"])
    assert before["ships"] == 1 and before["tankers"] >= 1 and not led.get("expeditions")[0].get("sent")
    c.cfg["expeditions"] = [copy.deepcopy(SPEC)]
    e = finish(c, led)
    stands = [a for a in w.asked if a["phase"] == "powered_descent"]
    used = led.get("mission_spend")["methane-1"]
    assert e.get("done") and not e.get("lost") and w.landings[0]["burns_t"] >= 4.5 and len(stands) == 1
    assert used["ships"] == 1 and used["tankers"] <= 8 and len(orders(w, kind="build_assembly", label="mx-1")) == 1



def next_flight(w, c, **stock):
    """What the service would send next once its pad is free, with this in the depot."""
    while c.flight.active() or c.ledger.unresolved():
        run(c, 1)
    w.inv["leo_freeflyer"].update(stock)
    ship = w._find("mx-1")
    if ship and ship["node_id"] == "leo_freeflyer":             # half full, however many tankers have come by now
        ship.update(fuel_lox_t=min(ship["fuel_lox_t"], 156.0), fuel_lch4_t=min(ship["fuel_lch4_t"], 44.0))
    v = c.look()
    c.expedition.step(v)
    v = c.look()
    c.expedition.step(v)
    return c.growth.best(v)


@pytest.mark.parametrize("parts,tanker", [(2300.0, True), (500.0, False), (100.0, False)])
def test_its_tankers_go_before_dodge_propellant_only_while_the_stations_have_parts(tmp_path, monkeypatch, parts, tanker):
    """Live at ticks 157,916 to 157,990 two supply flights went between its tankers. A hub short of parts still gets its own flight first."""
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    run(c, 40)
    assert not led.get("expeditions")[0].get("sent")
    plan = next_flight(w, c, lox=0.5, lch4=0.0, metals=0.0, structural_parts=parts)
    assert bool(plan.get("tanker_for")) == tanker and ("Tanker for methane-1" in plan["reason"]) == tanker, plan


def test_another_kind_of_ship_waits_for_the_stations_as_before(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    run(c, 40)
    monkeypatch.setattr(c.growth, "_yard_ship", lambda v, e: False)
    assert "propellant to dodge debris" in next_flight(w, c, lox=0.5, lch4=0.0, structural_parts=2300.0)["reason"]


def test_once_it_has_left_the_stations_come_first_again(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    while not (led.get("expeditions") or [{}])[0].get("sent"):
        run(c, 5)
        assert w.tick < 158_300
    assert "propellant to dodge debris" in next_flight(w, c, lox=0.5, structural_parts=2300.0)["reason"]


def test_what_can_wait_waits_while_it_is_fuelled(tmp_path, monkeypatch):
    """Every order costs about a tick. Quotes and experiments stop while the ship is short of fuel, and go on once it has left. Scans are told to be rare (test_company.py)."""
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    led.set("lift:apart", "f0")                      # step by step: prepared in one order the tankers fill it before it is ever seen short
    asked = {"experiment": [], "belt_scan": [], "charge_probe": [], "export": []}
    for name, seen in asked.items():
        monkeypatch.setattr(getattr(c, name), "step", lambda v, seen=seen, busy=False: None if busy else seen.append(v.tick))
    short = []
    real = c._fuelling
    monkeypatch.setattr(c, "_fuelling", lambda v: (short.append(v.tick) if real(v) else None) or real(v))
    while not (led.get("expeditions") or [{}])[0].get("sent"):
        run(c, 5)
        assert w.tick < 158_300
    sent = led.get("expeditions")[0]["sent"]
    run(c, 30)
    assert len(short) >= 4 and all(not set(short) & set(seen) for seen in asked.values())
    assert all(any(t > sent for t in seen) and any(t < short[0] for t in seen) for seen in asked.values())


def test_a_ship_whose_window_is_far_or_gone_stops_nothing(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    v = c.look()
    e = {"id": "f1", "name": SPEC["name"], "short": {"lox": 9.0}, "fuel_tick": v.tick, "window": [5.3, v.tick + 100, 5200]}
    for change, busy in (({}, True), ({"window": [5.3, v.tick + 400, 5200]}, False), ({"window": [5.3, v.tick - 1, 5200]}, False), ({"window": None}, False),
                         ({"short": {}}, False), ({"sent": v.tick}, False), ({"lost": True}, False), ({"fuel_tick": v.tick - 100}, False), ({"name": "ast-mine-5"}, False)):
        led.set("expeditions", [dict(e, **change)])
        assert c._fuelling(v) == busy, change


@pytest.mark.parametrize("fill,tankers", [(None, 0), (360.0, 1)])
def test_the_ship_that_missed_its_window_goes_to_the_other_body(tmp_path, monkeypatch, fill, tankers):
    w, c, led = stranded(tmp_path, monkeypatch, **({} if fill else {"fill_t": 0.0}))
    w.fade, when = 0.0014, []
    while not w.landings and w.tick < 160_100:
        before = sum(w.asm["asm-mx"].get(f"fuel_{x}_t", 0.0) for x in KEYS) if "asm-mx" in w.asm else 0.0
        run(c, 1)
        if "asm-mx" in w.asm and sum(w.asm["asm-mx"].get(f"fuel_{x}_t", 0.0) for x in KEYS) > before + 1:
            when.append(w.tick)
    e, used = led.get("expeditions")[0], led.get("mission_spend")
    print(w.landings, used, w.tick)
    assert [x["body"] for x in w.landings] == ["ast_m_0065"] and w.landings[0]["burns_t"] >= 4.5 and 159_040 <= w.landings[0]["sent"] <= 159_095
    assert w.landings[0]["sent"] <= 159_065 or not fill
    assert all(t < 158_950 for t in when)                       # aboard before the next mission starts to buy
    assert used["methane-1"]["tankers"] == e["tankers"] == 5 + tankers == 5 + len(bought(w)) and used["methane-1"]["ships"] == 1 and used["methane-1"]["usd"] <= 7_500_000
    assert "methane-2" not in used and not orders(w, kind="build_assembly", label="mx-2") and not orders(w, kind="build_assembly", label="mx-1")
    assert [a["body_node_id"] for a in w.asked if a["phase"] == "powered_descent"] == ["site:ast_m_0065:0.0:0.0"]


@pytest.mark.parametrize("answer", ["crash"])
def test_it_stays_if_the_stand_does_not_land_it_there(tmp_path, monkeypatch, answer):
    w, c, led = stranded(tmp_path, monkeypatch)
    w.answer = answer
    run(c, 250)
    assert not w.landings and not bought(w) and len([a for a in w.asked if a["phase"] == "powered_descent"]) == 1 and led.get("mission_spend")["methane-1"] == SPENT


def test_no_money_left_means_it_leaves_with_what_it_has(tmp_path, monkeypatch):
    w, c, led = stranded(tmp_path, monkeypatch, 158_700, spent=dict(SPENT, usd=7_300_000))
    while not w.landings and w.tick < 160_100:
        run(c, 1)
    assert w.landings and w.landings[0]["burns_t"] >= 4.5 and not bought(w)


def test_a_waiting_ship_is_mended_before_it_counts_as_a_wreck(tmp_path, monkeypatch):
    w, c, led = stranded(tmp_path, monkeypatch, 158_700)
    for x in range(8):
        w.asm["asm-mx"]["health"] = 0.5
        run(c, 14)
    assert len(orders(w, kind="repair_assembly", assembly_id="asm-mx")) >= 6 and "asm-mx" in w.asm


@pytest.mark.parametrize("tanks", [WAITING, {"fuel_lox_t": 280.8, "fuel_lch4_t": 79.2}])
def test_the_flight_is_chosen_for_the_tanks_and_leaves_later_ones_to_fall_back_on(tanks):
    known, aboard = {**M.KNOWN, "ast_m_0065": bodies.node(OTHER)}, {c: tanks[f"fuel_{c}_t"] for c in KEYS}
    dv, t, h = routes.from_tanks(known, NOW, NOW["from"], 54.45, aboard, 158_500, 159_040, 159_640)
    assert not routes.refused(NOW, 54.45, dv, h, tanks)
    later = routes.from_tanks(known, NOW, NOW["from"], 54.45, aboard, t, t + 4, 159_640)
    assert later and later[1] > t
    assert routes.from_tanks(known, NOW, NOW["from"], 54.45, {c: q * 0.6 for c, q in aboard.items()}, 158_500, 159_040, 159_640) is None


@pytest.mark.parametrize("fast,apart", [(0, depot.APART), (depot.PROVED, depot.CLOSE)])
def test_the_window_is_judged_by_the_pace_the_lifts_were_seen_to_keep(tmp_path, monkeypatch, fast, apart):
    w, c, led = world(tmp_path, monkeypatch, 157_900)
    led.set("lift:fast", fast)
    asked, lead = set(), depot.lead
    monkeypatch.setattr(depot, "lead", lambda n, took=28, apart=depot.APART: (n > 1 and asked.add(apart), lead(n, took, apart))[1])
    monkeypatch.setattr(c.flight, "_for_hydrogen", lambda v, f: True)             # none leaves the fast way here, so the count stands
    while not (led.get("expeditions") or [{}])[0].get("window") and w.tick < 158_100:
        run(c, 1)
    assert apart in asked and (fast or depot.CLOSE not in asked)
