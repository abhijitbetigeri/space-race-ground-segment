"""Oxygen at a mine that makes propellant. Its smelters throw out all the oxygen of the site, idle or not: at tick 169,657 53 t of hydrogen stood
beside 6 t of oxygen, and no ship could be filled. While a trial collects oxygen they run the refineries' program."""
import copy
import json
from pathlib import Path

import pytest

from company import mine as P, mining, trials as T
from tests.test_replicate_ice import ALL, NODE, Q, world as ice_world
from tests.test_take_off import kinds, state as flight, world as flight_world

SITE = next(e["mine"] for e in json.loads((Path(T.__file__).parent / "config.json").read_text())["expeditions"] if e.get("body") == Q["body"] and e.get("mine"))
SMELTERS = ("mn-smelt-s-11", "mn-smelt-f-32")


def program(name):
    space = {"clamp": lambda x, lo, hi: max(lo, min(hi, x))}
    exec("from math import *\n" + P.PROGRAMS[name], space)                  # our own source, as it is uploaded
    return space["step_site"]


def vents(name, lox=50.0):
    """Tonnes of oxygen the program throws out of the store of its site, by day and at rest."""
    seen = {"inv_lox": lox, "solar_flux": 0.4, "solar_gen_kw": 500.0, "bus_temp_k": 292.0, "battery_pct": 1.0, "battery_kwh": 400.0, "battery_cap_kwh": 400.0, "health": 1.0,
            "storage_cap_t": 1e6, "storage_used_t": 4.6e5, "full_duty_draw_kw": 100.0, "base_draw_kw": 4.0, "ticks_to_lighting_change": 99, "heat_reject_kw": 300.0, "heat_gen_kw": 100.0}
    return (program(name)(seen, {}).get("vent") or {}).get("lox", 0.0)


def test_the_smelters_program_throws_oxygen_out_and_the_refineries_does_not():
    assert vents("mine_smelt_v14") == 50.0 and vents("mine_smelt_v4") == 50.0 and vents("mine_refine_v14") == 0.0


def binds(site, regolith=0.0, on="mine_smelt_v14", tick=170_400):
    """What the mine planner binds its two smelters to: {label: program}."""
    machines = [{"assembly_id": n, "label": n, "unit_count": 1, "health": 1.0, "blueprint": "mn_refinery_sun_v1", "site_autonomy_program_id": on,
                 "policy": {"enabled": True}, "last_output_note": "regolith reserves depleted (0.0t remaining)", "in_transit": False} for n in SMELTERS]
    view = {"tick": tick, "in_contact": True, "light": {"flux": 0.4, "change": None}, "inventory": {"structural_parts": 9_000.0, "avionics": 13_000.0, "regolith": regolith},
            "assemblies": machines, "kits": [], "programs": {n: n for n in P.PROGRAMS}, "refusals": [], "designs": list(P.BLUEPRINTS)}
    batches, _ = P.plan(dict(site, node=NODE), view, {})
    return {a["assembly_id"]: a["program_id"] for acts, _ in batches for a in acts if a["kind"] == "bind_site_autonomy" and a["assembly_id"] in SMELTERS}


def test_the_planner_changes_them_only_with_the_flag_and_changes_them_back():
    kept, both = dict(SITE, keep_oxygen=True), lambda p: dict.fromkeys(SMELTERS, p)
    assert binds(SITE) == {} and binds(kept) == both("mine_refine_v14")
    assert binds(kept, on="mine_refine_v14") == {}                              # not again at every look
    assert binds(SITE, on="mine_refine_v14") == both("mine_smelt_v14")          # the trials are over
    assert binds(kept, regolith=500.0, on="mine_refine_v14") == both("mine_smelt_v14") and binds(kept, regolith=500.0) == {}      # there is something to smelt


class Ledger(dict):
    get = lambda self, k, d=None: dict.get(self, k, d)


def test_the_flag_is_there_only_for_this_body_and_only_while_a_trial_needs_it():
    names = ("replicate_ice", "replicate_ice_2", "replicate_ice_3", "take_off")
    done = lambda *n: Ledger({f"trial:{x}": {"phase": "done"} for x in n})
    assert T.oxygen_kept({"trials": ALL}, Ledger()) == {Q["body"]} == T.oxygen_kept({"trials": ALL}, done(*names[:3]))
    assert T.oxygen_kept({"trials": ALL}, done(*names)) == set() == T.oxygen_kept({}, Ledger())
    assert T.oxygen_kept({"trials": ALL}, Ledger(done(*names[:3]), **{"trial:take_off": {"phase": "fly"}})) == set()      # the ship has left


