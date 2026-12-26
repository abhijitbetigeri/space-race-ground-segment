"""Ships that carry a mine kit from a mine to a body nobody digs. None is filled without a cooler that was seen to hold, one is filled at a time,
the repair stock stays, and after a take-off that does too much harm no other leaves."""
import json
from pathlib import Path

import pytest

from company import trials as T
from company.mine import LABEL
from tests.test_trials import ALL, R, World

Q = json.loads((Path(__file__).parent / "fixtures/colony-three.json").read_text())         # three ships with a body each, as they were set on 24 December
SITE = {k: x for k, x in ALL["launch_site"].items() if k != "off"}
FIX = json.loads((Path(__file__).parent / "fixtures/colony-bodies.json").read_text())      # orbits and ore as the scans gave them, tick 170,2xx
NODE = f"site:{Q['body']}:0:0"
NAMES = [s["label"] for s in Q["ships"]]


class Mine(World):
    """Stands for the server: orders work at the next tick, the borrowed groups make hydrogen while one digs ice and the other splits it, tanks and store lose
    hydrogen, and a ship is filled only if its tank then has the mix the real server asks for."""
    rate, harm, cooler, packs, mixed = 40.0, 0.026, 8.0, True, 0

    def kit(self, label):
        return next((k for k in self.kits if k["label"] == label), None)

    def send(self, *, key, actions, **k):
        assert not k.get("cost") and (key not in self.sent or self.sent[key][0] == "unresolved" and self.sent[key][1] == actions), key
        a = actions[0]
        state = "failed" if a.get("packed") and not self.packs else self.say.get(a["kind"], "done")
        if state == "done" and a["kind"] == "refuel_assembly":
            assert all(0 <= a[f"{c}_tonnes"] <= self.stock(NODE, c) for c in ("lh2", "lox"))
            o, h = (self.asm(a["assembly_id"])[f"fuel_{c}_t"] + a[f"{c}_tonnes"] for c in ("lox", "lh2"))
            if not 0.840 <= o / (o + h) <= 0.868:
                state, self.mixed = "failed", self.mixed + 1
        self.sent[key] = (state, actions)
        for a in actions if state == "done" else ():
            self.do(a)
        return R(state)

    def do(self, a):
        k, x = a["kind"], self.asm(a.get("assembly_id") or a.get("label"))
        inv = self.inv[NODE]
        if k == "build_assembly":
            parts = 93.5 if a["blueprint_id"] == Q["ship"] else 11.0
            inv["structural_parts"] -= parts
            if a.get("packed"):
                self.kits.append({"id": "kit-" + a["label"], "label": a["label"], "node_id": NODE})
            else:
                self.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": NODE, "unit_count": 1, "health": 1.0, "fuel_lh2_t": 0.0, "fuel_lox_t": 0.0, "hardware": {"bus_temp_k": 290.0}})
        if k == "repack_assembly":
            self.assemblies.remove(x)
            self.kits.append({"id": "kit-" + x["label"], "label": x["label"], "node_id": NODE})
        if k == "bind_site_autonomy":
            x["site_autonomy_program_id"] = a["program_id"]
        if k == "set_policy":
            x["policy"] = a
        if k == "refuel_assembly":
            for c in ("lh2", "lox"):
                x[f"fuel_{c}_t"] += a[f"{c}_tonnes"]
                inv[c] -= a[f"{c}_tonnes"]
            assert x["fuel_lh2_t"] + x["fuel_lox_t"] <= 1290.0
        if k == "launch_transit":
            assert [self.kit(n["label"]) for n in self.kits if n["id"] in a["kits"]]
            self.kits = [n for n in self.kits if n["id"] not in a["kits"]]
            inv["structural_parts"] -= a["cargo"]["structural_parts"]
            x.update(in_transit=True, fuel_lh2_t=0.6, left=self.tick)
            for m in self.assemblies:
                if m["label"].startswith("mn-") and m["node_id"] == NODE:
                    m["health"] *= 1 - self.harm

    def pass_(self):
        inv, digs = self.inv[NODE], self.asm(Q["drill"]).get("policy", {}).get("extract_target") == "water_ice" and self.asm(Q["stack"]).get("policy", {}).get("recipe") == "electrolyze_ice"
        inv["lh2"] = inv["lh2"] * 0.9885 + self.rate * digs
        inv["lox"] += 8 * self.rate * digs
        for a in self.assemblies:
            if a["label"] in NAMES and not a.get("in_transit"):
                a["fuel_lh2_t"] *= 0.9925
                a["hardware"]["cryocooler_kw_cmd"] = self.cooler if a["fuel_lh2_t"] > 0 and a.get("site_autonomy_program_id") == T.DEEP_SW else 0.0


