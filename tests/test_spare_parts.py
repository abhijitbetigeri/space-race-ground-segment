"""A mine that is short of parts for a ship takes one idle group of machines apart, once and never one that works."""
import pytest

from tests.test_trials import ALL, World

Q = {k: x for k, x in ALL["spare_parts"].items() if k not in ("off", "after")}          # `after`: see test_volley.py
BODY, GROUP = next(iter(Q["groups"].items()))
NODE = f"site:{BODY}:0:0"


def world(parts=1_000.0, duty=0.0, tick=Q["from_tick"], trials=None, silicon=0.0, **say):
    w = World({"body": BODY, "spare_parts": Q, **(trials or {})}, say=say)
    w.tick, w.assemblies = tick, []
    for b, g in Q["groups"].items():
        w.assemblies += [{"assembly_id": f"id-{x}", "label": x, "node_id": f"site:{b}:0:0", "unit_count": 444, "health": 0.96, "policy": {"duty_cycle": duty}} for x in (g, "mn-ore-f-23")]
        w.inv[f"site:{b}:0:0"] = {"structural_parts": parts if b == BODY else 9_000.0, "silicon": silicon}
    return w


scrapped = lambda w: [a["assembly_id"] for a in w.acts("scrap_assembly")]


def test_the_group_goes_once_when_parts_are_short():
    w = world().run(200)
    assert scrapped(w) == [f"id-{GROUP}"] and {a["kind"] for _, acts in w.sent.values() for a in acts} == {"scrap_assembly"}
    assert set(w.get("trial:spare_parts")["did"]) == {BODY}


@pytest.mark.parametrize("how", [dict(parts=Q["below_t"]), dict(duty=0.3), dict(tick=Q["from_tick"] - 60), dict(silicon=500.0)])
def test_nothing_is_taken_apart_with_parts_enough_or_a_group_at_work_or_too_early_or_with_silicon(how):
    assert not scrapped(world(**how).run(50))


def test_a_group_that_is_lent_or_stands_elsewhere_stays():
    w = world(trials={"launch_site": dict(ALL["launch_site"], drill=GROUP, off=False)})
    w.set("trial:launch_site", {"phase": "fill", "log": []})
    w.t._launch_site = lambda v, spec, st: st
    assert not scrapped(w.run(20))
    w = world()
    w.asm(GROUP)["node_id"] = "site:ast_c_0072:0:0"
    assert not scrapped(w.run(20))


def test_a_late_answer_is_not_taken_for_a_second_order():
    w = world(scrap_assembly="unresolved").run(20)
    assert len(w.sent) == 1 and not (w.get("trial:spare_parts") or {}).get("did")
    w.say = {}
    assert scrapped(w.run(20)) == [f"id-{GROUP}"]


def test_a_refusal_is_noted_and_not_repeated():
    w = world(scrap_assembly="failed").run(50)
    assert len(w.sent) == 1 and w.get("trial:spare_parts")["did"][BODY][1] is False
