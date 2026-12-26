"""May a ship leave an asteroid? The ascent program against the published rules on bodies of unknown size, and the trial that asks the question once."""
import copy
import json
import math
import random
from pathlib import Path

import pytest

from company import designs as D, mine as P, trials as T
from tests.test_trials import ALL, World
from tools import twin

Q, NODE = ALL["take_off"], f"site:{ALL['take_off']['body']}:0:0"
LIFT = twin.load_script(Path(T.__file__).resolve().parents[1] / f"flight_sw/{T.LIFT}.py")
STEP = .5


def climb(g=2.88e-4, radius=600.0, mass=170.0, rot=.05, thrust=1.0, target=15_000.0, known=True, kn=5.0, n=4, fuel=140.0, limit_s=2400.0):
    """The published ascent (docs physics 4.1 to 4.3) for a body without air: (seconds, tonnes used, eccentricity) when the engine is off in a valid orbit, else None."""
    mu, ve, lowest, high = g * radius ** 2, 473.2 * 9.80665, 5000.0, 4 * max(target, 15_000.0)
    r, vr, vt, m, t, mem, tank = radius, 0.0, rot, mass * 1000.0, 0.0, {}, fuel * 1000.0
    while t < limit_s:
        shown = n * kn * (thrust if known else 1.0)
        cmd = LIFT({"phase": "ascent", "t": t, "alt_m": r - radius, "r_m": r, "body_radius_m": radius, "body_mu_m3_s2": mu, "local_g_ms2": mu / r ** 2, "rot_vel_ms": rot, "target_alt_m": target,
                    "v_radial_ms": vr, "v_tangential_ms": vt, "mass_t": m / 1000, "stage_fuel_t": tank / 1000, "engine_count": n, "min_throttle": .32, "max_thrust_kn": shown,
                    "single_engine_thrust_kn": shown / n}, mem)
        pitch, k = cmd["pitch_deg"], cmd.get("active_engines", n)
        assert -90 <= pitch <= 90 and 1 <= k <= n and (cmd["throttle"] == 0 or .32 <= cmd["throttle"] <= 1)
        f = n * kn * 1000 * thrust * cmd["throttle"] * k / n if tank > 0 else 0.0
        e = math.sqrt(max(0.0, 1 + 2 * (.5 * (vr ** 2 + vt ** 2) - mu / r) * (r * vt) ** 2 / mu ** 2))
        inv = 2 / r - (vr ** 2 + vt ** 2) / mu
        if f == 0 and inv > 0 and e < .22 and (1 - e) / inv - radius >= lowest and (1 + e) / inv - radius < high:
            return t, fuel - tank / 1000, e
        fr, ft = f * math.sin(math.radians(pitch)), f * math.cos(math.radians(pitch))
        d = lambda s: (s[1], fr / m - mu / s[0] ** 2 + s[2] ** 2 / s[0], ft / m - s[1] * s[2] / s[0])
        y = (r, vr, vt)
        k1 = d(y); k2 = d([a + STEP / 2 * b for a, b in zip(y, k1)]); k3 = d([a + STEP / 2 * b for a, b in zip(y, k2)]); k4 = d([a + STEP * b for a, b in zip(y, k3)])
        r, vr, vt = [a + STEP / 6 * (p + 2 * q + 2 * s + u) for a, p, q, s, u in zip(y, k1, k2, k3, k4)]
        used = min(tank, f / ve * STEP)
        tank, m, t = tank - used, m - used, t + STEP
        if r < radius:
            r, vr = radius, max(0.0, vr)
    return None


@pytest.mark.parametrize("radius", [100, 200, 350, 600, 1000, 2000])
@pytest.mark.parametrize("thrust, known", [(1.0, True), (.99, False), (1.01, False)])
def test_the_ship_reaches_an_orbit_with_its_engine_off(radius, thrust, known):
    t, used, e = climb(radius=radius, thrust=thrust, known=known)
    assert t < 1200 and used < 4 and e < .22


def test_most_ships_and_bodies_within_what_is_not_known():
    rnd, bad = random.Random(7), []
    for i in range(300):
        g, radius = 10 ** rnd.uniform(-4, -2.5), 10 ** rnd.uniform(2, 3.5)
        case = dict(g=g, radius=radius, mass=rnd.uniform(130, 265), rot=rnd.uniform(0, .7) * math.sqrt(g * radius), thrust=rnd.uniform(.99, 1.01), known=rnd.random() < .5,
                    target=rnd.choice([350.0, 15_000.0, 25_000.0, 50_000.0, 100_000.0]))
        if climb(**case) is None:
            bad.append(case)
    assert len(bad) <= 9, bad[:3]                             # 3 in 100


