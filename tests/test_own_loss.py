"""The rule for a ship without a cooler that carries something: filled, it stands a few ticks, and it leaves only if its own loss of hydrogen allows the
landing. to-1 (tick 169,839) left without this rule and its hydrogen was gone 72 ticks later."""
import copy
import math

import pytest

from company import trials as T
from tests.test_take_off import Mine, Q, state, world as base


class Tank(Mine):
    boil, filled = 0.008, ()                                 # what a full ship loses per tick; the orders that are in its tanks

    def happen(self):
        super().happen()
        ship = self.asm(T.TAKE_OFF)
        if ship and ship.get("fuel_lh2_t"):
            ship["fuel_lh2_t"] *= 1 - self.boil
        for key, (state_, acts) in list(self.sent.items()):
            if ship and state_ == "done" and key not in self.filled and acts[0]["kind"] == "refuel_assembly":
                self.filled = (*self.filled, key)
                ship.update(fuel_lh2_t=ship.get("fuel_lh2_t", 0.0) + acts[0]["lh2_tonnes"], fuel_lox_t=acts[0]["lox_tonnes"])


def world(boil=0.008, own=True, **k):
    w = base(**k)
    w.__class__, w.boil, w.tick = Tank, boil, 171_290          # a few ticks later a short flight is in reach
    w.set("trial:replicate_ice", {"phase": "done", "at": 0, "log": []})
    w.cfg = copy.deepcopy(w.cfg)
    w.cfg["trials"]["take_off"].update({"own_loss": True} if own else {})
    return w


def test_the_ship_stands_first_and_then_leaves():
    w = world().run(60)
    st = state(w)
    assert st["phase"] == "fly" and st["fade"] == T.OWN_FADE and st["left"] - st["first"][0] >= T.SETTLE and len(w.acts("refuel_assembly")) == 1
    _, hours, _ = st["log"][-1][1]
    assert 34 * math.exp(-T.OWN_FADE * hours / 8.64) > .1


@pytest.mark.parametrize("boil", [0.017, 0.05])
def test_a_ship_that_loses_too_much_stays(boil):
    w = world(boil).run(250)
    assert state(w)["phase"] == "done" and not w.acts("launch_transit") and "over" in state(w)["why"] and state(w)["fade"] >= boil


def test_a_ship_that_never_shows_its_hydrogen_stays():
    w = world(1.0).run(250)
    assert state(w)["phase"] == "done" and not w.acts("launch_transit") and "never showed" in state(w)["why"]


def test_without_the_setting_nothing_changes():
    w = world(0.05, own=False).run(60)
    assert state(w)["phase"] == "fly" and "first" not in state(w) and not Q.get("own_loss")


def test_the_rule_asks_for_more_than_the_old_one():
    w = world()
    old, new = T.Trials.flight(w, Q, {"lh2": 34.0, "lox": 204.0}), T.Trials.flight(w, Q, {"lh2": 34.0, "lox": 204.0}, T.OWN_FADE)
    assert old and (new is None or new[1] < old[1])
