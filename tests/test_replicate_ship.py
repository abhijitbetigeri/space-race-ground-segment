"""Replication once more, with a carrier that can fly. Only after the first trial has ended, and switched off again like it."""
import copy

from tests.test_trials import SITE, SPEC, World


def world(first="done", carrier=True, **say):
    w = World({"body": "ast_m_0119", "replicate": SPEC["replicate"], "replicate_ship": SPEC["replicate_ship"]}, say=say)
    if carrier:
        w.blueprints["lifter_heavy_v1"] = {"id": "bp-1", "name": "lifter_heavy_v1"}
    if first:
        w.set("trial:replicate", {"phase": first, "at": 0, "log": [], "unit": "a40", "parts": 24000.0, "bodies": []})
    return w


def test_it_names_the_ship_and_is_switched_off_again():
    w = world().run(120)
    on, off = w.acts("configure_von_neumann")
    assert on["daughter_carrier_blueprint_id"] == "bp-1" and on["enabled"] and on["target_units"] == 40 and not off["enabled"]
    assert w.get("trial:replicate_ship")["phase"] == "done" and w.tick > 100 + SPEC["replicate_ship"]["ticks"]


def test_it_waits_for_the_first_trial_and_for_the_design():
    assert not world(carrier=False).run(20).sent
    w = world(first="watch")
    w.cfg["trials"] = copy.deepcopy(w.cfg["trials"])
    w.t._replicate = lambda v, spec, st, name="replicate": (_ for _ in ()).throw(AssertionError(name)) if name != "replicate" else st
    w.run(5)


def test_it_ends_when_it_has_eaten_its_parts():
    w = world().run(3)
    w.inv[SITE]["structural_parts"] -= 1001.0
    w.run(4)
    assert w.get("trial:replicate_ship")["phase"] == "done" and w.get("trial:replicate_ship")["off"]


def test_a_refusal_is_the_answer():
    w = world(configure_von_neumann="failed").run(30)
    assert len(w.sent) == 1 and w.get("trial:replicate_ship")["phase"] == "done"