# ---- the trial
class Mine(World):
    def __init__(self, spec, say):
        super().__init__(spec, say)
        self.flight_sw = {T.GENTLE: {"id": "g"}}

    def happen(self):
        for state, acts in list(self.sent.values()):
            for a in acts if state == "done" else ():
                if a["kind"] == "upload_flight_software":
                    self.flight_sw[a["name"]] = {"id": "l"}
                if a["kind"] == "build_assembly" and self.asm(a["label"]) is None and not self.landed:
                    self.assemblies.append({"assembly_id": "s1", "label": a["label"], "node_id": NODE})
                if a["kind"] == "launch_transit" and not self.landed:
                    self.asm(T.TAKE_OFF)["in_transit"], self.landed = True, True
                if a["kind"] == "set_policy" and a["extract_target"] == "water_ice":
                    for c, t in (("lh2", 1.6), ("lox", 12.8)):
                        self.inv[NODE][c] = self.stock(NODE, c) + t

    def run(self, ticks, each=lambda w: None):
        return super().run(ticks, lambda w: (w.happen(), each(w)))


HOME = {"orbital_elements": {"a": 1.1087, "e": 0.1495, "inc_deg": 10.48, "lon_asc_node_deg": 351.89, "arg_periapsis_deg": 98.05, "mean_anomaly_0_deg": 11.86, "period_hours": 10233.0642, "parent": "sun"}, "gravity_ms2": 2.88e-4}
NEAR = {"orbital_elements": {"a": 1.1306, "e": 0.3132, "inc_deg": 8.35, "lon_asc_node_deg": 4.68, "arg_periapsis_deg": 30.68, "mean_anomaly_0_deg": 133.9, "period_hours": 10538.71, "parent": "sun"}, "gravity_ms2": 2.84e-4}      # both as the server gives them
FAR = {"orbital_elements": dict(NEAR["orbital_elements"], a=9.0, period_hours=236_700.0), "gravity_ms2": 3e-4}


def world(lh2=43.0, lox=210.0, parts=11_800.0, avionics=13_000.0, ice="done", design=True, near=True, **say):
    w = Mine(copy.deepcopy(ALL), say)
    for n in ALL:
        if n not in ("body", "take_off"):
            w.set(f"trial:{n}", {"phase": "done" if n != "replicate_ice" else ice, "at": 169_900, "tries": 0, "log": [[0, "fill", {}]]})
    w.landed, w.tick = False, 169_950
    w.blueprints.update({Q["ship"]: {"id": "bp-h"}} if design else {})
    w.discovered = {Q["body"]: HOME, Q["to"][0]: NEAR if near else FAR}
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics, "lh2": lh2, "lox": lox}
    w.assemblies.append({"assembly_id": "m1", "label": "mn-parts-f-38", "node_id": NODE, "unit_count": 9, "health": 1.0})
    w.assemblies += [{"assembly_id": f"o{i}", "label": "mn-bank-1", "node_id": f"site:{b}:0:0"} for i, b in enumerate(Q["to"])]
    w.assemblies += [{"assembly_id": f"d{i}", "label": f"{T.ICE_DRILL}{i}", "node_id": NODE} for i in (1, 2)]
    return w


state = lambda w: w.get("trial:take_off") or {"phase": "start"}
kinds = lambda w: [a["kind"] for _, acts in w.sent.values() for a in acts]


def test_one_ship_is_built_filled_and_launched_once():
    w = world().run(60)
    assert kinds(w) == ["upload_flight_software", "build_assembly", "bind_flight_software", "bind_flight_software", "refuel_assembly", "launch_transit"]
    go, = w.acts("launch_transit")
    assert go["target_body"] == Q["to"][0] and go["assembly_id"] == T.TAKE_OFF and "cargo" not in go and "kits" not in go and go["target_lat_deg"] == Q["lat"]
    fuel, = w.acts("refuel_assembly")
    assert fuel["lh2_tonnes"] <= Q["full"]["lh2"] and fuel["lox_tonnes"] == pytest.approx(6 * fuel["lh2_tonnes"], abs=.1)
    assert state(w)["phase"] == "fly"
    w.asm(T.TAKE_OFF).update(in_transit=False, node_id=f"site:{Q['to'][0]}:20:0")
    n = len(w.run(3).sent)
    assert state(w)["phase"] == "done" and Q["to"][0] in state(w)["end"] and len(w.run(50).sent) == n


def test_a_lost_ship_is_said():
    w = world().run(60)
    w.assemblies.remove(w.asm(T.TAKE_OFF))
    assert state(w.run(2))["end"] == "lost"


@pytest.mark.parametrize("why", [dict(ice="fill"), dict(parts=8010.0), dict(avionics=2001.0)])
def test_it_waits(why):
    assert not world(**why).run(30).sent


def test_no_design_ends_it():
    w = world(design=False).run(5)
    assert state(w)["phase"] == "done" and not w.sent


def test_too_little_fuel_starts_our_own_drills_and_they_stop_again():
    w = world(lh2=5.0, lox=40.0).run(80)
    assert [(a["assembly_id"], a["extract_target"]) for a in w.acts("set_policy")] == [(f"{T.ICE_DRILL}{i}", o) for o in ("water_ice", T.ICE_IDLE) for i in (1, 2)]
    assert state(w)["phase"] == "fly" and len(w.acts("launch_transit")) == 1