def world(tick=171_480, pair="holds: 8.0 kW keep 1.40 t", site=None, parts=4_894.0, **say):
    w = Mine({"body": "x", "cold_pair": ALL["cold_pair"], "launch_site": SITE, "hull": True, "colony": dict(Q)}, say)
    w.tick, w.discovered = tick, json.loads(json.dumps(FIX))
    w.blueprints = {Q["ship"]: {"dry_mass_t": 111.0, "fab_parts_t": 93.5, "fab_avionics_t": 1.6, "power_gen_solar_kw": 456.0, "vacuum_only": False}, Q["kit"]: {}}
    w.flight_sw, w.site_sw = {T.GENTLE: {}, T.LIFT: {}}, {T.DEEP_SW: {"id": T.DEEP_SW}}
    w.inv[NODE] = {"structural_parts": parts, "avionics": 13_800.0, "lh2": 40.0, "lox": 300.0}
    w.assemblies = [{"assembly_id": n, "label": n, "node_id": NODE, "unit_count": u, "health": 0.97} for n, u in (("mn-bank-f-27", 4000), ("mn-ore-f-23", 1638), ("mn-ore-s-15", 1), (Q["drill"], 143), (Q["stack"], 583))]
    w.set("trial:cold_pair", {"phase": "done", "verdict": pair} if pair else {"phase": "watch", "at": tick, "log": []})
    w.set("trial:launch_site", dict({"phase": "done", "yard": True, "pad": True, "ice": True}, **(site or {})))
    w.set("trial:hull", {"phase": "done"})
    w.t._cold_pair = w.t._launch_site = w.t._take_off_2 = lambda v, spec, st: st
    return w


run = lambda w, to: w.run(to - w.tick, lambda w: w.pass_())
ships = lambda w: (w.get("trial:colony") or {}).get("ships") or {}
flown = lambda w: [(a["assembly_id"].removeprefix("id-"), a["target_body"]) for a in w.acts("launch_transit")]


def test_three_ships_leave_in_their_windows_with_kit_and_cargo():
    w = run(world(), 172_520)
    assert flown(w) == [(s["label"], s["to"]) for s in Q["ships"]]
    for s, a in zip(Q["ships"], w.acts("launch_transit")):
        assert s["window"][0] <= w.asm(s["label"])["left"] <= s["window"][1] and a["kits"] == [f"kit-ck-{s['label']}"] and a["cargo"] == Q["cargo"]
        assert ships(w)[s["label"]]["fell"] == dict.fromkeys(("mn-bank-f-27", "mn-ore-f-23", Q["drill"], Q["stack"]), 0.026)       # what each take-off did to the main groups
    assert Q["cargo"]["structural_parts"] + Q["cargo"]["avionics"] + 15.35 <= Q["payload_t"]
    assert w.inv[NODE]["structural_parts"] > Q["keep_parts_t"] and len(w.acts("refuel_assembly")) < 120
    assert w.asm(Q["drill"])["policy"]["extract_target"] == T.ICE_IDLE and T.lent(w.cfg, w) == {} and w.mixed == 0
    assert {a["assembly_id"] for a in w.acts("set_policy")} == {Q["drill"], Q["stack"]}
    assert not any(LABEL.match(n) for n in (*NAMES, *(f"ck-{n}" for n in NAMES)))


@pytest.mark.parametrize("pair", ["does not hold: 8.0 kW keep 0.10 t", "not shown: too few readings", None])
def test_nothing_is_built_or_filled_without_a_cooler_that_holds(pair):
    w = run(world(pair=pair), 172_520)
    assert not w.acts("build_assembly") and not w.acts("refuel_assembly") and not flown(w)


@pytest.mark.parametrize("site", [{"yard": False}, {"ice": False}])
def test_nothing_without_a_yard_or_ice_machines(site):
    assert not run(world(site=site), 172_520).sent


def test_after_a_harmful_take_off_no_other_leaves():
    w = world()
    w.harm = 0.07
    run(w, 172_520)
    assert flown(w) == [("hs-1", "ast_c_0801")] and "7.0%" in w.get("trial:colony")["hold"] and {x["phase"] for n, x in ships(w).items() if n != "hs-1"} == {"done"}


@pytest.mark.parametrize("lost,goes", [(0.05, 3), (0.08, 0)])
def test_the_harm_of_the_test_flight_counts(lost, goes):
    w = world()
    w.cfg["trials"]["take_off_2"] = ALL["take_off_2"]
    w.set("trial:take_off_2", {"phase": "done", "end": "site:ast_c_0167:20.0:0.0", "at": w.tick, "log": [], "dust": "with a pad: ...", "ground": {"before": {"mn-bank-f-27": [1.0, 4000], "mn-ore-s-15": [1.0, 1]}}, "low": {"mn-bank-f-27": [1.0 - lost, 4000], "mn-ore-s-15": [0.1, 1]}})
    assert len(flown(run(w, 172_520))) == goes


