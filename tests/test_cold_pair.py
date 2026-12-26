"""Does the cooler of a ship keep its hydrogen? Two equal ships side by side at the mine, one with its cooler on. Pass and fail are fixed here."""
import json
import math

import pytest

from company import trials as T
from flight_sw.site_cooler_ship_v1 import step_site as raw
from tests.test_take_off import ALL, NODE, Mine, world as base
from tools import lint_vm

P, SHIP = {k: x for k, x in ALL["cold_pair"].items() if k != "off"}, ALL["cold_pair"]["ship"]
COLD, OTHER = T.COLD_SHIPS


class Pair(Mine):
    """Every ship loses a share of its hydrogen each tick, the cooled one only of what is above `holds`. A program that is bound to a ship runs its cooler."""
    holds, other, kw = 5.0, 0.0115, 8.0                      # tonnes the cooler keeps, the loss of the rest per tick, its power

    def happen(self):
        for state, acts in list(self.sent.values()):
            for a in acts if state == "done" else ():
                k = a["kind"]
                if k == "design_parametric_vehicle":
                    self.blueprints[a["name"]] = {"id": "bp-" + a["name"], "dry_mass_t": 27.5}
                if k == "upload_site_autonomy":
                    self.site_sw[a["name"]] = {"id": "cool"}
                if k == "build_assembly" and self.asm(a["label"]) is None:
                    self.assemblies.append({"assembly_id": a["label"], "label": a["label"], "node_id": NODE, "fuel_lh2_t": 0.0, "health": 1.0, "hardware": {"cryocooler_kw_cmd": 0.0, "bus_temp_k": 300.0}})
                if k == "bind_site_autonomy" and self.kw and self.asm(a["assembly_id"]):
                    self.asm(a["assembly_id"])["hardware"]["cryocooler_kw_cmd"] = self.kw
        for x, held in ((COLD, self.holds), (OTHER, 0.0)):
            if self.asm(x):
                self.asm(x)["fuel_lh2_t"] -= self.other * max(0.0, self.asm(x)["fuel_lh2_t"] - held)
        for key, (state, acts) in list(self.sent.items()):
            if state == "done" and key not in self.seen:
                self.seen.add(key)
                for a in acts:
                    if a["kind"] == "refuel_assembly":
                        self.asm(a["assembly_id"])["fuel_lh2_t"] += a["lh2_tonnes"]
                        self.asm(a["assembly_id"])["fuel_lox_t"] = self.asm(a["assembly_id"]).get("fuel_lox_t", 0.0) + a["lox_tonnes"]
                    if a["kind"] == "launch_transit":
                        self.asm(a["assembly_id"]).update(in_transit=True, fuel_lh2_t=0.8)
        digs = [a["extract_target"] for _, acts in self.sent.values() for a in acts if a["kind"] == "set_policy"]
        if digs and digs[-1] == "water_ice":
            for c, t in (("lh2", 1.6), ("lox", 12.8)):
                self.inv[NODE][c] = self.stock(NODE, c) + t


def world(tick=171_400, lh2=43.0, lox=210.0, parts=11_800.0, landed="site:ast_c_0072:20:0", slots=3, free=True, **say):
    w = base(lh2=lh2, lox=lox, parts=parts, **say)
    w.__class__, w.seen, w.tick = Pair, set(), tick
    w.cfg["trials"].update(designs_2=True, cold_pair=dict(P))
    for n in ("designs_2", "cold_pair"):
        w.kv.pop(f"trial:{n}")
    w.set("trial:take_off", {"phase": "done", "end": landed, "log": []})
    w.flight_sw[T.LIFT] = {"id": "l"}
    w.site_sw = {f"p{i}": {"id": f"i{i}"} for i in range(slots - 1)} | {("site_fdir_v3" if free else "px"): {"id": "old"}}
    return w


state = lambda w, n="cold_pair": w.get(f"trial:{n}") or {"phase": "start"}
only = lambda w, *names: [w.set(f"trial:{n}", {"phase": "done"}) for n in ("designs_2", "cold_pair") if n not in names]


def test_the_whole_test_costs_two_ships_and_ends_with_a_verdict():
    w = world().run(130)
    assert [a["name"] for a in w.acts("design_parametric_vehicle")] == [d["name"] for d in T.DESIGNS_2]
    assert [a["label"] for a in w.acts("build_assembly")] == [COLD, OTHER] and {a["blueprint_id"] for a in w.acts("build_assembly")} == {SHIP}
    assert [a["assembly_id"] for a in w.acts("bind_site_autonomy")] == [COLD]
    first = w.acts("refuel_assembly")[:2]
    assert [(a["assembly_id"], a["lh2_tonnes"], a["lox_tonnes"]) for a in first] == [(COLD, 3.0, 18.0), (OTHER, 3.0, 18.0)]
    assert state(w)["phase"] == "done" and state(w)["verdict"].startswith("holds: 8.0 kW keep at least 3.00 t, 0.0115")
    assert not w.acts("scrap_assembly") and not w.acts("spot_trade") and not w.acts("configure_von_neumann")