@pytest.mark.parametrize("left", [16.0, 20.0, 25.0])
def test_what_the_seed_leaves_is_filled_up_again_and_then_it_flies(left):
    w = world(lh2=left, lox=6.2 * left).run(80)               # with this little no flight may be in reach, and it would only boil away
    assert [a["extract_target"] for a in w.acts("set_policy")] == ["water_ice"] * 2 + [T.ICE_IDLE] * 2
    fuel, = w.acts("refuel_assembly")
    assert fuel["lh2_tonnes"] >= Q["least_lh2_t"] and state(w)["phase"] == "fly" and len(w.acts("launch_transit")) == 1


def test_no_flight_no_fuel_and_it_gives_up():
    w = world(near=False).run(Q["give_up_ticks"] + 30)
    assert state(w)["phase"] == "done" and not w.acts("refuel_assembly") and not w.acts("launch_transit")


def test_drills_that_dig_for_it_stop_when_it_gives_up_and_a_refused_stop_is_repeated():
    w = world(lh2=5.0, lox=40.0, near=False).run(Q["give_up_ticks"] - 5)
    assert {a["extract_target"] for a in w.acts("set_policy")} == {"water_ice"}
    w.say = {"set_policy": "failed"}
    w.run(9)
    assert state(w)["phase"] == "stop"
    w.say = {}
    w.run(3)
    assert state(w)["phase"] == "done" and w.sent[max((k for k in w.sent if T.ICE_IDLE in k), key=lambda k: int(k.split("-")[-1]))][0] == "done"


def test_an_order_without_an_answer_goes_out_again_as_it_was():
    for kind, field in (("refuel_assembly", "lh2_tonnes"), ("launch_transit", "tof_hours")):
        w, seen = world(**{kind: "unresolved"}), set()

        def each(w):
            seen.update(json.dumps(a) for a in w.acts(kind))
            w.inv[NODE]["lh2"] -= .2                          # it boils off meanwhile
            w.inv[NODE]["lox"] -= 1.2
        w.run(60, each)
        assert len(seen) == 1, kind


def test_three_refusals_are_the_answer():
    w = world(launch_transit="failed").run(200)
    assert len(w.acts("launch_transit")) == 3 and state(w)["phase"] == "done" and len(state(w)["log"]) == 3


@pytest.mark.parametrize("kind", ["build_assembly", "upload_flight_software", "bind_flight_software", "refuel_assembly"])
def test_a_refusal_on_the_way_ends_it_without_a_launch(kind):
    w = world(**{kind: "failed"}).run(200)
    assert state(w)["phase"] == "done" and not w.acts("launch_transit") and len(w.sent) < 12


@pytest.mark.parametrize("kind", ["build_assembly", "refuel_assembly", "launch_transit", "bind_flight_software"])
def test_nothing_goes_twice_while_an_answer_is_late(kind):
    w = world(**{kind: "unresolved"}).run(40)
    assert len(w.acts(kind)) == (2 if kind.startswith("bind") else 1) and state(w)["phase"] != "done"
    w.say = {}
    w.run(40)
    assert state(w)["phase"] == "fly" and len(w.acts("launch_transit")) == 1


def test_the_flight_leaves_hydrogen_for_the_landing():
    w = world()
    dv, hours, body = T.Trials.flight(w, Q, {"lh2": 34.0, "lox": 204.0})
    need = 27 * math.expm1(1.05 * dv / T.SHIP_VE)
    assert 34 - .143 * need >= .1 * math.exp(T.LH2_FADE * hours / 8.64) and need < 238
    assert T.Trials.flight(w, Q, {"lh2": 1.0, "lox": 6.0}) is None


def test_no_flight_to_a_body_where_no_mine_of_ours_stands():
    w = world()
    w.assemblies = [a for a in w.assemblies if Q["to"][0] not in a["node_id"]]
    assert T.Trials.flight(w, Q, {"lh2": 34.0, "lox": 204.0}) is None
    w.run(Q["give_up_ticks"] + 30)
    assert not w.acts("launch_transit") and not w.acts("refuel_assembly")


def test_only_our_own_bodies_and_no_label_of_another_planner():
    ours = {"ast_c_0072", "ast_m_0119", "ast_c_0059", "ast_s_0092", "ast_s_0030"}
    assert set(Q["to"]) <= ours and Q["body"] == ALL["replicate_ice"]["body"] and Q["ship"] == T.HYDROGEN["name"] and not T.HYDROGEN.get("vacuum_only")
    assert not P.LABEL.match(T.TAKE_OFF) and not any(T.TAKE_OFF.startswith(x["prefix"] + "-") for x in D.STATIONS.values()) and T.TAKE_OFF not in (T.OWN_SHIP, T.OWN_YARD, T.SHIP)
