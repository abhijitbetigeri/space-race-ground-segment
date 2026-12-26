"""The second ship from a mine: its cooler is bound before it is filled and runs all the way. Pass and fail are fixed here, before the flight."""
import pytest

from company import trials as T
from tests.test_trials import ALL, World

Q = {k: x for k, x in ALL["take_off_2"].items() if k != "off"}
NODE, SHIP, DRILL, STACK = f"site:{Q['body']}:0:0", T.COLD_FLIGHT, Q["drill"], Q["stack"]
HOME = {"orbital_elements": {"a": 1.348, "arg_periapsis_deg": 134.07, "e": 0.212, "inc_deg": 4.19, "lon_asc_node_deg": 289.99, "mean_anomaly_0_deg": 53.2, "parent": "sun", "period_hours": 13719.9307584313}, "gravity_ms2": 0.0002679159162965901}
THERE = {"orbital_elements": {"a": 1.1797, "arg_periapsis_deg": 122.05, "e": 0.1438, "inc_deg": 6.06, "lon_asc_node_deg": 257.51, "mean_anomaly_0_deg": 126.01, "parent": "sun", "period_hours": 11232.586818536009}, "gravity_ms2": 0.0002056218279398448}


class Mine(World):
    """Orders work after one tick; the two lent machines make fuel; the ship loses hydrogen without its cooler."""
    cooler, leak, landed = 8.0, 0.0, None

    def happen(self):
        for key, (state_, acts) in list(self.sent.items()):
            for a in acts if state_ == "done" and key not in self.seen else ():
                k, x = a["kind"], self.asm(a.get("assembly_id") or a.get("label"))
                if k == "design_parametric_vehicle":
                    self.blueprints[a["name"]] = {"id": "bp-" + a["name"], "dry_mass_t": 27.5}
                if k == "upload_site_autonomy":
                    self.site_sw[a["name"]] = {"id": a["name"]}
                if k == "build_assembly" and x is None:
                    self.assemblies.append({"assembly_id": a["label"], "label": a["label"], "node_id": NODE, "fuel_lh2_t": 0.0, "fuel_lox_t": 0.0, "health": 1.0, "hardware": {"cryocooler_kw_cmd": 0.0, "bus_temp_k": 300.0}})
                if k == "bind_site_autonomy":
                    self.asm(a["assembly_id"])["site_autonomy_program_id"] = a["program_id"]
                if k == "set_policy":
                    x["policy"] = a
                if k == "refuel_assembly":
                    x.update(fuel_lh2_t=x["fuel_lh2_t"] + a["lh2_tonnes"], fuel_lox_t=x["fuel_lox_t"] + a["lox_tonnes"])
                    self.inv[NODE]["lh2"] -= a["lh2_tonnes"]
                    self.inv[NODE]["lox"] -= a["lox_tonnes"]
                if k == "launch_transit":
                    x.update(in_transit=True, fuel_lh2_t=1.0)
            self.seen.add(key)
        ship = self.asm(SHIP)
        if ship:
            ship["hardware"]["cryocooler_kw_cmd"] = self.cooler if ship.get("site_autonomy_program_id") == T.COLD_SW and ship["fuel_lh2_t"] > 0 else 0.0
            ship["fuel_lh2_t"] = max(0.0, ship["fuel_lh2_t"] - self.leak)
        if all((self.asm(x) or {}).get("site_autonomy_program_id") == Q["keeper"] for x in (DRILL, STACK)):
            for c, t in (("lh2", .4), ("lox", 3.2)):
                self.inv[NODE][c] = self.stock(NODE, c) + t

    def run(self, ticks, each=lambda w: None):
        return super().run(ticks, lambda w: (w.happen(), each(w)))


