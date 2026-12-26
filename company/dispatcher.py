"""The only component that may send orders.

A planner hands over a batch with its cost and a reason. The dispatcher asks the
proven gates, records the order, sends it, and waits for the receipts. "Accepted"
is never treated as "done". If the connection drops after sending, the money stays
promised: the order is `unresolved` until receipts arrive, or until the same key has
been resent and the world has been looked at again. An unresolved order blocks new
spending, so two planners cannot spend the same dollars.

`send_all` sends several orders in one tick. Receipts carry no order id, but the server
works through its queue in order and answers every action in the tick it runs (checked on
1,147 orders and 99,000 receipts, 25 December: a refused action never stopped the next).
So receipts are given out by position. Each order keeps its own key, so a crash is mended
as before. Every receipt must fit its action; one that does not ends this for good.
"""
from __future__ import annotations

import json
import time

from rules import bridge

DUPLICATE_WAIT_S = 16.0     # three ticks: a batch that is still queued runs within one
ENGINE_ERRORS = {"engine_error", "invalid_input"}
TOGETHER, TOGETHER_ACTIONS = 12, 200          # orders and actions sent in one tick
# How a receipt that went well begins, for the kinds that may go together. Repairs never do: robots at the stations report them unasked. Launches from the Earth do
# since 25 December; should two of them be taken for each other, the world tells (FlightPlanner: a rocket that was launched and still stands there is launched again).
SAYS = {"build_assembly": ("fabricated", "built", "packed"), "spot_trade": ("bought", "sold"), "refuel_assembly": ("refueled",), "bind_flight_software": ("bound",),
        "bind_site_autonomy": ("bound",), "scrap_assembly": ("scrapped",), "expand_facility": ("expanded",), "deploy_kit": ("deployed",), "launch_transit": ("ORBIT ACHIEVED",)}


class Result:
    def __init__(self, state, receipts=(), reason=""):
        self.state, self.receipts, self.reason = state, list(receipts), reason

    @property
    def ok(self):
        return self.state == "done"

    def summaries(self):
        return [str(r.get("summary")) for r in self.receipts]

    def refusals(self):
        return [str(r.get("summary")) for r in self.receipts if not r.get("ok")]


