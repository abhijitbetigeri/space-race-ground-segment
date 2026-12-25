"""Keeps other companies' probes off the controls of our craft in orbit.

By the rules of 24 December a craft on the default bus setting takes orders from a probe clamped to it while it has no power, is latched off
or has no working controller. `configure_contact` with bus "sealed" shuts power and controls to every probe. It is free, it changes nothing
else by the documents, and "standby" undoes it. A sealed craft can still be clamped or hit.

Off unless the configuration has a `guard`: {"bus": "sealed", "most": 60}. One station first; the rest follow once that receipt was good.
Then ships go before stations: a ship that waits for fuel is worth a mine. Craft on the ground are out of reach of probes and are left alone.
"""
from __future__ import annotations

from .planners import aid

TRIES = 3


class Guard:
    name = "guard"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def step(self, v):
        spec = v.cfg.get("guard")
        if not spec:
            return
        st = self.l.get("guard") or {"n": 0, "sealed": [], "failed": {}, "sent": []}
        here = {aid(a): a for a in v.assemblies if not a.get("in_transit") and (v.nodes.get(a.get("node_id")) or {}).get("kind") == "orbital"}
        if not st["sent"]:
            done = set(st["sealed"])
            todo = [i for i, a in here.items() if i not in done and st["failed"].get(i, 0) < TRIES and v.in_contact(a["node_id"])]
            todo.sort(key=lambda i: (bool(here[i].get("site_autonomy_program_id")) and not here[i].get("stages_expended"), i))
            st["sent"] = todo[:spec["most"]] if done else todo[-1:]
            if not st["sent"] or (not done and sum(st["failed"].values()) >= TRIES):
                return
            self.l.set("guard", st)                 # what the order names, before it goes out: receipts are matched by position
        r = self.d.send(key=f"guard-{st['n']}", planner=self.name, tick=v.tick, reason=f"Shut the controls of {len(st['sent'])} craft in orbit to foreign probes",
                        actions=[{"kind": "configure_contact", "assembly_id": i, "bus": spec["bus"]} for i in st["sent"]])
        if r.state not in ("done", "failed"):
            return
        got = [bool(x.get("ok")) for x in r.receipts] if len(r.receipts) == len(st["sent"]) else [r.ok] * len(st["sent"])
        good = [i for i, ok in zip(st["sent"], got) if ok]
        for i, ok in zip(st["sent"], got):
            if not ok:
                st["failed"][i] = st["failed"].get(i, 0) + 1
        self.log("guard", sealed=len(good), refused=len(got) - len(good), result=r.summaries()[:2])
        known = {aid(a) for a in v.assemblies}
        st.update(n=st["n"] + 1, sent=[], sealed=[i for i in [*st["sealed"], *good] if i in known or i in good])
        self.l.set("guard", st)
