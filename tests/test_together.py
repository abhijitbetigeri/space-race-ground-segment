"""Several orders in one tick. The server answers every action in the order it was queued, in the tick it runs, and its answers carry no order id."""
import json

import pytest

from company.dispatcher import SAYS, TOGETHER, Dispatcher, send_all
from company.ledger import Ledger

GOOD = {"build_assembly": "built '{label}' (asm-9) at earth", "spot_trade": "bought 5.00t {commodity} at earth for $1", "scrap_assembly": "scrapped 'x' (asm-1, x1)", "expand_facility": "expanded 'm' ({assembly_id}) at s",
        "refuel_assembly": "refueled {assembly_id} at earth: onboard now 5t", "repair_assembly": "robotic repair restored {assembly_id} to 100%", "launch_transit": "ORBIT ACHIEVED (flt-1)"}


class Server:
    """Every batch that arrived runs in the next tick, one receipt for each action."""
    class Rejected(RuntimeError):
        pass

    def __init__(self):
        self.t, self.queue, self.out, self.seen, self.ticks, self.stray, self.swap = 0.0, [], [], {}, 0, [], False
        self.refuse, self.reject, self.drop, self.lose = set(), set(), set(), set()

    def latest_seq(self):
        return len(self.out)

    def receipts_after(self, mark):
        return self.out[mark:] if mark >= 0 else [r for r in self.out if r["tick"] > -mark]

    def submit(self, actions, key):
        if key in self.reject:
            raise self.Rejected("no")
        if key in self.drop:
            raise OSError("cut")
        known = key in self.seen
        if not known:
            self.seen[key] = actions
            self.queue.append((key, actions))
        if key in self.lose:
            raise OSError("answer lost")
        return {"queued": len(actions), "deduplicated": known}

    def sleep(self, s):
        self.t += s
        if self.t // 5 > self.ticks:
            self.ticks = self.t // 5
            new = [{"tick": self.ticks, "ok": key not in self.refuse, "summary": GOOD[a["kind"]].format(**{"label": "", **a}) if key not in self.refuse else "insufficient stock"} for key, acts in self.queue for a in acts]
            self.queue, self.stray, new = [], [], [*self.stray, *(new[::-1] if self.swap else new)]
            self.out += new


@pytest.fixture
def made(tmp_path):
    s, said = Server(), []
    led = Ledger(tmp_path / "l.db")
    return s, led, Dispatcher(s, led, lambda e, **k: said.append((e, k)), sleep=s.sleep, clock=lambda: s.t), said


def order(key, *actions, **k):
    return dict({"key": key, "planner": "p", "reason": "r", "tick": 1, "actions": list(actions)}, **k)


build = lambda n: {"kind": "build_assembly", "label": f"lift-{n}", "blueprint_id": "b", "node_id": "earth"}
buy = lambda c="lox": {"kind": "spot_trade", "commodity": c, "delta_tonnes": 5.0, "node_id": "earth"}


def test_six_orders_take_the_time_of_one(made):
    s, led, d, _ = made
    r = d.send_all([order(f"k{i}", build(i), buy()) for i in range(6)])
    assert [x.state for x in r] == ["done"] * 6 and s.t <= 6 and [f"lift-{i}" in x.summaries()[0] for i, x in enumerate(r)] == [True] * 6
    assert not led.unresolved() and all(led.order(f"k{i}")["state"] == "done" for i in range(6))


def test_a_refusal_falls_on_its_own_order(made):
    s, _, d, _ = made
    s.refuse.add("k1")
    r = d.send_all([order("k0", build(0)), order("k1", buy(), buy("lch4")), order("k2", build(2))])
    assert [x.state for x in r] == ["done", "failed", "done"] and len(r[1].refusals()) == 2


def test_a_batch_the_server_rejects_leaves_the_others_in_place(made):
    s, _, d, _ = made
    s.reject.add("k0")
    r = d.send_all([order("k0", build(0)), order("k1", build(1)), order("k2", buy())])
    assert [(x.state, x.reason) for x in r] == [("failed", "rejected"), ("done", ""), ("done", "")] and "lift-1" in r[1].summaries()[0]


