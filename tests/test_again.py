"""vl-1 was refused three times at tick 174,698-174,707: 49.9 t aboard and 40 t allowed. The ship, its tank and its kit are used again with a load that fits."""
import json
from pathlib import Path

import pytest

from company import trials as T
from tests import test_colony_ships as C, test_volley as V

Q, NODE = V.Q, V.NODE
STATE = json.loads((Path(__file__).parent / "fixtures/refused-colony.json").read_text())        # the ledger of that moment
KIT_T, CAP = 15.35, next(d for d in T.HULL if d["name"] == Q["ship"])["cargo_capacity_t"]


class Mine(V.Mine):
    def send(self, *, key, actions, **k):
        a = actions[0]
        if a["kind"] == "launch_transit" and sum(a["cargo"].values()) + KIT_T > CAP:
            self.sent[key] = ("failed", actions)
            return C.R("failed")
        assert not key.startswith("trial-colony-") or key not in USED, key                       # its answer would be the old one
        return super().send(key=key, actions=actions, **k)


USED = {f"trial-colony-vl-1-{x}" for x in ("kit", "ship", "dig", "rest", "fuel-0", "launch-0-1", "launch-0-2", "launch-0-3")}


def world(tick=174_730, ships=1, own=False, state=STATE, **q):
    w = V.world(tick=tick, parts=62.0, ships=ships, spare=True)
    w.__class__ = Mine
    w.cfg["trials"]["colony"] = dict(json.loads(json.dumps(Q)), ships=json.loads(json.dumps(Q["ships"])), **q)
    if not own:                                              # as at tick 174,710, when the load of all ships was one and the same
        for k in ("cargo", "payload_t"):
            w.cfg["trials"]["colony"]["ships"][0].pop(k)
    for b in ("ast_s_0378", "ast_m_0494"):
        V.begin(w, b)
    w.set("trial:launch_site", {"phase": "done", "yard": True, "pad": True, "ice": True, "log": [], "at": 174_592})
    w.set("trial:colony", state)
    w.site_sw[T.FUEL_SW] = {"id": T.FUEL_SW}
    w.assemblies.append({"assembly_id": "id-vl-1", "label": "vl-1", "node_id": NODE, "unit_count": 1, "health": 1.0, "fuel_lh2_t": 160.0, "fuel_lox_t": 1085.0, "hardware": {"bus_temp_k": 290.0},
                         "site_autonomy_program_id": T.DEEP_SW})
    w.kits.append({"id": "kit-ck-vl-1", "label": "ck-vl-1", "node_id": NODE})
    w.greedy = False                                         # what repairs take before the first look is not for this code to say
    return w


def step(w):
    w.t.step(w)
    w.greedy = True                                          # from here on the parts are set aside
    return w


run = V.run


def test_the_load_fits_the_ship():
    assert CAP == 40.0 >= Q["payload_t"] and sum(Q["cargo"].values()) + KIT_T <= CAP - 0.1


def test_the_same_ship_leaves_with_the_same_kit_and_nothing_is_built_for_it():
    w = run(step(world()), 174_800)
    s = V.ships(w)["vl-1"]
    assert V.flown(w) == [("vl-1", "ast_s_0255")] and s["aboard"] and s["left"] <= 174_745
    assert not [a for a in w.acts("build_assembly") if a["label"] in ("vl-1", "ck-vl-1")]
    assert w.acts("launch_transit")[0]["kits"] == ["kit-ck-vl-1"] and w.acts("launch_transit")[0]["cargo"] == Q["cargo"]


def test_the_others_wait_again_and_follow():
    w = step(world())
    st = w.get("trial:colony")
    assert st["phase"] == "run" and "vl-2" not in st["ships"] and st["ships"]["vl-1"]["phase"] == "fill"
    run(w, 175_400)
    assert V.flown(w)[0][0] == "vl-1" and len(V.flown(w)) >= 2


def test_once_only_and_a_load_too_heavy_ends_it_as_before():
    w = run(step(world(cargo={"structural_parts": 30.0, "avionics": 4.5})), 175_050)
    launches = [k for k in w.sent if "-launch-" in k]
    assert len(launches) == 3 and w.get("trial:colony")["phase"] == "done" and not [a for a in w.assemblies if a.get("in_transit")]


@pytest.mark.parametrize("what", ["kit", "ship", "hold", "off"])
def test_nothing_without_the_ship_or_its_kit_or_after_harm(what):
    w = world(**({"again": {}} if what == "off" else {}))
    if what == "kit":
        w.kits.clear()
    if what == "ship":
        w.assemblies.remove(w.asm("vl-1"))
    if what == "hold":
        w.set("trial:colony", dict(STATE, hold="harm"))
    run(w, 174_800)
    assert not w.acts("launch_transit") and w.get("trial:colony")["phase"] == "done"