class Dispatcher:
    def __init__(self, api, ledger, log, *, wait_s=75.0, sleep=time.sleep, clock=time.monotonic):
        self.api, self.ledger, self.log = api, ledger, log
        self.wait_s, self.sleep, self.clock = wait_s, sleep, clock

    # -- money
    def can_commit(self, cash, amount) -> tuple[bool, str]:
        d = bridge.reserve_decision(cash=int(cash), reserved=int(self.ledger.reserved()), cost=int(amount))
        return d["allow"], d["reason"]

    # -- sending
    def send(self, *, key, planner, actions, reason, cost=0.0, commitment=None, cash=None, tick=0,
             depends_verified=None) -> Result:
        """Send one batch and wait for its receipts.

        depends_verified: None if the batch has no earlier step to rely on, else
        whether that step has been confirmed. Irreversible batches must pass it.
        """
        row = self._open(key, planner, actions, reason, cost, commitment, cash, tick, depends_verified)
        return row if isinstance(row, Result) else self._deliver(row)

    def _open(self, key, planner, actions, reason, cost=0.0, commitment=None, cash=None, tick=0, depends_verified=None, beside=()):
        """The order's row, or a Result if it is settled or refused. `beside`: orders opened a moment ago for the same tick, and not sent yet."""
        row = self.ledger.order(key)
        if row and row["state"] in ("done", "failed"):
            return Result(row["state"], json.loads(row["receipts"] or "[]"), "already settled")
        if row is None:
            gate = bridge.irreversible_decision(depends_on_step=depends_verified is not None,
                                                dependency_verified=bool(depends_verified))
            if not gate["allow"]:
                return self._refuse(tick, planner, key, gate["reason"])
            if cost > 0 and cash is not None:
                held = self.ledger.reserved(excluding=commitment)
                gate = bridge.reserve_decision(cash=int(cash), reserved=int(held), cost=int(cost))
                if not gate["allow"]:
                    return self._refuse(tick, planner, key, gate["reason"])
            blockers = [o["key"] for o in self.ledger.unresolved() if o["key"] not in beside]
            if blockers and cost > 0:
                return self._refuse(tick, planner, key, f"waiting for unresolved order {blockers[0]}")
            self.ledger.open_order(key, planner, commitment, reason, cost, actions, self.api.latest_seq(), tick)
            self.log("order", key=key, planner=planner, reason=reason, cost=round(cost), actions=len(actions))
            row = self.ledger.order(key)
        return row

    def send_all(self, orders) -> list:
        """The results of several orders, each given as the arguments of `send`. Neighbours that may go together do; the others go one by one, in their place."""
        out, group = [None] * len(orders), []

        def flush():
            if len(group) == 1:
                out[group[0]] = self.send(**orders[group[0]])
            elif group:
                for i, r in zip(list(group), self._together([orders[i] for i in group])):
                    out[i] = r
            group.clear()

        for i, o in enumerate(orders):
            if self.ledger.get("dispatch:apart") or any(a["kind"] not in SAYS for a in o["actions"]) or self.ledger.order(o["key"]):
                flush()
                out[i] = self.send(**o)
                continue
            if len(group) >= TOGETHER or sum(len(orders[j]["actions"]) for j in group) + len(o["actions"]) > TOGETHER_ACTIONS or any(orders[j]["key"] == o["key"] for j in group):
                flush()
            group.append(i)
        flush()
        return out

    def _together(self, orders):
        out, rows, promised = [None] * len(orders), [], 0.0
        for i, o in enumerate(orders):
            cash = o.get("cash")
            r = self._open(**dict(o, cash=None if cash is None else cash - promised), beside=[row["key"] for _, row in rows])
            if isinstance(r, Result):
                out[i] = r
            else:
                rows.append((i, r))
                promised += o.get("cost") or 0.0
        mark, sent, lost, open_now = self.api.latest_seq(), [], None, {o["key"] for o in self.ledger.unresolved()}
        for i, row in rows:
            key, actions = row["key"], json.loads(row["actions"])
            if lost:                                            # nothing was sent for it: a certain no, and its planner asks again
                self.ledger.settle(key, "failed", [{"ok": False, "summary": f"not sent: {lost} went before it with no answer"}])
                out[i] = Result("failed", [], "not sent")
                continue
            self.ledger.set("dispatch:before", {**{k: n for k, n in (self.ledger.get("dispatch:before") or {}).items() if k in open_now}, key: sum(len(a) for _, _, a in sent)})
            try:
                self.api.submit(actions, key)
            except self.api.Rejected as exc:
                self.ledger.settle(key, "failed", [{"ok": False, "summary": f"rejected: {exc}"[:300]}])
                self.log("rejected", key=key, error=str(exc)[:300])
                out[i] = Result("failed", [{"ok": False, "summary": str(exc)[:300]}], "rejected")
                continue
            except Exception as exc:
                self.ledger.update_order(key, "unresolved", bump=True)
                self.log("send_unknown", key=key, error=type(exc).__name__)
                out[i], lost = Result("unresolved", [], "send outcome unknown"), key
                continue
            self.ledger.update_order(key, "sent", bump=True)
            sent.append((i, key, actions))
        want, end, got = sum(len(a) for _, _, a in sent), self.clock() + self.wait_s, []
        while sent:
            got = [r for r in final_receipts(self.api.receipts_after(mark)) if not str(r.get("summary")).startswith("robotic repair")]
            if len(got) >= want or self.clock() >= end:
                break
            self.sleep(1.0)
        at = 0
        for i, key, actions in sent:
            mine, at = got[at:at + len(actions)], at + len(actions)
            if len(mine) < len(actions):
                self.ledger.update_order(key, "unresolved", mine)
                self.log("no_receipt", key=key, got=len(mine), expected=len(actions))
                out[i] = Result("unresolved", mine, "receipts missing")
                continue
            if not all(fits(a, r) for a, r in zip(actions, mine)):
                self.ledger.set("dispatch:apart", key)          # the order of the answers is not what it was: one at a time from now on, also after a restart
                self.log("receipts_mixed", key=key, receipts=[str(r.get("summary"))[:120] for r in mine][:4])
                mine = [dict(r, ok=False) for r in mine]        # nobody builds on it: the planners read the world
            state = "done" if all(r.get("ok") for r in mine) else "failed"
            self.ledger.settle(key, state, mine)
            if state == "failed":
                self.log("receipt_failed", key=key, refusals=[str(r.get("summary"))[:220] for r in mine if not r.get("ok")])
            out[i] = Result(state, mine)
        return out

    def _refuse(self, tick, planner, key, reason):
        if self.ledger.note(tick, planner, "refused", f"{key}: {reason}"):
            self.log("refused", key=key, planner=planner, reason=reason)
        return Result("refused", [], reason)

    def _deliver(self, row) -> Result:
        key, actions = row["key"], json.loads(row["actions"])
        if row["state"] in ("sending", "unresolved"):
            try:
                ack = self.api.submit(actions, key)
            except self.api.Rejected as exc:            # definite: the batch never entered the queue
                self.ledger.settle(key, "failed", [{"ok": False, "summary": f"rejected: {exc}"[:300]}])
                self.log("rejected", key=key, error=str(exc)[:300])
                return Result("failed", [{"ok": False, "summary": str(exc)[:300]}], "rejected")
            except Exception as exc:                    # unknown: it may or may not have arrived
                self.ledger.update_order(key, "unresolved", bump=True)
                self.log("send_unknown", key=key, error=type(exc).__name__)
                return Result("unresolved", [], "send outcome unknown")
            self.ledger.update_order(key, "sent", bump=True)
            if ack.get("deduplicated"):
                self.log("deduplicated", key=key)
                r = self._collect(key, row["seq0"], len(actions), wait_s=DUPLICATE_WAIT_S)
                if r.state == "unresolved":     # the server ran it long ago and its receipts are gone: planners read the world instead
                    self.ledger.settle(key, "failed", r.receipts + [{"ok": False, "summary": "duplicate without receipts"}])
                    self.log("reconciled", key=key, by="duplicate", note="receipts lost; state is read from the world")
                    return Result("failed", r.receipts, "duplicate without receipts")
                return r
        return self._collect(key, row["seq0"], len(actions))

    def _collect(self, key, seq0, n, wait_s=None) -> Result:
        end = self.clock() + (self.wait_s if wait_s is None else wait_s)
        got = []
        while True:
            got = self._answers(key, seq0, json.loads(self.ledger.order(key)["actions"]))
            if len(got) >= n:
                got = got[:n]
                state = "done" if all(r.get("ok") for r in got) else "failed"
                self.ledger.settle(key, state, got)
                if state == "failed":
                    self.log("receipt_failed", key=key, refusals=[str(r.get("summary"))[:220] for r in got if not r.get("ok")])
                return Result(state, got)
            if self.clock() >= end:
                break
            self.sleep(1.0)
        self.ledger.update_order(key, "unresolved", got)
        self.log("no_receipt", key=key, got=len(got), expected=n)
        return Result("unresolved", got, "receipts missing")

    def _answers(self, key, seq0, actions):
        """The receipts since the order was opened, without those that answer the orders sent before it in the same tick."""
        return ours(final_receipts(self.api.receipts_after(seq0)), actions)[(self.ledger.get("dispatch:before") or {}).get(key, 0):]

    def reconcile(self, tick, window) -> None:
        """Finish orders left open by a crash or a dropped connection."""
        for row in self.ledger.unresolved():
            n = len(json.loads(row["actions"]))
            got = self._answers(row["key"], row["seq0"], json.loads(row["actions"]))
            if len(got) >= n:
                got = got[:n]
                self.ledger.settle(row["key"], "done" if all(r.get("ok") for r in got) else "failed", got)
                self.log("reconciled", key=row["key"], by="receipts")
            elif tick - row["tick"] <= window:
                self._deliver(dict(row, state="unresolved"))      # same key: the server drops a duplicate
            else:
                # Too old to resend or to hear about. Release the claim; planners look at the world, not at this order.
                self.ledger.settle(row["key"], "failed", got + [{"ok": False, "summary": "expired without receipts"}])
                self.log("reconciled", key=row["key"], by="expiry", note="receipts lost; state is read from the world")