def test_a_body_somebody_digs_is_left_out_and_the_others_go():
    w = world()
    ore = w.discovered["ast_m_1013"]["commodity_reserves_t"]
    run(w, 172_000)                                          # the ore goes missing after the ship is built
    w.discovered["ast_m_1013"]["commodity_reserves_t"] = {c: 0.97 * t for c, t in ore.items()}
    run(w, 172_520)
    assert [b for _, b in flown(w)] == ["ast_c_0801", "ast_c_0863"] and "digs" in ships(w)["hs-2"]["why"]


def test_the_repair_stock_stays():
    w = run(world(parts=Q["keep_parts_t"] + 170.0), 172_520)
    assert len(flown(w)) == 1 and w.inv[NODE]["structural_parts"] >= Q["keep_parts_t"]
    assert not run(world(parts=Q["keep_parts_t"] + 100.0), 172_520).acts("build_assembly")


@pytest.mark.parametrize("end,goes", [("site:ast_c_0167:20.0:0.0", 3), ("lost", 0), (None, 0), ("site:ast_c_0081:0.0:0.0", 0)])
def test_the_ships_wait_for_the_test_flight_and_go_only_if_it_landed(end, goes):
    w = world(tick=171_300)
    w.cfg["trials"]["take_off_2"] = ALL["take_off_2"]
    w.set("trial:take_off_2", {"phase": "fly", "at": w.tick, "log": []})
    run(w, 171_400)
    assert not w.sent
    w.set("trial:take_off_2", {"phase": "done", "at": w.tick, "log": [], "end": end, "why": "the cooler did not hold"})
    run(w, 171_885)
    if not goes:                                             # it waits and says so, and the window has not been given up yet
        assert not w.sent and "did not land" in ships(w)["hs-1"]["waits"] and ships(w)["hs-1"]["phase"] == "wait"
    assert len(flown(run(w, 172_520))) == goes


@pytest.mark.parametrize("fact", [{"power_gen_solar_kw": 96.0}, {"vacuum_only": True}, {"dry_mass_t": 125.0}, {"dry_mass_t": None}])
def test_no_ship_is_built_to_another_design_than_the_one_asked_for(fact):
    w = world()
    w.blueprints[Q["ship"]].update(fact)
    run(w, 172_520)
    assert not w.sent and "not the one" in ships(w)["hs-1"]["why"]


def test_nothing_is_built_before_the_hull_is_known_nor_with_the_old_one():
    w = world()
    w.blueprints["hydrogen_ship_1290g"] = w.blueprints.pop(Q["ship"])
    w.t._hull = lambda v, spec, st: st
    w.set("trial:hull", {"phase": "program", "log": []})
    run(w, 171_600)
    assert not w.sent and "hull" in ships(w)["hs-1"]["waits"]
    w.set("trial:hull", {"phase": "done"})
    assert not run(w, 172_520).sent


def test_the_first_order_goes_out_at_tick_171490_and_not_before():
    w = world(tick=171_400)
    run(w, 171_490)
    assert not w.sent
    assert [a["label"] for a in run(w, 171_491).acts("build_assembly")] == ["ck-hs-1"]


def test_a_test_flight_that_was_dropped_from_the_settings_holds_nothing_up():
    w = world()
    w.set("trial:take_off_2", {"phase": "fly", "at": w.tick, "log": []})
    assert "take_off_2" not in w.cfg["trials"] and len(flown(run(w, 172_520))) == 3


@pytest.mark.parametrize("tank,stock,want", [
    ((0, 0), (500, 4000), (184.2, 1105.2)),                  # an empty ship and plenty: full at once
    ((0, 0), (20, 4000), (19.4, 116.4)),                     # little hydrogen: the oxygen follows it
    ((0, 0), (500, 100), (17.32, 97.0)),                     # little oxygen: the hydrogen follows it, at 5.6 to one
    ((180.0, 1105.2), (500, 4000), (4.2, 0.0)),              # a full tank that lost hydrogen gets hydrogen alone
    ((100.0, 1105.2), (0, 4000), None),                      # too much oxygen and no hydrogen to mend it: no order
    ((0, 0), (0, 0), None)])
def test_what_is_added_keeps_the_mix_in_the_tank(tank, stock, want):
    keys = ("lh2", "lox")
    got = T.fill_order(dict(zip(keys, map(float, tank))), dict(zip(keys, map(float, stock))), Q["full"])
    assert got == (want and pytest.approx(dict(zip(keys, want)), abs=.011))