def test_it_waits_for_the_parts_and_the_body_is_looked_at_again():
    w = world()
    w.inv[NODE]["structural_parts"] = 10.0
    run(w, 174_760)
    assert not w.acts("launch_transit") and V.ships(w)["vl-1"]["phase"] == "fill"
    w.inv[NODE]["structural_parts"] = 24.0
    w.greedy = False
    V.begin(w, "ast_s_0255")
    run(w, 175_300)
    assert V.flown(w)[0] == ("vl-1", "ast_s_0058")            # worth more than s_0553 beside a rival, and open longer


def test_with_one_tonne_of_parts_left_vl_1_leaves_with_avionics():
    """A repair took 60.8 t at tick 174,871 while the trial was ended, and 1.1 t stayed. The hull gives the mine its parts."""
    w = world(tick=174_910, own=True)
    w.inv[NODE]["structural_parts"] = 1.1
    run(w, 174_990)
    own = Q["ships"][0]
    a = w.acts("launch_transit")[0]
    assert V.flown(w)[0] == ("vl-1", "ast_s_0255") and a["cargo"] == own["cargo"] == {"structural_parts": 0.5, "avionics": 10.0} and V.ships(w)["vl-1"]["aboard"]
    assert sum(own["cargo"].values()) + KIT_T <= own["payload_t"] <= CAP and 0.9 * own["payload_t"] <= sum(own["cargo"].values()) + KIT_T


FLYING = json.loads((Path(__file__).parent / "fixtures/flying-colony.json").read_text())        # tick 175,040: vl-1 is on its way, the others found no body


NEW = ("ast_s_0307", "ast_v_0362", "ast_s_0454")


def later(whole=NEW, tick=175_250, **q):
    w = world(tick=tick, own=True, state=dict(FLYING, asked_again={"vl-2": 1}), **q)
    w.assemblies.remove(w.asm("vl-1"))
    w.assemblies.append({"assembly_id": "id-vl-1", "label": "vl-1", "node_id": NODE, "unit_count": 1, "health": 0.92, "in_transit": True, "fuel_lh2_t": 17.0, "fuel_lox_t": 105.0, "hardware": {"bus_temp_k": 282.0}})
    w.kits.clear()
    w.assemblies.remove(w.asm(V.GROUP))                      # taken apart at 175,044
    w.set("trial:spare_parts", {"phase": "done", "at": 175_038, "log": [], "did": {}})
    w.inv[NODE].update(structural_parts=322.7, lh2=908.0, lox=29_543.0)
    for b in [t["to"] for t in Q["targets"] if t["to"] not in whole and t["to"] != "ast_s_0255"]:
        V.begin(w, b)
    return w


def test_both_ships_leave_for_the_best_bodies_from_the_parts_that_are_left():
    w = step(later())
    assert {n: x["phase"] for n, x in V.ships(w).items()}["vl-4"] == "done" and T.set_aside(w, w)[Q["body"]] >= 100.0
    run(w, 175_540)
    assert V.flown(w) == [("vl-2", "ast_s_0307"), ("vl-3", "ast_v_0362")] and all(V.ships(w)[n]["aboard"] for n in ("vl-2", "vl-3")) and not w.acts("scrap_assembly")
    assert {json.dumps(a["cargo"]) for a in w.acts("launch_transit")} == {json.dumps(Q["ships"][1]["cargo"])}


def test_one_loss_does_not_strike_a_ship_off():
    w = step(later())
    run(w, 175_256)
    V.begin(w, "ast_s_0307")
    run(w, 175_900)
    assert {b for _, b in V.flown(w)} == {"ast_v_0362", "ast_s_0454"} and len(V.flown(w)) == 2


def test_they_are_asked_again_once_only():
    w = step(later(whole=()))
    run(w, 175_300)
    assert w.get("trial:colony")["asked_again"] == {"vl-2": 2, "vl-3": 1} and not w.sent and {V.ships(w)[n]["phase"] for n in ("vl-2", "vl-3")} == {"done"} and V.ships(w)["vl-1"]["phase"] == "fly"


def test_not_after_harm():
    w = later()
    w.set("trial:colony", dict(FLYING, hold="harm"))
    run(w, 175_300)
    assert V.ships(w)["vl-2"]["phase"] == "done" and not w.sent
