"""How hot may the ground of a body get? The limit is the operator's: see HOT_K."""
import pytest

from company import evidence

MINE = {"preserve": {"below": 0.94}, "dark_ticks": 0}


def body(a, e):
    return {"id": "rock", "kind": "asteroid", "orbital_elements": {"a": a, "e": e}}


@pytest.fixture(autouse=True)
def proven(monkeypatch):
    monkeypatch.setattr(evidence, "facts", lambda spec, node, book=None: {"all": ("measured", 1, 1, True)})


def go(node, mine):
    return evidence.ready({"name": "m", "land": True, "evidence": "x", "kits": [], "mine": mine}, node)


def test_ast_s_0234_may_be_mined_with_a_reserve_for_repairs_only():
    assert go(body(1.0669, 0.309), MINE) == (True, "")
    ok, why = go(body(1.0669, 0.309), {"dark_ticks": 0})
    assert not ok and "364 K" in why and "preserve" in why


@pytest.mark.parametrize("orbit", [(0.9771, 0.3085), (0.917, 0.306)])
def test_ast_s_0143_and_ast_s_0026_stay_shut(orbit):
    ok, why = go(body(*orbit), MINE)
    assert not ok and "above 365" in why


def test_a_cool_body_needs_nothing_new():
    assert go(body(1.4, 0.2), {"dark_ticks": 0}) == (True, "")
