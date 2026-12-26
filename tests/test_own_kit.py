"""One packed mine kit from the stock of a mine: asked once, no cash, nothing leaves, the repair stock stays, and the mine does not unpack it."""
import pytest

from company import designs as D, mine as P, trials as T
from tests.test_trials import ALL, World

Q = ALL["own_kit"]
NODE = f"site:{Q['body']}:0:0"


class Mine(World):
    """A build answers with the machine itself, a pack only for a machine that stands there."""
    packed = "done"

    def send(self, *, key, actions, **k):
        a, = actions
        state = self.say.get(a["kind"], "done") if not a.get("packed") else self.packed
        assert key not in self.sent or self.sent[key][0] == "unresolved", key
        self.sent[key] = (state, actions)
        if a["kind"] == "build_assembly" and state == "done" and not a.get("packed"):
            self.assemblies.append({"assembly_id": "k1", "label": a["label"], "node_id": NODE, "unit_count": 1, "health": 1.0})
        if a["kind"] == "repack_assembly":
            assert a["assembly_id"] == "k1"
        from tests.test_trials import R
        return R(state)


def world(parts=8_480.0, avionics=13_835.0, packed="done", **say):      # the stock of ast_c_0081 at tick 169,151
    w = Mine({"body": ALL["body"], "own_kit": Q}, say=say)
    w.packed = packed
    w.blueprints.update({Q["kit"]: {"id": "b", "name": Q["kit"]}})
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics}
    w.assemblies.append({"assembly_id": "m1", "label": "mn-parts-f-38", "node_id": NODE, "unit_count": 9, "health": 1.0, "site_autonomy_program_id": "e"})
    return w


def test_one_packed_kit_from_stock_and_nothing_else():
    w = world().run(100)
    (_, acts), = w.sent.values()
    assert acts == [{"kind": "build_assembly", "blueprint_id": Q["kit"], "node_id": NODE, "use_local_fabrication": True, "label": T.OWN_KIT, "packed": True}]
    st = w.get("trial:own_kit")
    assert st["phase"] == "done" and st["kit"] is True


def test_refused_as_a_kit_it_is_built_and_packed_there():
    w = world(packed="failed").run(100)
    assert [a["kind"] for _, acts in w.sent.values() for a in acts] == ["build_assembly", "build_assembly", "repack_assembly"]
    assert not w.acts("build_assembly")[1].get("packed") and w.acts("build_assembly")[1]["use_local_fabrication"]
    st = w.get("trial:own_kit")
    assert st["phase"] == "done" and st["kit"] is True and len(st["log"]) == 3


def test_a_new_machine_is_left_alone_for_a_while_and_packing_is_asked_four_times():
    w = world(packed="failed", repack_assembly="failed").run(3)
    assert not w.acts("repack_assembly")
    w.run(200)
    st = w.get("trial:own_kit")
    assert len(w.acts("repack_assembly")) == 4 == st["tries"] and st["phase"] == "done" and not st["kit"]


def test_a_refused_machine_is_the_answer():
    w = world(packed="failed", build_assembly="failed").run(100)
    assert len(w.sent) == 2 and w.get("trial:own_kit")["phase"] == "done" and not w.get("trial:own_kit")["kit"]


@pytest.mark.parametrize("packed,kind", [("unresolved", None), ("failed", "build_assembly"), ("failed", "repack_assembly")])
def test_nothing_goes_on_while_an_answer_is_late(packed, kind):
    w = world(packed=packed, **({kind: "unresolved"} if kind else {})).run(60)
    assert len(w.sent) == (1 if not kind else 2 if kind == "build_assembly" else 3) and (w.get("trial:own_kit") or {}).get("phase") != "done"


@pytest.mark.parametrize("parts,avionics", [(Q["keep_parts_t"] + 50.0, 13_000.0), (11_700.0, Q["keep_avionics_t"] + 5.0)])
@pytest.mark.parametrize("packed", ["done", "failed"])
def test_the_repair_stock_stays(parts, avionics, packed):
    assert not world(parts, avionics, packed).run(40).sent
    w = world(packed=packed).run(1)
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics}
    assert len(w.run(40).sent) == 1


def test_no_order_out_of_contact_or_without_the_design():
    w = world()
    w.contact = False
    assert not w.run(20).sent
    w = world()
    w.blueprints.clear()
    assert not w.run(20).sent


def test_the_other_planners_leave_the_kit_alone():
    prefixes = [x["prefix"] for x in D.STATIONS.values()] + ["mx", "sb", "sc", "mn", "md", "ty", "tx", "to", "vi", "nx"]
    assert not any(T.OWN_KIT.startswith(p + "-") for p in prefixes) and not D.kind_of(T.OWN_KIT) and not P._role(T.OWN_KIT)


def test_it_is_the_kit_every_mission_carries_and_needs_no_silicon():
    assert Q["kit"] == "mn_seed_v3" and P.BLUEPRINTS[Q["kit"]]["bom"] == {"structural_parts": 11.0, "avionics": 1.69}
