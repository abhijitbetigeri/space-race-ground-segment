"""The only component that may send orders.

A planner hands over a batch with its cost and a reason. The dispatcher asks the
proven gates, records the order, sends it, and waits for the receipts. "Accepted"
is never treated as "done". If the connection drops after sending, the money stays
promised: the order is `unresolved` until receipts arrive, or until the same key has
been resent and the world has been looked at again. An unresolved order blocks new
spending, so two planners cannot spend the same dollars.
"""
from __future__ import annotations

import json
import time

from rules import bridge

DUPLICATE_WAIT_S = 16.0     # three ticks: a batch that is still queued runs within one
ENGINE_ERRORS = {"engine_error", "invalid_input"}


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
            blockers = [o["key"] for o in self.ledger.unresolved()]
            if blockers and cost > 0:
                return self._refuse(tick, planner, key, f"waiting for unresolved order {blockers[0]}")
            self.ledger.open_order(key, planner, commitment, reason, cost, actions, self.api.latest_seq(), tick)
            self.log("order", key=key, planner=planner, reason=reason, cost=round(cost), actions=len(actions))
            row = self.ledger.order(key)
        return self._deliver(row)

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
            got = ours(final_receipts(self.api.receipts_after(seq0)), json.loads(self.ledger.order(key)["actions"]))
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

    def reconcile(self, tick, window) -> None:
        """Finish orders left open by a crash or a dropped connection."""
        for row in self.ledger.unresolved():
            n = len(json.loads(row["actions"]))
            got = ours(final_receipts(self.api.receipts_after(row["seq0"])), json.loads(row["actions"]))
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
