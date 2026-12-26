"""The third seeding trial. The second was ended 5 ticks after the start: the mine had repaired its banks with 1,124.6 t of parts and the guard took
that for the seeding (tick 169,932 to 169,937: 4,834.3 to 3,689.6 t). A seed and a foundry of that run stand at the mine."""
import pytest

from company import trials as T
from tests.test_replicate_ice import ALL, NODE, Mine, Q as FIRST, world as base

Q = dict(FIRST, **ALL["replicate_ice_3"])
FAB, SHIP = "id-" + T.ICE_FAB, "bp-" + Q["carrier"]
OLD_KIT = {"id": "kit-1", "label": "VN-Seed:mn_factory_sun_v1", "blueprint_id": "bp-mn_factory_sun_v1", "node_id": NODE, "unit_count": 1, "dry_mass_t": 26.55}
OLD_FAB = {"assembly_id": "f1", "label": f"VN-Foundry-{NODE}", "blueprint_id": "bp-mn_factory_sun_v1", "node_id": NODE, "unit_count": 4, "health": 1.0, "policy": {"von_neumann_mode": True}}
AWAY = {"assembly_id": "s1", "label": T.TAKE_OFF, "blueprint_id": SHIP, "node_id": NODE, "in_transit": True, "unit_count": 1}


def world(parts=3609.2, lh2=32.9, lox=3.2, **say):
    w = base(parts=parts, avionics=13_007.2, **say)
    w.set("trial:replicate_ice", {"phase": "done", "log": []})
    w.kv.pop("trial:replicate_ice_3")
    w.assemblies += [{"assembly_id": "id-" + n, "label": n, "node_id": NODE, "unit_count": 1, "health": 1.0} for n in ("vi-dig-1", "vi-dig-2", "vi-gas-1", "vi-gas-2", "vi-fab-1")]
    w.assemblies += [dict(OLD_FAB, policy=dict(OLD_FAB["policy"])), dict(AWAY)]
    w.assemblies.append(dict(OLD_FAB, assembly_id="f0", node_id="site:ast_m_0119:0:0", policy=dict(OLD_FAB["policy"])))
    w.kits.append(dict(OLD_KIT))
    w.inv[NODE].update(lh2=lh2, lox=lox)
    w.makes = {"lh2": .5, "lox": 4.0}
    return w


state = lambda w: w.get("trial:replicate_ice_3") or {"phase": "start"}


def watching(**k):
    w = world(**k)
    while state(w)["phase"] != "watch":
        w.run(1)
        assert w.tick < 400
    return w


def leave(w):
    w.assemblies.append({"assembly_id": "s2", "label": "VN-Carrier", "blueprint_id": SHIP, "node_id": NODE, "in_transit": True, "unit_count": 1})


def obey(w):
    """Orders to a factory take effect."""
    for state_, acts in w.sent.values():
        for a in acts if state_ == "done" else ():
            if a["kind"] == "configure_von_neumann" and not a["enabled"] and (u := w.asm(a["assembly_id"])) and u.get("policy"):
                u["policy"]["von_neumann_mode"] = False


switches = lambda w: [(a["assembly_id"], a["enabled"]) for a in w.acts("configure_von_neumann")]


def test_a_repair_of_the_mine_does_not_stop_it():
    w = watching()
    w.inv[NODE]["structural_parts"] -= 1124.6                  # order mine-site:ast_c_0038-169932-0
    w.run(1)
    w.inv[NODE]["structural_parts"] -= 20.1                    # and the seed
    w.kits.append(dict(OLD_KIT, id="kit-2"))
    w.run(80)
    assert state(w)["phase"] == "watch" and state(w)["seeding_t"] < 40 and (FAB, False) not in switches(w)
    leave(w)
    w.run(5)
    st = state(w)
    assert st["phase"] == "done" and st["ship_left"] and "s2" in st["end"] and (FAB, False) in switches(w)


def test_the_floor_lets_it_start_with_what_is_left_and_builds_nothing_again():
    w = watching()
    assert not w.acts("build_assembly") and w.acts("configure_von_neumann")[-1]["daughter_carrier_blueprint_id"] == SHIP
    assert not world(parts=Q["keep_parts_t"] - 1).run(20).sent


