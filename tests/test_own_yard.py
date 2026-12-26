"""A shipyard and one empty ship from the stock of a mine: asked once, no cash, nothing leaves, and the repair stock stays."""
import pytest

from company import designs as D, trials as T
from tests.test_trials import ALL, World

Q = ALL["own_yard"]
NODE = f"site:{Q['body']}:0:0"


def world(parts=13_000.0, avionics=13_000.0, **say):
    w = World({"body": ALL["body"], "own_yard": Q}, say=say)
    w.blueprints.update({n: {"id": n, "name": n} for n in (D.YARD, Q["ship"])})
    w.site_sw = {Q["keeper"]: {"id": "e"}}
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics}
    w.assemblies.append({"assembly_id": "m1", "label": "mn-parts-f-38", "node_id": NODE, "unit_count": 9, "health": 1.0, "site_autonomy_program_id": "e"})
    return w


def builds(w):
    return [(a["blueprint_id"], a["node_id"], a["label"], a["use_local_fabrication"]) for a in w.acts("build_assembly")]


def test_the_yard_comes_first_then_one_ship_from_stock():
    w = world().run(60)
    assert builds(w) == [(D.YARD, NODE, T.OWN_YARD, True), (Q["ship"], NODE, T.OWN_SHIP, True)]
    st = w.get("trial:own_yard")
    assert st["phase"] == "done" and st["yard"] and st["ship"] and len(w.acts("bind_site_autonomy")) == 1 and len(w.sent) == 2
    assert {a["kind"] for _, acts in w.sent.values() for a in acts} == {"build_assembly", "bind_site_autonomy"}       # nothing is bought, nothing leaves


def test_a_refused_yard_is_the_answer():
    w = world(build_assembly="failed", bind_site_autonomy="failed").run(60)
    assert len(w.sent) == 1 and w.get("trial:own_yard")["phase"] == "done" and not w.get("trial:own_yard")["yard"]


def test_a_refused_ship_is_asked_four_times():
    w = world().run(2)
    w.say = {"build_assembly": "failed"}
    w.run(100)
    st = w.get("trial:own_yard")
    assert st["phase"] == "done" and st["tries"] == 4 == len(st["log"]) and not st["ship"] and len(w.sent) == 5


@pytest.mark.parametrize("parts,avionics", [(8_050.0, 13_000.0), (13_000.0, 2_005.0)])
def test_the_repair_stock_stays(parts, avionics):
    assert not world(parts, avionics).run(40).sent


def test_no_order_while_the_mine_is_out_of_contact_or_a_design_is_missing():
    w = world()
    w.contact = False
    assert not w.run(20).sent
    w = world()
    w.blueprints.pop(Q["ship"])
    assert not w.run(20).sent


def test_the_other_planners_do_not_know_the_labels():
    prefixes = [x["prefix"] for x in D.STATIONS.values()] + ["mx", "sb", "sc", "mn", "md"]
    assert not any(n.startswith(p + "-") for n in (T.OWN_YARD, T.OWN_SHIP) for p in prefixes)