def send_all(dispatcher, orders) -> list:
    """Together if the dispatcher can, else one by one."""
    return dispatcher.send_all(orders) if hasattr(type(dispatcher), "send_all") else [dispatcher.send(**o) for o in orders]


def fits(action, receipt):
    """Can this be the answer to that action? A refusal has no fixed words, so only what went well can be told apart."""
    said = str(receipt.get("summary"))
    if not receipt.get("ok"):
        return True
    name = action.get("assembly_id") if action["kind"] in ("refuel_assembly", "expand_facility") else action.get("commodity") if action["kind"] == "spot_trade" else action.get("label") if action["kind"] == "build_assembly" else None
    if action["kind"] == "refuel_assembly" and not str(name).startswith("asm-"):
        name = None                             # a rocket of the same order is called by its label, and the answer gives its number
    return said.startswith(SAYS[action["kind"]]) and (not name or str(name) in said)


def ours(receipts, actions):
    """Receipts carry no order id. A repair report can never answer a batch that asked for no repair."""
    if any(a["kind"] == "repair_assembly" for a in actions):
        return receipts
    return [r for r in receipts if not str(r.get("summary")).startswith("robotic repair")]


def final_receipts(receipts):
    """Drop the interim 'queued for a pass' receipt of a deferred command once its real one arrived."""
    out, waiting = [], {}
    for r in receipts:
        cid = r.get("command_id")
        interim = cid and r.get("execute_tick") is not None and (r.get("tick") or 0) < r["execute_tick"]
        if interim:
            waiting[cid] = r
        else:
            waiting.pop(cid, None)
            out.append(r)
    return out