def test_the_two_groups_are_lent_only_while_a_ship_is_filled():
    w, seen = world(), []
    for _ in range(w.tick, 172_520):
        out = T.lent(w.cfg, w)
        n = len(w.acts("set_policy"))
        run(w, w.tick + 1)
        seen.append(bool(out))
        assert out in ({}, {Q["body"]: [Q["drill"], Q["stack"]]}) and (len(w.acts("set_policy")) == n or out and seen[-2])       # at least two looks before
    assert 3 <= sum(seen) < 3 * (Q["fill_ticks"] + 130) and sum(x and not y for x, y in zip(seen, [False] + seen)) == 3


@pytest.mark.parametrize("gone", ["drill", "stack"])
def test_a_missing_group_ends_the_filling(gone):
    w = world()
    w.assemblies.remove(w.asm(Q[gone]))
    w.pass_ = lambda: None
    run(w, 172_520)
    assert not flown(w) and not w.acts("set_policy") and "machine" in ships(w)["hs-1"]["why"]


def test_a_repair_that_takes_the_parts_after_the_kit_stops_the_ship():
    w = run(world(), Q["ships"][0]["window"][0] - Q["lead_ticks"] + 1)
    assert [a["blueprint_id"] for a in w.acts("build_assembly")] == [Q["kit"]]
    w.inv[NODE]["structural_parts"] = Q["keep_parts_t"] + 90.0
    run(w, 172_520)
    assert not [a for a in w.acts("build_assembly") if a["blueprint_id"] == Q["ship"]] and not flown(w)


def test_a_kit_that_is_refused_packed_is_built_and_packed():
    w = world()
    w.packs = False
    assert len(flown(run(w, 172_520))) == 3 and len(w.acts("repack_assembly")) == 3


def test_no_kit_no_ship():
    w = world(repack_assembly="failed")
    w.packs = False
    assert not [a for a in run(w, 172_520).acts("build_assembly") if a["blueprint_id"] == Q["ship"]] and not flown(w)


def test_no_flight_without_a_running_cooler_or_enough_fuel():
    w = world()
    w.cooler = 0.0
    assert not flown(run(w, 172_520))
    w = world()
    w.rate = 0.6
    w.inv[NODE].update(lh2=0.0, lox=0.0)
    assert not flown(run(w, 172_010))                        # the flight is judged by what the tanks show, not by what was ordered


@pytest.mark.parametrize("kind", ["launch_transit", "refuel_assembly", "build_assembly"])
def test_an_order_without_an_answer_goes_out_again_as_it_was_and_only_once_it_counts(kind):
    w = run(world(), 171_700 if kind == "refuel_assembly" else 171_885 if kind == "launch_transit" else 171_481)
    w.say = {kind: "unresolved"}
    run(w, w.tick + 60 if kind != "launch_transit" else 171_930)
    assert sum(s == "unresolved" for s, _ in w.sent.values()) <= 2
    w.say = {}
    run(w, 172_520)
    assert [b for _, b in flown(w)][0] == "ast_c_0801" and len(flown(w)) == len(set(flown(w))) == 3


def test_a_refused_launch_is_tried_three_times():
    w = run(world(launch_transit="failed"), 172_010)
    assert len(flown(w)) == 3 and ships(w)["hs-1"]["phase"] == "done" and "refused" in ships(w)["hs-1"]["why"]


def test_the_end_of_a_flight():
    w = run(world(), 172_300)
    w.asm("hs-1").update(in_transit=False, node_id="site:ast_c_0801:20.0:0.0")
    w.assemblies.remove(w.asm("hs-2"))
    run(w, w.tick + 3)
    assert ships(w)["hs-1"]["verdict"].startswith("passes") and ships(w)["hs-2"]["verdict"].startswith("fails") and ships(w)["hs-2"]["end"] == "lost"


def test_it_is_switched_off_until_somebody_switches_it_on():
    w = world()
    w.cfg["trials"]["colony"] = dict(Q, off=True)
    assert not run(w, 172_520).sent


def test_two_ships_are_never_filled_at_the_same_time():
    w = world()
    w.cfg["trials"]["colony"]["ships"] = [dict(s, window=[171_890 + 5 * i, 172_510]) for i, s in enumerate(Q["ships"])]
    run(w, 172_520)
    order = [a["assembly_id"] for a in w.acts("refuel_assembly")]
    assert len(flown(w)) >= 1 and [x for i, x in enumerate(order) if i == 0 or order[i - 1] != x] == list(dict.fromkeys(order)) and len(set(order)) >= 2
