"""The nuclear ship: built by our yard from what the kit's flight brought, filled with hydrogen alone, and landed on ast_s_0060.

BOM is what the design record lists (the server named the thorium at tick 156,290); the boil-off is that of our present ship."""
import copy
import json
import math

import pytest

from company import approvals, astro, bodies, depot, designs as D, evidence, fuel, routes, service as S
from tests import measured_world as M
from tests.fake_world import FakeWorld
from tests.test_company import CFG as LIVE, run

SPEC = next(x for x in LIVE["expeditions"] if x["name"] == "nuclear-1")
GRANT, BODY = {"ships": 1, "tankers": 6, "max_usd": 5400000, "share_supply": True, "kits": ["mn_seed_v3"], "materials": ["thorium_isotopes", "zero_g_semiconductors"]}, "ast_s_0060"          # its approval while it could still go
RECORD = json.loads((M.HERE / "ast-s-0060.json").read_text())
KNOWN = {**M.KNOWN, BODY: bodies.node(RECORD[BODY])}
SHIP = fuel.NUCLEAR
BOM = {"structural_parts": 31.83, "avionics": 0.45, "thorium_isotopes": 2.2, "zero_g_semiconductors": 0.6}


class World(M.MeasuredWorld):
    """The measured world with a yard that knows the design, and a tank for hydrogen only."""
    bom, ve, wordy, burnt = BOM, SHIP.ve, True, 0.3

    def stand(self, body):
        self.asked = getattr(self, "asked", []) + [body]
        return dict(super().stand(body), propellant_used_t=self.burnt)

    def _nuclear(self, ref):
        a = self._find(ref) if ref else None
        return a if a and str(a["label"]).startswith("nx-") else None

    def _apply(self, a):
        r, k = self._nuclear(a.get("assembly_id")), a["kind"]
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
            q = a.get("lh2_tonnes", 0.0)
            if set(a) - {"kind", "assembly_id", "lh2_tonnes"} or r["fuel_lh2_t"] + q > SHIP.tank + 1e-6 or self.inv[r["node_id"]].get("lh2", 0.0) + 1e-9 < q:
                return self._r(False, "refused load")
            self.inv[r["node_id"]]["lh2"] -= q
            r["fuel_lh2_t"] += q
            return self._r(True, "refueled")
        return super()._apply(a)

    def _solar(self, r, a):
        if not self._nuclear(r["label"]):
            return super()._solar(r, a)
        assert str(r["flight_programs"].get("powered_descent")).startswith("descent_micro_v3")
        body = self.asteroids[a["target_body"]]
        dv = astro.transfer({"nodes": [M.ORBITS[r["node_id"]], dict(body, kind="asteroid", radius_km=0.3)]}, r["node_id"], body["id"], self.tick, a["tof_hours"]).dv_total
        full = SHIP.dry + 15.35 * len(a["kits"]) + sum((a.get("cargo") or {}).values()) + r["fuel_lh2_t"]
        bare = full - r["fuel_lh2_t"]
        if self.wordy and bare * math.expm1(dv / self.ve) > SHIP.tank:              # the server's words for a flight no full tank can pay
            c = bare * math.expm1(dv / self.ve)
            return None, (f"Lambert mission requires {c + 0.5:.1f}t propellant (cruise {c:.1f}t + arrival EDL reserve 0.5t, \u0394v {1000 * dv:.0f} m/s), "
                          "exceeding active tank capacity 320.0t")
        cruise = full * -math.expm1(-dv / self.ve)
        if cruise + 0.5 > r["fuel_lh2_t"]:
            return None, f"insufficient propellant aboard: need {cruise + 0.5:.1f}t"
        self.left = getattr(self, "left", []) + [(self.tick, round(r["fuel_lh2_t"], 1), round(dv, 2), a["tof_hours"])]
        r.update(fuel_lh2_t=r["fuel_lh2_t"] - cruise, away=(self.tick, dv))
        return f"site:{BODY}:0.0:0.0", None

    def advance(self, n=1):
        for _ in range(n):
            for a in self.asm.values():
                if a.get("away"):
                    a["fuel_lh2_t"] *= (1 - M.LOSS) / (1 - self.tank_leak)
            super().advance()
            for i, a in list(self.asm.items()):
                if a.get("away") and not a["in_transit"]:
                    sent, dv = a.pop("away")
                    self.landings.append({"body": BODY, "sent": sent, "down": self.tick, "dv": round(dv, 2), "lh2": round(a["fuel_lh2_t"], 2)})
                    if a["fuel_lh2_t"] < 0.5:
                        del self.asm[i]