def test_the_old_seed_the_old_foundry_and_the_first_ship_are_neither_success_nor_a_hindrance():
    w = watching()
    assert switches(w) == [("f1", False), ("f0", False), (FAB, True)]         # the server had set the old foundry to send seeds too
    w.run(50)
    assert state(w)["phase"] == "watch" and state(w)["seeding_t"] == 0.0
    w.kits[0]["in_transit"] = True                             # the old seed may still be the one that flies
    assert state(w.run(5))["ship_left"]


@pytest.mark.parametrize("what", ["time", "parts", "seeding"])
def test_the_other_ends(what):
    w = watching()
    on = w.tick
    if what == "parts":
        w.inv[NODE]["structural_parts"] = Q["stop_parts_t"] - 1
    if what == "seeding":
        w.assemblies.append(dict(OLD_FAB, assembly_id="f2", unit_count=60, policy={"von_neumann_mode": True}))
    w.run(Q["ticks"] + 5)
    st = state(w)
    assert st["phase"] == "done" and not st["ship_left"] and st["off"] and {"time": "in time", "parts": "are left", "seeding": "took"}[what] in st["end"]
    assert set(w.digs.values()) == {T.ICE_IDLE} and ((what != "seeding") or ("f2", False) in switches(w))


def test_drills_dig_and_smelters_rest_until_a_ship_has_left():
    w = watching()
    trials = {"trials": ALL}
    done = lambda w: dict({f"trial:{n}": {"phase": "done"} for n in ("replicate_ice", "replicate_ice_2", "take_off")}, **{"trial:replicate_ice_3": state(w)})
    w.run(60)
    assert set(w.digs.values()) == {"water_ice"} and T.oxygen_kept(trials, done(w)) == {Q["body"]}
    leave(w)
    w.run(5)
    assert set(w.digs.values()) == {T.ICE_IDLE} and T.oxygen_kept(trials, done(w)) == set()


def test_it_waits_for_the_second_and_runs_once():
    w = world()
    w.set("trial:replicate_ice_2", {"phase": "watch", "at": w.tick, "unit": FAB, "parts": 3609.2, "bodies": [], "log": [[w.tick, "watch"]]})
    w.run(50)
    assert not [k for k in w.sent if "replicate_ice_3" in k]
    w = world().run(400)
    n = len(w.sent)
    assert state(w)["phase"] == "done" and len(w.run(300).sent) == n


def test_too_little_fuel_ends_it_without_a_seed():
    w = world()
    w.makes = {"lh2": .1, "lox": .3}
    w.run(200)
    assert state(w)["phase"] == "done" and "propellant" in state(w)["why"] and not switches(w) and set(w.digs.values()) == {T.ICE_IDLE}


def test_a_factory_that_the_server_makes_meanwhile_is_switched_off_once():
    w = watching()
    obey(w)
    w.run(3, obey)
    n = len(switches(w))
    w.assemblies.append(dict(OLD_FAB, assembly_id="f3", policy={"von_neumann_mode": True}))
    w.run(30, obey)
    assert switches(w)[n:] == [("f3", False)] and state(w)["phase"] == "watch" and 70 < state(w)["seeding_t"] < 120
    w = watching(configure_von_neumann="done")
    obey(w)
    w.say = {"configure_von_neumann": "failed"}
    w.assemblies.append(dict(OLD_FAB, assembly_id="f3", policy={"von_neumann_mode": True}))
    n = len(switches(w))
    w.run(30)
    assert switches(w)[n:] == [("f3", False)]                  # a refusal is not repeated until the end


def test_a_kit_on_its_way_counts_and_a_new_seed_on_the_ground_does_not():
    w = watching()
    w.kits.append(dict(OLD_KIT, id="kit-9"))
    assert state(w.run(20))["phase"] == "watch"
    w.kits[-1]["in_transit"] = True
    assert state(w.run(5))["ship_left"]


def test_orders_without_an_answer_go_out_again_unchanged():
    w = world(configure_von_neumann="unresolved")
    w.run(90)
    first = [a for a in w.acts("configure_von_neumann")]
    w.asm("f1")["policy"]["von_neumann_mode"] = False          # it was carried out, only the answer is missing
    assert w.run(5).acts("configure_von_neumann") == first and state(w)["phase"] == "fill"
    w.say = {}
    w.run(2)
    assert state(w)["phase"] == "watch"