def world(pair="holds: 8.0 kW keep 1.40 t", tick=171_420, **say):
    w = Mine({"body": "x", "designs_2": True, "cold_pair": dict(ALL["cold_pair"], off=False), "take_off_2": dict(Q)}, say)
    w.tick, w.seen, w.discovered = tick, set(), {Q["body"]: HOME, Q["to"][0]: THERE}
    w.flight_sw, w.site_sw = {T.GENTLE: {"id": "g"}, T.LIFT: {"id": "l"}}, {Q["keeper"]: {"id": Q["keeper"]}}
    w.inv[NODE] = {"structural_parts": 6_366.0, "avionics": 13_835.0}
    w.assemblies = [{"assembly_id": x, "label": x, "node_id": n, "unit_count": 1, "health": 1.0, "site_autonomy_program_id": "own"}
                    for x, n in ((DRILL, NODE), (STACK, NODE), ("mn-bank-s-1", f"site:{Q['to'][0]}:0:0"))]
    w.set("trial:cold_pair", {"phase": "done", "verdict": pair, "log": []} if pair else {"phase": "watch", "asked": 1, "at": tick, "log": [[tick] + [1.0] * 8]})
    return w


state = lambda w: w.get("trial:take_off_2") or {"phase": "start"}
order = lambda w, kind: next(i for i, (_, acts) in enumerate(w.sent.values()) if any(a["kind"] == kind for a in acts))


def land(w, node=f"site:{Q['to'][0]}:20:0"):
    w.asm(SHIP).update(in_transit=False, node_id=node)


def test_the_cooler_is_bound_with_the_build_and_the_ship_passes_when_it_lands_with_hydrogen():
    w = world().run(120)
    assert state(w)["phase"] == "fly" and len(w.acts("launch_transit")) == len(w.acts("build_assembly")) == len(w.acts("refuel_assembly")) == 1
    built = next(acts for _, acts in w.sent.values() if any(a["kind"] == "build_assembly" for a in acts))
    assert [(a["kind"], a.get("program_id")) for a in built][1] == ("bind_site_autonomy", T.COLD_SW) and order(w, "build_assembly") < order(w, "refuel_assembly") < order(w, "launch_transit")
    go, fuel = w.acts("launch_transit")[0], w.acts("refuel_assembly")[0]
    assert go["target_body"] == Q["to"][0] and go["assembly_id"] == SHIP and "kits" not in go and fuel["lox_tonnes"] == pytest.approx(6 * fuel["lh2_tonnes"], abs=.1)
    w.run(230)
    land(w)
    st = state(w.run(2))
    assert st["phase"] == "done" and st["verdict"].startswith("passes: hydrogen 1.000 t at first, 1.000, 1.000, 1.000 t after 50, 100, 200 ticks") and len(st["seen"]) < 40


@pytest.mark.parametrize("how", ["dry", "elsewhere", "lost"])
def test_what_fails(how):
    w = world().run(120)
    w.leak = 0.005 if how == "dry" else 0.0                    # as to-1
    w.run(230)
    if how == "lost":
        w.assemblies.remove(w.asm(SHIP))
    else:
        land(w, *([] if how == "dry" else [NODE]))
    assert state(w.run(2))["verdict"].startswith("fails")


def test_the_limits_of_the_verdict():
    rows = lambda h: [[10 * i, x, 8.0, 280.0, 1.0] for i, x in enumerate(h)]
    v = lambda h, end="site:ast_c_0167:20:0": T.flight_verdict(rows(h), end, Q["to"])
    assert v([.5] * 25).startswith("passes") and v([1.0] + [.25] * 24).startswith("passes") and v([.24] + [.2] * 24).startswith("passes")
    assert v([.5] * 5 + [.1] * 20).startswith("fails") and v([.24] + [.18] * 24).startswith("fails") and v([.5] * 25, "lost").startswith("fails") and v([]).startswith("not shown")


@pytest.mark.parametrize("pair, why", [("does not hold: 8.0 kW keep 0.10 t", "not shown to hold"), ("not shown: too few readings", "not shown to hold")])
def test_without_a_cooler_that_holds_it_is_never_filled(pair, why):
    w = world(pair).run(150)
    assert state(w)["phase"] == "done" and why in state(w)["why"] and not w.acts("refuel_assembly") and not w.acts("launch_transit") and not w.acts("set_policy")


