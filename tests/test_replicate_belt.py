"""Replication asked again once bodies of the belts are known: a factory with the largest ship, then the foundry of the first trial with a lighter one. Each is switched off again."""
import pytest

from tests.test_trials import ALL, SITE, World

NAMES = ("replicate", "replicate_ship", "replicate_belt", "replicate_foundry")


def world(belt=True, done=NAMES[:2], **say):
    w = World({"body": ALL["body"], **{n: ALL[n] for n in NAMES}}, say=say)
    w.blueprints.update({n: {"id": i, "name": n} for n, i in (("methane_ship_1290", "bp-9"), ("methane_ship_450c", "bp-4"))})
    w.assemblies.append({"assembly_id": "f4", "label": "VN-Foundry-" + SITE, "node_id": SITE, "unit_count": 4, "health": 0.87, "site_autonomy_program_id": "e"})
    w.discovered = {"ast_s_1": {"orbital_elements": {"a": 1.3}}, **({"ast_c_1025": {"orbital_elements": {"a": 3.76}}} if belt else {})}
    for n in done:
        w.set(f"trial:{n}", {"phase": "done", "at": 0, "log": []})
    return w


def test_both_are_asked_one_after_the_other_and_switched_off():
    w = world().run(400)
    a, b, c, d = w.acts("configure_von_neumann")
    assert [x["enabled"] for x in (a, b, c, d)] == [True, False, True, False] and [(x["assembly_id"], x["daughter_carrier_blueprint_id"], x["target_units"]) for x in (a, c)] == [("a40", "bp-9", 40), ("f4", "bp-4", 4)]
    assert all(w.get(f"trial:{n}")["phase"] == "done" and w.get(f"trial:{n}")["off"] for n in NAMES[2:]) and len(w.sent) == 4


@pytest.mark.parametrize("w", [world(belt=False), world(done=NAMES[:1]), world(done=())])
def test_nothing_new_without_a_belt_body_or_before_the_first_two_are_over(w):
    w.blueprints.pop("lifter_heavy_v1", None)
    w.run(60)
    assert not [n for n in NAMES[2:] if (w.get(f"trial:{n}") or {}).get("phase", "start") != "start"]


def test_it_ends_when_it_has_eaten_its_parts():
    w = world().run(3)
    w.inv[SITE]["structural_parts"] -= 1001.0
    w.run(4)
    assert w.get("trial:replicate_belt")["phase"] == "done" and w.get("trial:replicate_belt")["off"]


def test_the_log_says_where_the_seeds_are():
    w = world()
    w.kits.append({"label": "VN-Seed:mn_factory_v3", "node_id": SITE})
    w.run(3)
    w.kits[0].update(node_id="site:ast_c_1025:0:0")
    w.run(20)
    log = w.get("trial:replicate_belt")["log"]
    assert log[0][6][1] == ["VN-Seed:mn_factory_v3", SITE, False] and log[-1][6][1][1] == "site:ast_c_1025:0:0"


def test_a_refusal_ends_each_after_one_order():
    w = world(configure_von_neumann="failed").run(60)
    assert len(w.sent) == 2 and all(w.get(f"trial:{n}")["phase"] == "done" for n in NAMES[2:])


def test_an_answer_that_is_late_is_waited_for():
    w = world(configure_von_neumann="unresolved").run(60)
    assert len(w.sent) == 1