def world(tmp_path, monkeypatch, start, loss=M.LOSS, grant=GRANT, sold=True, **k):
    from tests.test_company import make                          # noqa: F401
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setitem(M.BODIES, BODY, RECORD[BODY])
    w, c, led = M.service(tmp_path, start, dict(LIVE, expeditions=[dict(copy.deepcopy(SPEC), **k)], approved_missions={SPEC["name"]: grant} if grant else {}, mandate=None, trials=None), loss)
    led.set("trial:materials", {"phase": "done", "sold": sold})
    w.bps["bp-n"] = {"id": "bp-n", "name": SHIP.blueprint, "import_cost": 444_663.0}
    return w, c, led


def finish(c, led, looks=30):
    for _ in range(looks):
        run(c, 60)
        e = (led.get("expeditions") or [{}])[0]
        if e.get("done"):
            break
    return e


@pytest.mark.parametrize("start,loss,kind,at", [(157_440, M.LOSS, None, 0), (157_500, M.LOSS, None, 0), (157_500, 0.0022, None, 0), (157_500, 0.0070, None, 0), (157_640, 0.0070, None, 0),
                                                (157_500, M.LOSS, "lose_receipts", 20), (157_500, M.LOSS, "cut_after_send", 40), (157_500, M.LOSS, "cut_before_send", 60)])
def test_it_is_built_filled_and_landed_within_the_limit(tmp_path, monkeypatch, start, loss, kind, at):
    w, c, led = world(tmp_path, monkeypatch, start, loss)
    run(c, at)
    if kind:
        setattr(w, kind, 2)
    e = finish(c, led)
    used = led.get("mission_spend")[SPEC["name"]]
    print(w.landings, getattr(w, "left", None), used)
    assert e.get("done") and not e.get("lost") and [x["body"] for x in w.landings] == [BODY], (e, w.landings, used, w.log[-5:])
    assert w.landings[0]["lh2"] >= 3.0 and w.landings[0]["down"] < 158_300
    assert used["ships"] == 1 and used["tankers"] <= GRANT["tankers"] and used["usd"] <= GRANT["max_usd"]
    built = [x for acts in w.keys.values() for x in acts if x.get("label") == "nx-1" and x["kind"] == "build_assembly"]
    assert built and any(a["label"] == SPEC["labels"]["mn_seed_v3"] and a["node_id"] == f"site:{BODY}:0.0:0.0" for a in w.asm.values())
    assert sum(1 for acts in w.keys.values() for x in acts if x["kind"] == "launch_transit" and x.get("target_body") == BODY and x.get("cargo")) == 1


def test_without_the_money_nothing_is_bought(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500, grant=None)
    run(c, 60)
    assert not led.get("expeditions") and not led.get("mission_spend")


def test_without_the_materials_named_the_flight_is_not_covered():
    plan = {"expedition": SPEC["name"], "cost": 1.0, "cargo": {"thorium_isotopes": 2.3}, "kits": ["mn_seed_v3"]}
    led = type("L", (), {"get": lambda self, k, d=None: d})()
    assert approvals.mission(led, plan, {"approved_missions": {SPEC["name"]: GRANT}}) == SPEC["name"]
    assert approvals.mission(led, plan, {"approved_missions": {SPEC["name"]: {k: x for k, x in GRANT.items() if k != "materials"}}}) is None


