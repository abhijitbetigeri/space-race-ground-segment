"""The launch is asked several times in a round, between the orders of the other planners. That changes how soon a step is taken, not which."""
import re
import types

import pytest

from company import trials as T
from company.service import Company
from tests import test_volley as V

Q, NODE = V.Q, V.NODE
WIDE = {"to": "ast_s_0553", "window": [174_600, 176_400]}


def game(ships=1, parts=186.0, targets=(WIDE,), **say):
    w = V.world(ships=ships, parts=parts, targets=targets, **say)
    w.looked, w.open = [], []
    w.unresolved = lambda: [{"key": k} for k, (state, _) in w.sent.items() if state == "unresolved"]
    return w


def tick(w, n=1):
    for _ in range(n):
        w.pass_()
        w.tick += 1


def look(w):
    """A look takes a tick, and what it shows is what stands there then."""
    tick(w)
    w.looked.append(w.tick)
    return w


def rounds(w, to, long, stops=0):
    """`long`: ticks of a round, `stops`: how often in it hurry() is called."""
    while w.tick < to:
        begun, w.t.looks = w.tick, 0
        w.t.step(w)
        for _ in range(stops):
            tick(w)
            w.t.hurry(lambda: look(w), w.cfg)
        tick(w, max(1, long - (w.tick - begun)))
    return w


def order(w):
    """The keys in their order, all fillings of one ship as one."""
    out = []
    for k in w.sent:
        k = re.sub(r"-fuel-\d+$", "-fuel", re.sub(r"-launch-(\d+)-\d+$", r"-launch-\1", k))
        out += [k] if k not in out else []
    return out


@pytest.mark.parametrize("long", [10, 30])
def test_the_orders_and_their_sequence_are_those_of_one_step_per_round(long):
    slow, fast = rounds(game(), 176_300, long), rounds(game(), 176_300, long, stops=4)
    assert order(slow) == order(fast) and len(order(fast)) >= 9
    assert V.flown(slow) == V.flown(fast) == [("vl-1", "ast_s_0553")]
    for w in (slow, fast):                                   # apart from the fuel, which is what the store holds at that moment
        w.rest = [a for k, (_, acts) in w.sent.items() if "-fuel-" not in k for a in acts if a["kind"] != "launch_transit"]
    assert slow.rest == fast.rest


@pytest.mark.parametrize("long", [45, 75])
def test_in_long_rounds_only_the_extra_looks_let_it_leave(long):
    """With one look per round a tank that was full has lost a quarter of its hydrogen before anybody asks whether the ship can go."""
    slow, fast = (V.ships(rounds(game(), 176_300, long, stops))["vl-1"] for stops in (0, 4))
    assert slow.get("left") is None and fast["left"] < 175_300 and fast["aboard"]


def test_never_more_looks_than_the_cap_and_none_without_need():
    w = game()
    for _ in range(12):
        w.looked, w.t.looks = [], 0
        w.t.step(w)
        for _ in range(9):
            tick(w)
            w.t.hurry(lambda: look(w), w.cfg)
        assert len(w.looked) <= T.MORE_LOOKS
    w = rounds(game(), 176_300, 30, stops=4)
    assert V.ships(w)["vl-1"]["phase"] in ("fly", "land", "done")
    w.looked, w.t.looks = [], 0
    w.t.hurry(lambda: pytest.fail("nothing is still to leave"), w.cfg)
    for n in ("colony", "launch_site"):
        w = game()
        w.cfg["trials"][n]["off"] = True
        w.t.hurry(lambda: pytest.fail(f"{n} is off"), w.cfg)


def test_no_look_and_no_order_while_an_answer_is_open():
    w = game(build_assembly="unresolved")
    w.t.step(w)
    while not w.unresolved():
        tick(w)
        w.t.step(w)
    sent = dict(w.sent)
    w.t.hurry(lambda: pytest.fail("an order has no answer yet"), w.cfg)
    assert w.sent == sent


def test_a_view_from_before_the_last_order_decides_nothing():
    w = game()
    begun = w.tick
    w.t.step(w)
    for _ in range(4):
        tick(w, 2)
        w.t.hurry(lambda: look(w), w.cfg)
    assert w.acts("build_assembly")
    now, sent, was = w.tick, dict(w.sent), dict(w.kv)
    w.tick = begun                                           # the view of the round, up to a minute old
    w.t.step(w)
    assert w.sent == sent and w.kv == was
    assert T.set_aside(w, w)[Q["body"]] >= 1e9               # and the mine planner takes no parts by it: it would count those that are gone
    w.tick = now + 1
    assert T.set_aside(w, w).get(Q["body"], 0.0) < 200


def test_the_view_that_built_the_ship_is_not_followed_by_an_older_one_without_it():
    w = game(targets=({"to": "ast_s_0553", "window": [174_200, 176_400]},))
    while (V.ships(w).get("vl-1") or {}).get("phase") != "queue" if w.get("trial:colony").get("run") == 2 else True:
        w.t.step(w)
        tick(w, 3)
    old, ship = w.tick, w.asm("vl-1")
    tick(w, 5)
    w.t.hurry(lambda: look(w), w.cfg)
    assert V.ships(w)["vl-1"]["phase"] == "fill"
    w.tick, w.assemblies = old - 5, [a for a in w.assemblies if a is not ship]
    w.t.step(w)
    assert V.ships(w)["vl-1"]["phase"] == "fill"             # and not "the ship is gone"


def test_the_service_asks_at_every_stop_with_its_own_look():
    c, seen = Company.__new__(Company), []
    c.cfg = {"x": 1}
    c.look = lambda: None
    c.mining = types.SimpleNamespace(tend=lambda look: seen.append("mines"))
    c.trials = types.SimpleNamespace(hurry=lambda look, cfg: seen.append((look is c.look, cfg)))
    c._tend()
    assert seen == ["mines", (True, {"x": 1})]
    text = (T.ROOT / "company/service.py").read_text()
    assert text.count("self.trials.looks = 0") == 1 and text.count("self.trials.hurry(self.look, self.cfg)") == 2


def test_an_older_view_does_not_undo_what_a_newer_one_showed():
    w = game(targets=({"to": "ast_s_0553", "window": [174_200, 176_400]},))
    rounds(w, 174_400, 10, stops=2)
    w.t.hurry(lambda: look(w), w.cfg)
    assert V.ships(w)["vl-1"]["phase"] == "fill"
    w.set("volley_acted", None)                              # the newer look brought no order, only a reading
    was = dict(w.kv)
    w.tick -= 5
    V.begin(w, "ast_s_0553")                                 # what the older view shows differently
    w.t.step(w)
    assert w.kv == was
    w.tick += 6
    w.t.step(w)
    assert w.kv != was


def test_no_other_trial_is_asked_again():
    w = game()
    w.cfg["trials"]["designs_2"] = True
    w.t._designs_2 = lambda *a: pytest.fail("once per round is enough for this one")
    w.t.hurry(lambda: look(w), w.cfg)
    assert w.looked