def test_it_is_built_while_the_pair_still_runs_and_waits_for_the_verdict():
    w = world(None)
    w.t._cold_pair, w.site_sw[T.COLD_SW] = lambda v, spec, st: st, {"id": T.COLD_SW}
    w.run(80)
    assert w.acts("build_assembly") and state(w)["phase"] == "fuel" and not w.acts("set_policy") and not w.acts("refuel_assembly")
    w.set("trial:cold_pair", {"phase": "done", "verdict": "holds: 8.0 kW keep 1.40 t", "log": []})
    assert state(w.run(60))["phase"] == "fly"


def test_a_cooler_that_does_not_run_keeps_it_on_the_ground():
    w = world()
    w.cooler = 0.0
    w.run(200)
    assert state(w)["phase"] == "done" and "does not run" in state(w)["why"] and not w.acts("launch_transit")


def test_its_two_machines_are_lent_only_while_it_is_filled_and_nothing_else_is_touched():
    w, seen = world(), {}
    w.run(120, lambda w: seen.setdefault(state(w)["phase"], (T.lent(w.cfg, w), T.oxygen_kept(w.cfg, w))))
    assert seen["fuel"] == ({Q["body"]: [DRILL, STACK]}, {Q["body"]}) and T.lent(w.cfg, w) == {} and T.oxygen_kept(w.cfg, w) == set() and seen["start"] == ({}, set())
    assert {a.get("assembly_id") or a.get("label") for _, acts in w.sent.values() for a in acts if a["kind"] not in ("design_parametric_vehicle", "upload_site_autonomy")} == {SHIP, DRILL, STACK}


def test_no_flight_in_reach_gives_up_and_too_little_in_store_waits():
    w = world(tick=172_150).run(Q["give_up_ticks"] + 60)       # 10 km/s by now
    assert state(w)["phase"] == "done" and not w.acts("launch_transit") and not w.acts("refuel_assembly")
    w = world()
    w.inv[NODE]["structural_parts"] = Q["keep_parts_t"] + 50
    assert not w.run(30).acts("build_assembly")
    assert not world(tick=Q["from_tick"] - 30).run(29).acts("build_assembly")


@pytest.mark.parametrize("kind", ["design_parametric_vehicle", "upload_site_autonomy", "bind_site_autonomy", "bind_flight_software", "set_policy", "refuel_assembly", "launch_transit"])
def test_a_refusal_ends_it(kind):
    w = world(**{kind: "failed"}).run(600)
    n = len(w.sent)
    assert state(w)["phase"] == "done" and "verdict" not in state(w) and len(w.run(100).sent) == n


def test_the_program_is_sent_by_one_trial_only():
    w = world()
    w.set("trial:cold_pair", {"phase": "start", "asked": w.tick, "at": w.tick, "log": []})
    w.t._cold_pair = lambda v, spec, st: st
    assert not w.run(30).acts("upload_site_autonomy")
    w.set("trial:cold_pair", {"phase": "done", "asked": 1, "log": []})       # refused there: it tries for itself
    assert w.run(5).acts("upload_site_autonomy")


def test_the_power_is_enough_at_the_farthest_point_and_a_load_needs_more_fuel():
    far = 1.63                                                # AU, the aphelion of ast_c_0081; the target stays within 1.35
    assert T.DESIGNS_2[0]["solar_area_m2"] * 0.32 / far ** 2 - 4.0 > 8.0
    w = world()
    w.blueprints[Q["ship"]] = {"dry_mass_t": 27.5}
    fits = lambda t, **k: T.Trials.flight(w, dict(Q, tof_hours=[2000, 12001, 200], **k), {"lh2": t, "lox": 6 * t}) is not None      # at 171,420 only the long flight is open
    assert fits(9.0) and not fits(9.0, payload_t=36.5) and fits(16.0, payload_t=36.5)


