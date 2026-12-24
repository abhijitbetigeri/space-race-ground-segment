import pytest

from tools import colony
from tools.colony_frame import option

FRAME = dict(gap_at_end=1000., hubs=[dict(node="hub", available=dict(metals=10.))], site=dict(node="moon", inventory=dict(parts=5., silicon=None)))


def make(id, delta=(1, 2, 3), **kw):
    return option(id, "s", id, **dict(dict(feasible=True, delta=delta), **kw))


def test_only_a_safe_and_known_gain_is_recommended():
    say = lambda **kw: colony.verdict(make("a", **kw))[0]
    assert say() == "recommend for review"
    assert say(assumptions=[("reserve", "assumed")]) == "measure" and say(assumptions=[("price", "inferred")]) == "recommend for review"
    assert say(feasible=None) == "measure" and say(delta=None) == "measure"
    assert say(feasible=False) == "hold" and say(delta=(-3, -2, 0)) == "hold" and say(delta=(0, 2, 3)) == "hold"
    assert say(stresses={"no salvage": -1}) == "hold"


def test_a_result_that_makes_no_sense_is_refused():
    for bad in (dict(delta=(3, 2, 1)), dict(delta=(0, float("nan"), 1)), dict(spend=-1), dict(assumptions=[("x", "sure")]), dict(feasible=1.5)):
        with pytest.raises(ValueError):
            make("a", **bad)
    with pytest.raises(ValueError):
        colony.rank([make("a"), make("a")], FRAME)


def test_nothing_is_counted_twice():
    rows, both = colony.rank([make("a", (5, 6, 7), consumes=dict(hub=dict(metals=6.))), make("b", consumes=dict(hub=dict(metals=6.))),
                              make("c", consumes=dict(hub=dict(metals=4.)), uses=["ship"]), make("d", uses=["ship"]), make("e", consumes=dict(moon=dict(silicon=1.)))], FRAME)
    assert both["ids"] == ["a", "c"] and both["delta"] == dict(low=6, base=8, high=10)          # b wants gone metal, d the same ship, e an unmeasured store
    assert rows[0]["id"] == "a" and rows[0]["gap_left"] == 994


def test_a_failed_study_is_reported(monkeypatch):
    monkeypatch.setattr(colony.colony_frame, "load", lambda d: {})
    name, options, error = colony.study(("no_such_study", "x"))
    assert options == [] and "ModuleNotFoundError" in error