def test_a_yard_that_refuses_is_asked_a_few_times_and_no_hydrogen_is_bought(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    w.bom = dict(BOM, pgms=3.0)                                 # something nobody thought of
    run(c, 260)
    asked = [x for acts in w.keys.values() for x in acts if x.get("label") == "nx-1" and x["kind"] == "build_assembly"]
    assert 1 <= len(asked) <= 12 and led.get("mission_spend")[SPEC["name"]]["tankers"] == 0
    assert any(x["label"] == SPEC["labels"]["mn_seed_v3"] and x["node_id"] == "leo_freeflyer" for x in w.kits.values())


def test_a_ship_that_already_waits_needs_no_materials(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    w.asm["asm-nx"] = w._asm("asm-nx", "nx-1", "leo_freeflyer", SHIP.blueprint)
    e = finish(c, led)
    bought = {x["commodity"] for acts in w.keys.values() for x in acts if x["kind"] == "spot_trade"}
    assert e.get("done") and not e.get("lost") and not bought & set(SPEC["vessel"]["materials"])


def test_the_present_ship_is_planned_exactly_as_before():
    old = next(x for x in LIVE["expeditions"] if x["name"] == "ast-mine-5")
    assert routes.terms(old) == {"share": 0.3, "margin": 1.03} and fuel.ship_of(old) is fuel.CHEMICAL and fuel.CHEMICAL.cap == fuel.CAP
    assert (fuel.CHEMICAL.dry, fuel.CHEMICAL.ve, fuel.CHEMICAL.tank) == (D.STAGE_DRY_T, D.STAGE_VE, fuel.TANK)


def test_one_propellant_needs_no_mix():
    p = fuel.plan(41.15, True, 8.0, 60, {"lh2": 0.0}, {"lox": 60.0, "lh2": 50.0}, 0.3, 1.03, SHIP)
    assert set(p.target) == {"lh2"} and p.state == "supply"
    q = depot.eager(p, {"lh2": 0.0}, {"lox": 60.0, "lh2": 50.0}, SHIP)
    assert q.state == "load" and q.load == {"lh2": 47.5}
    assert set(depot.tanker(p.short, 60, ship=SHIP)) == {"lh2"}


def test_the_stand_is_asked_about_this_ship():
    ask = S.descent_request("bp-n", BODY, 39.65, S.GENTLE_SRC, SHIP)
    assert ask["payload_mass_t"] == 39.65 and ask["fuel_fraction"] == 0.05 and ask["body_node_id"] == BODY


def test_the_load_is_within_what_the_design_carries():
    from company.trials import NUCLEAR
    assert depot.payload(SPEC) <= NUCLEAR["cargo_capacity_t"] and NUCLEAR["name"] == SHIP.blueprint and NUCLEAR["stages"][0]["propellant_mass_t"] == SHIP.tank


def test_every_flight_it_may_choose_still_lands_when_things_go_worse():
    """Counted here from the rocket equation, not with the planner's own forecast: 0.70% lost per tick instead of 0.57%, 2% more delta-v."""
    load, seen = depot.payload(SPEC), []
    for dv, t, h in routes.flights(KNOWN, SPEC, SPEC["from"], SPEC["not_before_tick"], 157_940):
        if routes.lands(SPEC, load, h) and routes.fits(SPEC, load, dv) and routes.keeps(SPEC, load, dv, h):
            lh2 = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
            after = (SHIP.dry + load + lh2) * math.exp(-1.02 * dv / (880 * 1.04 * 9.80665e-3)) - SHIP.dry - load
            seen.append((after * (1 - 0.0070) ** routes.arrival(0, h), t))
    assert len(seen) >= 15 and min(seen)[0] >= 1.5, (len(seen), min(seen))


def test_the_evidence_covers_it_and_every_guess_is_accepted_for_it_by_name():
    ok, why = evidence.ready(SPEC, KNOWN[BODY])
    assert ok, why
    own = evidence.BOOK["missions"][SPEC["evidence"]]
    assert {"the flight of a nuclear ship", "what the ship is built from"} <= set(own)
    assert not evidence.ready(dict(SPEC, name="another"), KNOWN[BODY])[0]


@pytest.mark.parametrize("hull", [0.45, 0.62, 0.95])
def test_the_mine_starts_even_on_a_hull_that_yields_little(monkeypatch, hull):
    from tools import mine as W, native_ore as N
    from company import bodies as B                             # noqa: F401
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 36.3 * hull, "structural_parts": 24.3 * hull})
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    grades = {"metals": 1.22, "pgms": 0.99, "rare_earths": 1.28, "regolith": 1.57, "silicon": 1.63}
    out, _ = N.run(KNOWN[BODY]["ore_left_t"], grades, 0.8, ticks=280, units=200, switch=8000, nozzles=True, dark=28, stop=lambda i, o: o[-1][0] >= 300)
    assert out[-1][0] >= 300, (hull, out[-1])


def test_the_rule_of_one_tonne_holds_for_a_tank_of_hydrogen_alone():
    load = depot.payload(SPEC)
    dv, _, h = min(x for x in routes.flights(KNOWN, SPEC, SPEC["from"], 157_790, 157_810) if routes.keeps(SPEC, load, x[0], x[2]))
    need = fuel.departure_fuel(load, True, dv, **routes.terms(SPEC))
    assert routes.keeps(SPEC, load, dv, h) and not routes.refused(SPEC, load, dv, h, {"fuel_lh2_t": need})
    assert "would be left" in routes.refused(SPEC, load, dv, h, {"fuel_lh2_t": 0.8 * need, "fuel_lox_t": None})
    assert "could not be read" in routes.refused(SPEC, load, dv, h, {"fuel_lox_t": 0.0})


