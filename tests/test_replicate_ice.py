"""Replication where a ship can be fuelled: machines of its own make hydrogen and oxygen from ice, one factory sends a seed, then everything is switched off. The mine is left alone."""
import copy

import pytest

from company import designs as D, mine as P, trials as T
from tests.test_trials import ALL, World

Q = ALL["replicate_ice"]
NODE = f"site:{Q['body']}:0:0"
BEFORE = [n for n in (*T.REPLICATE, "own_yard") if n in ALL]


class Mine(World):
    """The mine with its ice. Machines are there one tick after their order; stacks fill the store while the drills dig ice."""
    makes = {"lh2": 1.6, "lox": 12.8}

    def step_ice(self):
        for _, (state, acts) in list(self.sent.items()):
            for a in acts if state == "done" else ():
                if a["kind"] == "build_assembly" and self.asm(a["label"]) is None:
                    self.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": NODE, "unit_count": 1, "health": 1.0})
                if a["kind"] == "set_policy" and "extract_target" in a:
                    self.digs[a["assembly_id"]] = a["extract_target"]
        if "water_ice" in self.digs.values():
            for c, t in self.makes.items():
                self.inv[NODE][c] = self.stock(NODE, c) + t

    def run(self, ticks, each=lambda w: None):
        return super().run(ticks, lambda w: (w.step_ice(), each(w)))


def world(parts=11_800.0, avionics=13_000.0, ice=2.2e6, done=BEFORE, design=True, **say):
    w = Mine(copy.deepcopy(ALL), say=say)
    for n in ALL:                                            # the others have had their turn, except for those a test leaves open
        if n not in ("body", "replicate_ice") and (n in done or n not in BEFORE):
            w.set(f"trial:{n}", {"phase": "done", "at": 0, "log": []})
    w.digs = {}
    w.blueprints.update({n: {"id": "bp-" + n, "name": n} for n in [*T.ICE_MACHINES.values(), *([Q["carrier"]] if design else [])]})
    w.site_sw, w.discovered = {Q["keeper"]: {"id": "e"}}, {Q["body"]: {"commodity_reserves_t": {"water_ice": ice}}}
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics}
    w.assemblies.append({"assembly_id": "m1", "label": "mn-parts-f-38", "node_id": NODE, "unit_count": 9, "health": 1.0, "site_autonomy_program_id": "e"})
    return w


state = lambda w: w.get("trial:replicate_ice") or {"phase": "start"}


def test_fuel_first_then_the_seed_then_everything_off():
    w = world().run(400)
    st, vn = state(w), w.acts("configure_von_neumann")
    assert [(a["assembly_id"], a["enabled"]) for a in vn] == [("id-" + T.ICE_FAB, True), ("id-" + T.ICE_FAB, False)]
    assert vn[0]["daughter_carrier_blueprint_id"] == "bp-" + Q["carrier"] and vn[0]["target_units"] == 1
    assert all(st["filled"][c] >= t for c, t in Q["fill"].items())
    assert st["phase"] == "done" and st["off"] and set(w.digs.values()) == {T.ICE_IDLE} and len(w.digs) == Q["drills"]
    n = len(w.sent)
    assert len(w.run(300).sent) == n


def test_the_switch_goes_off_after_the_fixed_time():
    w = world()
    on = []
    w.run(400, lambda w: on.append(w.tick) if state(w)["phase"] == "watch" else None)
    assert Q["ticks"] - 1 <= on[-1] - on[0] <= Q["ticks"] + 1


def test_it_ends_early_when_the_parts_run_down():
    w = world()
    while state(w)["phase"] != "watch":
        w.run(1)
    w.inv[NODE]["structural_parts"] -= Q["most_parts_t"] + 1
    w.run(5)
    assert state(w)["phase"] == "done" and state(w)["off"] and set(w.digs.values()) == {T.ICE_IDLE}


def test_no_machine_of_the_mine_is_touched():
    w = world().run(400)
    named = [a.get("assembly_id") or a.get("label") for _, acts in w.sent.values() for a in acts if a["kind"] != "design_parametric_vehicle"]
    assert named and all(str(n).removeprefix("id-").startswith("vi-") for n in named)
    assert {a["kind"] for _, acts in w.sent.values() for a in acts} == {"build_assembly", "bind_site_autonomy", "set_policy", "configure_von_neumann"}      # no cash, nothing scrapped


def test_the_repair_stock_stays():
    bill = {c: sum(P.BLUEPRINTS[b]["bom"][c] * n for b, n in zip(T.ICE_MACHINES.values(), (Q["drills"], Q["stacks"], 1))) for c in ("structural_parts", "avionics")}
    assert bill["structural_parts"] < 110
    parts, avionics = Q["keep_parts_t"] + bill["structural_parts"], Q["keep_avionics_t"] + bill["avionics"]
    assert world(parts + 1, avionics + 1).run(3).sent
    assert not world(parts - 1, avionics + 1).run(20).sent and not world(parts + 1, avionics - 1).run(20).sent