def test_no_other_mine_gets_the_flag(monkeypatch):
    seen = {}
    m = mining.MiningPlanner.__new__(mining.MiningPlanner)
    m.l = Ledger(expeditions=[{"name": n, "site": f"site:{b}:0:0"} for n, b in (("a", Q["body"]), ("b", "ast_c_0081"), ("c", Q["body"] + "9"))])
    m.d = None
    monkeypatch.setattr(mining, "send_all", lambda d, orders: [])
    monkeypatch.setattr(m, "setup", lambda v: None, raising=False)
    monkeypatch.setattr(m, "_orders", lambda v, site: seen.update({site["node"]: site.get("keep_oxygen")}), raising=False)
    v = type("V", (), {"cfg": {"trials": ALL, "expeditions": [{"name": n, "mine": {"grades": {"metals": 1.0}}} for n in "abc"]}, "nodes": {}, "intel": {}, "assemblies": [], "tick": 174_300})()
    m.step(v)
    assert seen == {f"site:{Q['body']}:0:0": True, "site:ast_c_0081:0:0": None, f"site:{Q['body']}9:0:0": None}
    assert all("keep_oxygen" not in e["mine"] for e in v.cfg["expeditions"])    # the settings of the mission stay as they were approved


def with_smelters(w, repaired):
    """One tick of the smelters: the program the planner has given them throws out what it throws out."""
    on = {"now": "mine_smelt_v14"}

    def each(w):
        site = dict(SITE, keep_oxygen=True) if repaired and Q["body"] in T.oxygen_kept(w.cfg, w) else SITE
        on["now"] = next(iter(binds(site, on=on["now"], tick=w.tick).values()), on["now"])
        lost = vents(on["now"], w.stock(NODE, "lox")) if w.stock(NODE, "lox") > 0 else 0.0
        w.inv[NODE]["lox"] = w.stock(NODE, "lox") - lost
    return each, on


def second(repaired):
    """The first run has ended without oxygen; its machines stand there, the drills set to an ore the body lacks."""
    w = ice_world()
    w.kv.pop("trial:replicate_ice_2", None)
    w.set("trial:replicate_ice", {"phase": "done", "at": 0, "log": []})
    w.inv[NODE].update(lh2=54.0, lox=0.0)
    for u in (T.ICE_DRILL + "1", T.ICE_DRILL + "2", T.ICE_STACK + "1", T.ICE_STACK + "2", T.ICE_FAB):
        w.assemblies.append({"assembly_id": "id-" + u, "label": u, "node_id": NODE, "unit_count": 1, "health": 1.0})
    each, on = with_smelters(w, repaired)
    w.run(400, each)
    return w, w.get("trial:replicate_ice_2"), on


def test_a_smelter_that_vents_makes_the_trial_fail_and_the_repaired_site_passes():
    w, st, on = second(repaired=False)
    assert "propellant" in st["why"] and not w.acts("configure_von_neumann") and on["now"] == "mine_smelt_v14"
    w, st, on = second(repaired=True)
    assert st["phase"] == "done" and all(st["filled"][c] >= t for c, t in Q["fill"].items()) and len(w.acts("configure_von_neumann")) == 2
    assert not w.acts("build_assembly")                                         # the machines of the first run are used again
    assert on["now"] == "mine_smelt_v14"                                        # and the smelters have their own program back


def test_the_second_run_waits_for_the_first():
    w = ice_world()
    w.kv.pop("trial:replicate_ice_2", None)
    w.set("trial:replicate_ice", {"phase": "fill", "at": w.tick, "log": []})
    w.run(3)
    assert not [k for k in w.sent if "replicate_ice_2" in k]


@pytest.mark.parametrize("lh2,lox", [(54.0, 5.0), (5.0, 210.0)])
def test_the_ship_is_refilled_when_either_gas_is_short(lh2, lox):
    w = flight_world(lh2=lh2, lox=lox).run(60)
    assert any(a.get("extract_target") == "water_ice" for a in w.acts("set_policy"))
    fuel, = w.acts("refuel_assembly")
    assert fuel["lox_tonnes"] == pytest.approx(6 * fuel["lh2_tonnes"], abs=.1) and flight(w)["phase"] == "fly" and kinds(w)[-1] == "set_policy"      # drills off again


def test_the_take_off_waits_for_the_second_run():
    w = flight_world()
    w.set("trial:replicate_ice_2", {"phase": "fill", "at": 169_900, "tries": 0, "log": [[169_900, "fill", {"lh2": 1.0, "lox": 1.0}]]})
    w.contact = True
    w.t._replicate_ice_2 = lambda v, spec, st: st
    assert "build_assembly" not in kinds(w.run(5))