def test_no_ship_is_bought_before_earth_has_sold_its_materials(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500, sold=False)
    run(c, 60)
    assert not led.get("expeditions") and not led.get("mission_spend") and not led.get("flight")


@pytest.mark.parametrize("sells", [True, False])
def test_the_live_service_asks_earth_once_for_a_little(tmp_path, monkeypatch, sells):
    w, c, led = world(tmp_path, monkeypatch, 156_600)
    led.set("trial:materials", None)
    c.cfg["trials"] = {"body": "ast_m_0119", "materials": LIVE["trials"]["materials"]}
    real = w._apply
    w._apply = lambda a: w._r(False, "Earth does not sell it") if a.get("commodity") in LIVE["trials"]["materials"]["cargo"] and not sells else real(a)
    before = w.cash
    run(c, 30)
    asked = [x for acts in w.keys.values() for x in acts if x.get("commodity") in LIVE["trials"]["materials"]["cargo"]]
    assert len(asked) == 2 and led.get("trial:materials")["sold"] is sells and led.get("trial:materials")["phase"] == "done"
    assert D.buy_cost("thorium_isotopes", 0.1, 1.0) + D.buy_cost("zero_g_semiconductors", 0.1, 1.0) < 30_000 and before >= w.cash


def test_nothing_is_bought_long_before_a_ship_needs_it(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, LIVE["trials"]["materials"]["from_tick"] - 100)
    led.set("trial:materials", None)
    c.cfg["trials"] = {"body": "ast_m_0119", "materials": LIVE["trials"]["materials"]}
    run(c, 20)
    assert not [x for acts in w.keys.values() for x in acts if x.get("commodity") in LIVE["trials"]["materials"]["cargo"]]


def quoted(led):
    return (led.get("expeditions") or [{}])[0].get("quote") or {}


@pytest.mark.parametrize("ve,flies", [(SHIP.ve, True), (8.34, True), (7.9, False), (4.548, False)])
def test_a_ship_that_is_charged_too_much_buys_no_hydrogen(tmp_path, monkeypatch, ve, flies):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    w.ve = ve
    e = finish(c, led, 12)
    assert quoted(led)["ve_km_s"] == pytest.approx(ve, rel=0.01)
    used = led.get("mission_spend")[SPEC["name"]]
    if flies:
        assert e.get("done") and not e.get("lost") and w.landings[0]["lh2"] >= 1.0
    else:
        assert used["tankers"] == 0 and used["usd"] < 1_500_000 and not w.landings and w._find("nx-1")["node_id"] == "leo_freeflyer"