@pytest.mark.parametrize("arrived", [True, False])
def test_a_cut_connection_leaves_one_order_open_and_the_later_ones_unsent(made, arrived):
    s, led, d, _ = made
    (s.lose if arrived else s.drop).add("k1")
    r = d.send_all([order("k0", build(0)), order("k1", build(1)), order("k2", build(2))])
    assert [x.state for x in r] == ["done", "unresolved", "failed"] and "k2" not in s.seen and [o["key"] for o in led.unresolved()] == ["k1"]
    s.lose.clear(), s.drop.clear()
    s.sleep(6)
    d.reconcile(2, 60)
    for _ in range(30):
        s.sleep(1)
    d.reconcile(3, 60)
    assert led.order("k1")["state"] == "done" and list(s.seen).count("k1") == 1


def test_repairs_go_alone_and_in_their_place(made):
    s, _, d, _ = made
    r = d.send_all([order("a", build(0)), order("b", {"kind": "repair_assembly", "assembly_id": "asm-5"}), order("c", build(1)), order("d", build(2)), order("e", {"kind": "launch_transit", "assembly_id": "asm-7"})])
    assert [x.state for x in r] == ["done"] * 5 and list(s.seen) == list("abcde")
    ticks = [next(q["tick"] for q in s.out if q["summary"] == x.summaries()[0]) for x in r]
    assert ticks[2] == ticks[3] == ticks[4] and len(set(ticks)) == 3


def test_robots_that_report_a_repair_unasked_shift_nothing(made):
    s, _, d, _ = made
    s.stray = [{"tick": 1, "ok": True, "summary": "robotic repair restored asm-3 to 100%"}]
    r = d.send_all([order("k0", build(0)), order("k1", build(1))])
    assert [x.state for x in r] == ["done", "done"] and "lift-1" in r[1].summaries()[0]


def test_answers_in_another_order_end_it_for_good(made, tmp_path):
    s, led, d, said = made
    s.swap = True
    r = d.send_all([order("k0", build(0)), order("k1", buy())])
    assert [x.state for x in r] == ["failed", "failed"] and "receipts_mixed" in [e for e, _ in said]
    s.swap = False
    again = Dispatcher(s, Ledger(tmp_path / "l.db"), lambda *a, **k: None, sleep=s.sleep, clock=lambda: s.t)
    t = s.t
    assert [x.state for x in again.send_all([order("k2", build(2)), order("k3", build(3))])] == ["done", "done"] and s.t - t > 5


def test_the_money_of_the_whole_tick_is_counted(made):
    s, led, d, _ = made
    from rules import bridge
    cash = next(c for c in range(2_000_000, 80_000_000, 1_000_000) if bridge.reserve_decision(cash=c, reserved=0, cost=1_000_000)["allow"])
    r = d.send_all([order(f"k{i}", build(i), cost=1_000_000, cash=cash) for i in range(3)])
    assert [x.state for x in r] == ["done", "refused", "refused"] and list(s.seen) == ["k0"]


def test_an_open_order_of_before_still_blocks_spending(made):
    s, _, d, _ = made
    s.lose.add("old")
    assert d.send(**order("old", buy())).state == "unresolved"
    assert [x.state for x in d.send_all([order("k0", build(0), cost=5, cash=1e9), order("k1", build(1), cost=5, cash=1e9)])] == ["refused", "refused"]


def test_a_settled_key_is_not_sent_again_and_groups_have_a_size(made):
    s, _, d, _ = made
    d.send(**order("k0", build(0)))
    r = d.send_all([order("k0", build(0)), order("k1", build(1))])
    assert r[0].reason == "already settled" and r[1].state == "done"
    t = s.t
    assert all(x.ok for x in d.send_all([order(f"m{i}", build(i)) for i in range(TOGETHER + 1)])) and 5 < s.t - t <= 12


def test_a_simple_dispatcher_gets_them_one_by_one():
    class Plain:
        def send(self, **k):
            return k["key"]
    assert send_all(Plain(), [order("a"), order("b")]) == ["a", "b"] and "repair_assembly" not in SAYS and "launch_transit" in SAYS