def test_nothing_before_its_time_and_not_beside_the_other_trials():
    w = world(tick=P["from_tick"] - 60)
    only(w, "cold_pair")
    w.blueprints[SHIP] = {"id": "x"}
    assert not w.run(59).sent
    for other in ("replicate_ice_2", "take_off"):
        w = world()
        only(w, "cold_pair")
        w.blueprints[SHIP] = {"id": "x"}
        w.set(f"trial:{other}", {"phase": "fuel", "log": [], "at": w.tick, "tries": 0, "next": 10 ** 9} if other == "take_off" else
              {"phase": "fill", "log": [], "at": w.tick})
        w.inv[NODE].update(lh2=30.0)                          # enough for the pair, too little for the other trial
        assert not [k for k in w.run(20).sent if "cold" in k]


@pytest.mark.parametrize("how", [dict(holds=0.0), dict(holds=0.3), dict(holds=0.4, other=0.0169)])
def test_a_cooler_that_does_not_hold_is_said(how):
    w = world()
    vars(w).update(how)
    w.run(200)
    assert state(w)["verdict"].startswith("does not hold") and state(w)["phase"] == "done"


@pytest.mark.parametrize("how, says", [(dict(other=0.0), "hardly anything"), (dict(kw=0.0), "did not run"), (dict(other=1.0), "too few")])
def test_a_run_that_shows_nothing_is_called_that(how, says):
    w = world()
    vars(w).update(how)
    v = state(w.run(200))["verdict"]
    assert v.startswith("not shown") and says in v


def rows(holds=5.0, rate=0.0115, n=21, kw=8.0, kw2=0.0, health=1.0):
    out, a, b = [], 3.0, 3.0
    for i in range(n):
        out.append([5 * i, a, kw, 300.0, health, b, kw2, 300.0, 1.0])
        for _ in range(5):
            a, b = a - rate * max(0.0, a - holds), b * (1 - rate)
    return out


@pytest.mark.parametrize("rate", [0.0022, 0.0057, 0.0115, 0.0169])
@pytest.mark.parametrize("holds", [0.0, 0.2, 0.45, 0.55, 1.4, 2.0, 2.8])
def test_the_run_measures_how_much_the_cooler_keeps(holds, rate):
    held, seen = T.held_t(rows(holds, rate)[1:])
    assert held == pytest.approx(holds, abs=.03) and seen == pytest.approx(rate, rel=.02)
    assert T.pair_verdict(rows(holds, rate)).startswith("holds" if holds >= T.HOLD_T else "does not hold")


def test_the_limits_of_the_verdict():
    v = T.pair_verdict
    assert "at least 3.00 t" in v(rows()) and "at least" not in v(rows(1.4))
    assert v(rows(health=0.5)).startswith("does not hold: the cooled ship")
    for bad in ([], rows(n=4), rows(kw2=8.0), rows(kw=0.0), rows(kw=None), rows(rate=1e-5), [[r[0], *([None] * 8)] for r in rows()]):
        assert v(bad).startswith("not shown"), bad[:1]
    assert v([[*r[:5], 0.0, *r[6:]] if r[0] > 60 else r for r in rows(1.4)]).startswith("holds: 8.0 kW keep 1.4")      # the other tank ran dry


def test_a_full_list_of_programs_loses_only_one_that_nothing_runs():
    w = world(slots=T.SITE_SLOTS).run(20)
    assert [a["program_id"] for a in w.acts("delete_site_autonomy")] == ["old"] and len(w.acts("build_assembly")) == 2
    w = world(slots=T.SITE_SLOTS, free=False).run(20)
    assert not w.acts("delete_site_autonomy") and not w.acts("build_assembly") and "no room" in state(w)["why"]
    w = world(slots=T.SITE_SLOTS)
    w.assemblies[0]["site_autonomy_program_id"] = "old"
    assert not w.run(20).acts("delete_site_autonomy")


def test_an_empty_store_starts_the_drills_and_they_stop_again():
    w = world(lh2=0.0, lox=0.0)
    only(w, "designs_2", "cold_pair")
    w.run(200)
    assert [a["extract_target"] for a in w.acts("set_policy")] == ["water_ice"] * 2 + [T.ICE_IDLE] * 2 and state(w)["verdict"].startswith("holds")


@pytest.mark.parametrize("kind", ["design_parametric_vehicle", "upload_site_autonomy", "bind_site_autonomy", "refuel_assembly"])       # an order goes by its last action: this one builds the ships
def test_a_refusal_ends_it(kind):
    w = world(**{kind: "failed"}).run(600)
    assert state(w)["phase"] == "done" and "verdict" not in state(w)
    n = len(w.sent)
    assert len(w.run(100).sent) == n


def test_too_little_in_store_waits():
    w = world(parts=P["keep_parts_t"] + 60).run(50)
    assert not w.acts("build_assembly")