def test_a_refusal_without_a_price_teaches_nothing_and_stops_nothing(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    w.wordy = False
    e = finish(c, led)
    assert quoted(led)["ve_km_s"] is None and e.get("done") and not e.get("lost")


def test_with_any_ore_dug_out_it_is_not_bought():
    node = KNOWN[BODY]
    for ore in SPEC["mine"]["least_ore_t"]:
        assert ore in evidence.ready(SPEC, dict(node, ore_left_t=dict(node["ore_left_t"], **{ore: 1000.0})))[1]


def test_the_approval_tool_counts_this_ship_and_not_the_present_one(monkeypatch):
    from tools import auto_approve as A
    ok, text = A.fuel_check(SPEC, KNOWN, 157_000)
    assert ok, text
    slow = fuel.Ship(SHIP.blueprint, SHIP.dry, D.STAGE_VE, SHIP.mix, SHIP.tank, SHIP.dv_most, SHIP.weighed)
    real = fuel.ship_of
    planned = fuel.departure_fuel(depot.payload(SPEC), True, 8.2, **routes.terms(SPEC))
    monkeypatch.setattr(fuel, "ship_of", lambda spec: slow if spec.get("ship") else real(spec))
    monkeypatch.setattr(fuel, "departure_fuel", lambda *a, **k: planned)
    assert A.other_ship(SPEC, depot.payload(SPEC), 8.2, 3500) == 0.0          # planned as nuclear, charged like the present ship


@pytest.mark.parametrize("burnt,outcome", [(0.3, "crash"), (2.5, "success"), (None, "success"), (float("nan"), "success"), (0.3, ConnectionError)])
def test_the_landing_comes_first_and_a_fail_stops_all_spending(tmp_path, monkeypatch, burnt, outcome):
    """Only the descent fails here, so that nothing else can be what keeps the money in."""
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    led.set("trial:materials", None)
    c.cfg["trials"] = {"body": "ast_m_0119", "materials": LIVE["trials"]["materials"]}
    asked, logged, real, log = [], [], w.stand, c.log

    def stand(body):
        if body["phase"] != "powered_descent":
            return real(body)
        asked.append(body)
        if outcome is ConnectionError:
            raise ConnectionError("no answer")
        return dict(real(body), outcome=outcome, propellant_used_t=burnt)
    w.stand, c.log = stand, lambda e, **k: (logged.append(e), log(e, **k))
    run(c, 300)
    assert len(asked) == 1 and asked[0]["script"] == S.GENTLE_SRC and logged.count("landing_alarm") == 1
    assert not led.get("mission_spend") and not led.get("expeditions") and led.get("landing_proven") == {SPEC["name"]: False}
    assert not {x.get("commodity") for acts in w.keys.values() for x in acts} & set(SPEC["vessel"]["materials"])


def test_one_landing_passes_before_the_first_purchase_and_is_not_paid_twice(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    led.set("trial:materials", None)
    c.cfg["trials"] = {"body": "ast_m_0119", "materials": LIVE["trials"]["materials"]}
    order, stand, apply = [], w.stand, w._apply
    w.stand = lambda b: (order.append(b["phase"]), stand(b))[1]
    w._apply = lambda a: (order.append(a["commodity"]) if a.get("commodity") in SPEC["vessel"]["materials"] else None, apply(a))[1]
    e = finish(c, led)
    assert e.get("done") and not e.get("lost") and order.count("powered_descent") == 1
    assert order.index("powered_descent") < min(order.index(x) for x in SPEC["vessel"]["materials"])


def test_the_present_ship_keeps_its_landing_program():
    from company import planners as P
    old = next(x for x in LIVE["expeditions"] if x["name"] == "ast-mine-5")
    assert P.descent_program(old, KNOWN) == (P.MICRO, P.MICRO_SRC) and P.descent_program(SPEC, KNOWN) == (P.GENTLE, P.GENTLE_SRC)


@pytest.mark.parametrize("name,fuel_t,all_land", [("descent_micro_v3", SPEC["least_lh2_t"], True), ("descent_micro_v3", 16.0, True), ("descent_micro_v2", SPEC["least_lh2_t"], False)])
def test_three_engines_of_100_kn_stop_the_ship_from_any_height(monkeypatch, name, fuel_t, all_land):
    """The body's radius and the height the descent starts from are not published."""
    import random
    from types import SimpleNamespace
    from tools import descent as X
    monkeypatch.setattr(X, "STAGE", SimpleNamespace(engines=3, thrust_vac_kn=100.0, isp_vac=lambda: 915.2))
    step, bad = X.twin.load_script(str(X.ROOT / "flight_sw" / f"{name}.py")), 0
    for seed in range(60):
        r = random.Random(seed)
        g, radius = KNOWN[BODY]["gravity_ms2"] * 10 ** r.uniform(-0.3, 0.3), 10 ** r.uniform(1.9, 3.7)
        body = X.Body("ast", g, radius, r.uniform(-0.8, 0.8) * math.sqrt(g * radius))
        out = X.fly(step, X.Case(payload_t=39.65, fuel_t=fuel_t, dry_t=SHIP.dry, alt_m=100_000.0 if seed % 2 else r.uniform(300.0, 20_000.0), thrust=r.uniform(0.99, 1.01), thrust_known=seed % 3 > 0,
                                 dvr_ms=r.uniform(-2.0, 2.0), dvt_ms=r.uniform(-2.0, 2.0), slope_deg=r.uniform(0.0, 40.0), boulders=r.random(), body=body))
        bad += not out["ok"]
        assert not all_land or out["used_t"] <= 2.4, out
    assert (bad == 0) is all_land, bad


def test_the_one_paid_landing_counts_for_every_body(tmp_path, monkeypatch):
    w, c, led = world(tmp_path, monkeypatch, 157_500)
    led.set("stand_tries", {f"descent@{SHIP.blueprint}/site:ast_c_0059:0.0:0.0/40:abc": 1})
    run(c, 120)
    assert not [x for x in getattr(w, "asked", []) if x["phase"] == "powered_descent"] and not led.get("mission_spend")