@pytest.mark.parametrize("open_", BEFORE)
def test_it_waits_for_every_earlier_trial(open_):
    w = world(done=[n for n in BEFORE if n != open_])
    w.contact = True
    w.run(5)
    assert not [k for k in w.sent if "replicate_ice" in k]


def test_no_order_without_ice_contact_or_keeper():
    assert not world(ice=Q["least_ice_t"] - 1).run(20).sent
    w = world()
    w.contact = False
    assert not w.run(20).sent
    w = world()
    w.site_sw = {}
    assert not w.run(20).sent


def test_the_design_is_registered_once_and_a_refusal_ends_it():
    w = world(design=False).run(5)
    d, = w.acts("design_parametric_vehicle")
    assert d["name"] == Q["carrier"] and d["cargo_capacity_t"] <= 80 and not d.get("vacuum_only") and d["stages"][0]["propellant"] == "hydrolox"
    assert not w.acts("build_assembly")                       # it waits until the design is known
    w.blueprints[Q["carrier"]] = {"id": "bp-h"}
    assert w.run(2).acts("build_assembly")
    w = world(design=False).run(80)
    assert state(w)["phase"] == "done" and "never appeared" in state(w)["why"] and len(w.sent) == 1
    w = world(design=False, design_parametric_vehicle="failed").run(50)
    assert state(w)["phase"] == "done" and len(w.sent) == 1


def test_no_seed_without_propellant_and_the_drills_stop():
    w = world()
    w.makes = {"lh2": .05, "lox": .4}
    w.run(300)
    assert state(w)["phase"] == "done" and "propellant" in state(w)["why"] and not w.acts("configure_von_neumann") and set(w.digs.values()) == {T.ICE_IDLE}


def test_a_slow_start_is_enough_from_the_least():
    w = world()
    w.makes = {"lh2": 25 / Q["fill_ticks"], "lox": 200 / Q["fill_ticks"]}
    w.run(400)
    assert state(w)["phase"] == "done" and len(w.acts("configure_von_neumann")) == 2


def test_a_refused_build_that_left_a_drill_behind_is_stopped():
    w = world(bind_site_autonomy="failed")                    # the last action of that order
    w.assemblies.append({"assembly_id": "x", "label": T.ICE_DRILL + "1", "node_id": NODE, "unit_count": 1})
    w.run(3)
    stop, = w.acts("set_policy")[-1:]
    assert stop == {"kind": "set_policy", "assembly_id": T.ICE_DRILL + "1", "extract_target": T.ICE_IDLE}
    assert state(w)["phase"] == "done" and not w.acts("configure_von_neumann") and len(w.sent) == 2


def test_off_is_repeated_when_refused():
    w = world()
    while state(w)["phase"] != "watch":
        w.run(1)
    w.say = {"configure_von_neumann": "failed"}
    w.run(Q["ticks"] + 2)
    w.say = {}
    w.run(5)
    assert state(w)["phase"] == "done" and state(w)["off"]


def test_a_refused_switch_on_is_switched_off_too():
    w = world(configure_von_neumann="failed")                 # refused or not known: "off" does no harm
    while not w.acts("configure_von_neumann"):
        w.run(1)
    assert [a["enabled"] for a in w.run(3).acts("configure_von_neumann")][:2] == [True, False]      # at once, not after the watch
    w.run(300)
    vn = w.acts("configure_von_neumann")
    assert [a["enabled"] for a in vn[:2]] == [True, False] and sum(a["enabled"] for a in vn) == 1
    assert state(w)["phase"] == "done" and set(w.digs.values()) == {T.ICE_IDLE}


def test_nothing_goes_twice_while_an_answer_is_late():
    w = world()
    w.say = {k: "unresolved" for k in ("configure_von_neumann", "set_policy", "bind_site_autonomy", "build_assembly")}
    w.run(20)
    assert len(w.sent) == 1 and state(w)["phase"] == "start"


def test_the_log_shows_the_store_so_that_a_carrier_taking_fuel_is_seen():
    log = state(world().run(400))["log"]
    assert {r[1] for r in log} == {"fill", "watch"} and all(set(r[2]) == set(Q["fill"]) for r in log)


def test_the_other_planners_do_not_know_the_labels():
    prefixes = [x["prefix"] for x in D.STATIONS.values()] + ["mx", "sb", "sc", "mn", "md"]
    assert not any(n.startswith(p + "-") for n in T.ICE_MACHINES for p in prefixes) and not any(P.LABEL.match(n + "1") for n in T.ICE_MACHINES)


def test_the_keeper_leaves_recipe_and_ore_to_the_orders():
    from pathlib import Path
    src = (Path(T.__file__).resolve().parents[1] / f"flight_sw/{Q['keeper']}.py").read_text()
    assert '"recipe"' not in src and "extract_target" not in src and "drill_rpm" not in src