def test_the_program_cools_and_never_vents():
    assert lint_vm.lint_vm_source("flight_sw/site_cooler_ship_v1.py", "step_site") == []
    raw.__globals__["clamp"] = lambda x, a, b: max(a, min(b, x))
    seen = {"fuel_lh2_t": 1.0, "solar_gen_kw": 80.0, "bus_temp_k": 300.0, "base_draw_kw": 4.0, "lh2_ullage_kpa": 280.0}
    kw = lambda **k: raw(dict(seen, **k), {})["cryocooler_kw"]
    assert kw() == 8.0 and kw(fuel_lh2_t=0.0) == 0.0 and kw(solar_gen_kw=9.0) == 5.0 and kw(solar_gen_kw=0.0) == 0.0 and kw(bus_temp_k=350.0) == 0.0 and kw(sel_latched=True) == 0.0
    assert all("vent" not in raw(dict(seen, **k), {}) for k in ({}, {"lh2_ullage_kpa": 400.0}, {"lox_ullage_kpa": 400.0}, {"sel_latched": True}))
    assert 4.0 + 1.15 * 8.0 < 6 + 0.75 * T.HYDROGEN["radiator_area_m2"]          # what 12 m2 of radiator reject, spacerace-docs/SKILL.md


def test_the_designs_stay_within_what_the_server_takes():
    small, big = T.DESIGNS_2
    assert small == dict(T.HYDROGEN, name=SHIP, solar_area_m2=300.0) and small["cargo_capacity_t"] <= 80 and not small.get("vacuum_only")
    assert big["vacuum_only"] is True and big["solar_area_m2"] <= 300 and json.dumps(big)


def test_it_is_switched_off_in_the_live_settings_and_leaves_no_trace():
    assert "off" not in ALL["cold_pair"] and ALL["designs_2"] and "take_off_2" in T.asked({"trials": ALL}) and ALL["take_off_2"]["tof_hours"] == [2000, 5001, 200]
    w = world()
    w.cfg["trials"].update(designs_2=False, cold_pair=dict(P, off=True))
    assert not w.run(150).sent and state(w)["phase"] == "start" and T.oxygen_kept(w.cfg, {"trial:" + n: {"phase": "done"} for n in ALL if n != "cold_pair"} | {"trial:cold_pair": {"phase": "fill"}}) == set()


def test_the_oxygen_is_kept_only_while_the_ships_wait_for_it():
    kept = lambda ph: T.oxygen_kept({"trials": {"cold_pair": P}}, {"trial:cold_pair": {"phase": ph}})
    assert kept("fill") == {P["body"]} and kept("start") == kept("watch") == kept("done") == set()


WRONG = ["bipropellant LOX:Fuel mass ratio violation on 'hydrogen_ship_240s': LOX is 40.0% of loaded chemical propellant (2.00t LOX / 5.00t total), expected ~85.7% LOX"] * 2


def test_the_load_has_the_mix_the_server_asks_for():
    assert P["load"]["lox"] / sum(P["load"].values()) == pytest.approx(0.857, abs=.001)


@pytest.mark.parametrize("phase", ["fill", "stop", "done"])
def test_after_the_refused_mix_it_goes_on_with_the_ships_it_has(phase):
    w = world(tick=170_600, lh2=20.0, lox=4.0)
    w.set("trial:designs_2", {"phase": "done"})
    w.blueprints[SHIP], w.site_sw[T.COLD_SW] = {"id": "x", "dry_mass_t": 27.5}, {"id": "cool"}
    w.assemblies += [{"assembly_id": x, "label": x, "node_id": NODE, "fuel_lh2_t": 0.0, "health": 1.0, "hardware": {"cryocooler_kw_cmd": 8.0 * (x == COLD), "bus_temp_k": 300.0}} for x in T.COLD_SHIPS]
    w.set("trial:cold_pair", {"phase": phase, "at": 170_481, "log": [], "asked": 170_476, "answer": WRONG, "tries": 3 if phase != "fill" else 2, "next": 170_505})
    w.run(160)
    assert state(w)["phase"] == "done" and state(w)["verdict"].startswith("holds") and not w.acts("build_assembly") and len(w.acts("refuel_assembly")) == 2


def test_it_starts_again_once_only_and_never_after_a_verdict():
    w = world(refuel_assembly="failed")
    w.set("trial:cold_pair", {"phase": "done", "at": 1, "log": [], "answer": WRONG, "tries": 3})
    w.assemblies += [{"assembly_id": x, "label": x, "node_id": NODE, "fuel_lh2_t": 0.0, "health": 1.0, "hardware": {}} for x in T.COLD_SHIPS]
    n = len(w.run(200).sent)
    assert state(w)["phase"] == "done" and state(w)["again"] and len([k for k in w.sent if "-fuel-" in k]) == 4 and len(w.run(100).sent) == n
    for st in ({"answer": WRONG, "verdict": "holds"}, {"answer": ["no such ship"]}):
        w = world()
        w.set("trial:cold_pair", dict(st, phase="done", at=1, log=[], tries=3))
        assert not w.run(100).acts("refuel_assembly")