MINE = f"site:{Q['body']}:0:0"


def dusty(w, fall, at=3, only=("mn-ore-s-15", "mn-smelt-s-12")):
    """Runs to the take-off and lets the dust fall on the machines `at` ticks after it."""
    def each(w):
        left = state(w).get("left")
        if left and w.tick - left == at:
            for x in only:
                w.asm(x)["health"] -= fall
    return w.run(150, each)


def test_the_dust_of_the_take_off_is_measured():
    st = state(dusty(world(), 0.026))
    assert st["phase"] == "fly" and st["dust"].startswith("without a pad: 2 of 2 machines lost more than 0.5%; mean loss 2.60%, by unit 2.60%, worst 2.60%") and set(st["low"]) == {DRILL, STACK}
    assert state(dusty(world(), 0.0004))["dust"].startswith("without a pad: 0 of 2")


def test_a_repair_after_the_dust_hides_nothing_and_one_before_it_is_told():
    w = world()
    def each(w):
        left = state(w).get("left")
        if left and w.tick - left in (3, 5):
            w.asm(DRILL)["health"] = 0.97 if w.tick - left == 3 else 1.0
    assert state(w.run(150, each))["dust"].startswith("without a pad: 1 of 2 machines")
    assert "1 repaired, 1 gone" in T.dust_verdict({"a": [.9, 1], "b": [.9, 1], "c": [.9, 3]}, {"a": [1.0, 1], "c": [.8, 3]}, False)
    assert "by unit 7.50%" in T.dust_verdict({"a": [.9, 1], "c": [.9, 3]}, {"a": [.9, 1], "c": [.8, 3]}, True)
    assert T.dust_verdict({"a": [.9, 1]}, {}, True).startswith("not shown, with a pad")


def test_a_ship_lost_at_once_still_leaves_a_dust_reading():
    w = world()
    w.run(150, lambda w: w.assemblies.remove(w.asm(SHIP)) if w.asm(SHIP) and state(w).get("left") and w.tick - state(w)["left"] == 2 else None)
    assert state(w)["phase"] == "done" and state(w)["dust"].startswith("without a pad: 0 of 2") and state(w)["end"] == "lost"


def test_it_waits_for_the_pad_but_not_for_long():
    start = 170_960                                          # while the short flight of about 3,600 hours is open
    def go(pad_at, tick=start):
        w = world(tick=tick)
        w.cfg["trials"]["take_off_2"]["from_tick"] = tick
        w.cfg["trials"]["launch_site"] = {"body": Q["body"]}
        w.t._launch_site = lambda v, spec, st: st
        w.run(200, lambda w: w.assemblies.append({"assembly_id": "p", "label": T.PAD_LABEL, "node_id": MINE, "health": 1.0, "unit_count": 1}) if w.tick == pad_at else None)
        return state(w), next(k for k in w.sent if k.endswith("-make"))
    st, _ = go(start + 30)
    assert start + 30 <= st["made"] < start + 40 and st["dust"].startswith("with a pad")
    st, _ = go(None)
    assert start + T.PAD_WAIT <= st["made"] < start + T.PAD_WAIT + 5 and st["dust"].startswith("without a pad")
    assert "launch_site" in ALL or state(world(tick=Q["from_tick"]).run(200))["made"] < Q["from_tick"] + 20


def test_the_short_flight_is_the_one_it_takes_and_it_waits_for_it():
    """Built and filled early: nothing leaves at 170,650, when only flights of 7,000 hours and more are cheap; it leaves by 171,000 and is there by about 171,400."""
    w = world(tick=170_650).run(420)
    go, st = w.acts("launch_transit"), state(w)
    assert len(go) == 1 and 170_880 <= st["left"] <= 171_000 and go[0]["tof_hours"] <= 5000 and st["left"] + go[0]["tof_hours"] / 8.64 < 171_420
    assert w.acts("refuel_assembly") and len(w.acts("build_assembly")) == 1
