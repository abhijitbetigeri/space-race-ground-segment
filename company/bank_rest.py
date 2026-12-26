"""Lets the banks of the mines rest: tried on one bank first, then given to the others site by site, and taken back if anything goes wrong.

A bank only stores. Under mine_bank_v4 it still runs at full duty, which keeps it 13 to 18 K warmer than a resting machine and wears it by
two thirds more. mine_bank_v12 rests it. Off unless the configuration has `bank_rest`:
    {"run": 1, "trial": "ast_m_0119", "then": ["ast_s_0026"]}           a higher `run` starts again after a stop

  trial   one bank on the new controller beside a like one on the old. Readings before and 5, 15 and 30 ticks after.
  roll    if the last reading passes: 100 banks a look, one site after another; one bank of each site stays on the old controller
          until the others have rested for 30 ticks there. Banks built later follow.
  undo    a reading failed on two looks in a row, or the server did not take an order: the old controller for all, then `stopped`

Everything is in the ledger under trial:bank_rest, written before an order goes out, so a restart goes on where it was. What an order did is
read from the machines, not from its receipt. company/mine.py leaves a bank on either controller alone.
"""
from __future__ import annotations

from statistics import median

from . import longevity, mine
from .planners import aid

KEY = "trial:bank_rest"
OLD, NEW = "mine_bank_v4", "mine_bank_v12"
MARKS = (5, 15, 30)
PER_LOOK = 100
COOLER_K, CHARGE, HEALTH = 8.0, 0.05, 2e-5      # cooler by at least, as the mean of the last four looks; share of charge it may lose; health it may lose beyond the control
STOCK, STOCK_LOOK = 0.01, 0.05                  # share of the stock that may go in the trial, and between two looks later
LIMIT_T = 1200.0                                # a quarter of one bank of 200: the limit is told and counted to the tonne
WORN = ("structural_parts", "avionics")         # repairs take these
SEEN_BY, TRIES = 8, 3


def judge(now, after):
    """What is wrong with a reading, as a list of reasons; empty if nothing is. `after` ticks have passed since the first bank began to rest."""
    bad = []
    if now["charge"] is None or now["charge"] < now["charge_before"] - CHARGE or now["charge"] < 0.5:
        bad.append("the battery is running down")
    if now["limit_told"] is None or now["limit_told"] < now["limit_counted"] - LIMIT_T:
        bad.append("the site's store limit fell")
    if now["stock_t"] < now["stock_before"] * (1.0 - now["stock_may_fall"]):
        bad.append("stock was lost")
    if after < MARKS[1] or not now["beside"]:
        return bad
    if now["lost"] > now["lost_control"] + HEALTH or now["lost_control"] <= 0.0:           # what could not be read has not passed
        bad.append("it wears faster than the control")
    if now["cooler_k"] is None or now["cooler_k"] < COOLER_K:
        bad.append(f"it is not {COOLER_K:.0f} K cooler than the control")
    return bad


def _mem(a):
    return a.get("site_autonomy_mem") or {}


def _charge(a):
    full = float(_mem(a).get("c") or 0.0) * int(a.get("unit_count") or 1)
    return None if a.get("battery_kwh") is None or full <= 0.0 else float(a["battery_kwh"]) / full


def _mid(xs):
    xs = [x for x in xs if x is not None]
    return median(xs) if xs else None


class BankRest:
    name = "bank-rest"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    # ------------------------------------------------------------ the world
    def _look(self, v):
        self.ids = {n: {n, (v.site_sw.get(n) or {}).get("id")} - {None} for n in (OLD, NEW)}
        self.names = {b.get("id"): b.get("name") for b in v.blueprints.values()}
        self.here = {}
        for a in v.assemblies:
            node = str(a.get("node_id"))
            if "ast_" in node and not a.get("in_transit") and mine._role(a.get("label")):
                self.here.setdefault(node, []).append(a)

    def _banks(self, node, program=None):
        return {aid(a): a for a in self.here.get(node, ()) if mine._role(a["label"])[0] == "bank" and float(a.get("health") or 0.0) > longevity.WRECK
                and (program is None or a.get("site_autonomy_program_id") in self.ids[program])}

    def _room(self, node):
        """The store limit as the planner counts it: 32 t and what every machine adds. The site told the same to the tonne at two sites."""
        def store(a):
            role, bp = mine._role(a["label"]), self.names.get(a.get("blueprint_id"))
            return mine.BLUEPRINTS[bp if bp in mine.BLUEPRINTS else mine.blueprint_for(role[0], role[1])]["store"] * int(a.get("unit_count") or 1)
        return 32.0 + sum(store(a) for a in self.here.get(node, ()) if a.get("health") is None or float(a["health"]) > longevity.WRECK)

    @staticmethod
    def _stock(v, node):
        return sum(max(0.0, float(q or 0.0)) for c, q in (v.inventories.get(node) or {}).items() if c not in WORN)

    # ------------------------------------------------------------ steps
    def step(self, v, wait=False):
        """`wait`: every order takes about a tick, so no further bank is bound; readings and the way back go on."""
        self.wait = wait
        cfg = v.cfg.get("bank_rest")
        if not cfg or not {OLD, NEW} <= set(v.site_sw):
            return
        old = self.l.get(KEY) or {}
        st = dict(old) if old.get("run") == cfg.get("run", 1) else {"run": cfg.get("run", 1), "phase": "trial", "n": 0, "tries": 0, "sites": [], "samples": []}
        if st["phase"] == "stopped" or v.tick <= st.get("tick", -1):
            return
        st["tick"] = v.tick
        self._look(v)
        if self._arrived(v, st):
            getattr(self, "_" + st["phase"])(v, st, cfg)
        self.l.set(KEY, st)

    def _say(self, v, st, step, **what):
        self.log("bank_rest", step=step, phase=st["phase"], site=st.get("site"), **what)
        self.l.note(v.tick, self.name, step, f"{st.get('site')}: " + ", ".join(f"{k} {x}" for k, x in what.items()))

    def _bind(self, v, st, node, ids, program, why):
        st["n"] += 1
        st["pending"] = {"key": f"bank-rest-{st['run']}-{st['n']}", "node": node, "ids": ids, "to": program, "why": why}
        self.l.set(KEY, st)                                  # first the ledger: after a crash the same order goes out under the same key
        self._arrived(v, st)

    def _arrived(self, v, st):
        """True when no order is open. An open one is sent until it is settled, and it has arrived when the machines show it."""
        p = st.get("pending")
        if not p:
            return True
        if "settled" not in p:
            r = self.d.send(key=p["key"], planner=self.name, tick=v.tick, reason=f"{p['node']}: {p['why']}",
                            actions=[{"kind": "bind_site_autonomy", "assembly_id": i, "program_id": p["to"]} for i in p["ids"]])
            if r.state in ("done", "failed"):
                st["pending"] = dict(p, settled=v.tick, refusals=[str(x)[:200] for x in r.refusals()[:3]])
            return False
        if v.tick < p["settled"] + 2 or not v.in_contact(p["node"]):
            return False
        there = self._banks(p["node"])
        late = [i for i in p["ids"] if i in there and there[i].get("site_autonomy_program_id") not in self.ids[p["to"]]]
        if late and v.tick < p["settled"] + SEEN_BY:
            return False
        del st["pending"]
        self._say(v, st, "bound", program=p["to"], banks=len(p["ids"]) - len(late), refused=len(late), said=p["refusals"])
        if p["to"] == NEW:
            st["bound"] = dict(st.get("bound") or {}, **{i: p["settled"] for i in p["ids"] if i in there and i not in late})
            if late:
                self._stop(v, st, [f"the server did not bind {len(late)} banks: {p['refusals'][:1]}"])
        return True

    def _stop(self, v, st, why):
        st.update(phase="undo", why=why)
        self._say(v, st, "alarm", why="; ".join(why) + "; every bank goes back to the old controller")

    def _open(self, v, st, node, control):
        """A site begins: what it is like before."""
        banks = self._banks(node)
        st.update(site=node, control=control, bound={}, strikes=0, lost=[0.0, 0.0], last={}, rooms=[], gaps=[], since=v.tick, stock=self._stock(v, node),
                  charge=_mid([_charge(a) for a in banks.values()]))

    def _reading(self, v, st):
        """The resting banks of the site beside the control, and what both lost since the site began. Ticks with a repair count for neither."""
        node, banks = st["site"], self._banks(st["site"])
        rested = {i: banks[i] for i in st["bound"] if i in banks and banks[i].get("site_autonomy_program_id") in self.ids[NEW]}
        control = banks.get(st["control"])
        fall = lambda i, a: None if i not in st["last"] else st["last"][i] - float(a["health"])
        falls = [f for f in (fall(i, a) for i, a in rested.items()) if f is not None and f > -1e-9]
        ours = None if control is None else fall(st["control"], control)
        if falls and ours is not None and ours > -1e-9:
            st["lost"] = [st["lost"][0] + median(falls), st["lost"][1] + ours]
        st["last"] = {i: float(a["health"]) for i, a in [*rested.items(), *([(st["control"], control)] if control else [])]}
        age = v.tick - min((st["bound"][i] for i in rested), default=v.tick)
        cool = [a for i, a in rested.items() if v.tick - st["bound"][i] >= MARKS[1]] or list(rested.values())
        st["rooms"] = [*st["rooms"], self._room(node)][-3:]                     # what the site tells is a few ticks old, and it may be building
        stock, trial = self._stock(v, node), st["phase"] == "trial"
        dumps = (self.l.get(f"mine:{node}:memory") or {}).get("vent")           # a machine there throws goods out on purpose
        warm, ref = _mid([_mem(a).get("t") for a in cool]), _mem(control).get("t") if control else None
        if warm and ref and age >= MARKS[0]:                 # a resting machine swings by some 12 K from tick to tick as its loops open and close
            st["gaps"] = [*st["gaps"], ref - warm][-4:]
        now = {"tick": v.tick, "after": age, "beside": control is not None, "banks": len(rested), "bank_k": warm, "control_k": ref, "cooler_k": round(sum(st["gaps"]) / len(st["gaps"]), 2) if st["gaps"] else None,
               "health": _mid([float(a["health"]) for a in rested.values()]), "control_health": float(control["health"]) if control else None, "lost": st["lost"][0], "lost_control": st["lost"][1],
               "charge": _mid([_charge(a) for a in rested.values()]), "charge_before": st["charge"] or 0.0, "control_charge": _charge(control) if control else None,
               "limit_told": max((_mem(a)["cap"] for a in rested.values() if _mem(a).get("cap")), default=None), "limit_counted": min(st["rooms"]),
               "stock_t": round(stock, 1), "stock_before": round(st["stock"], 1), "stock_may_fall": 1.0 if dumps else STOCK if trial else STOCK_LOOK}
        if not trial:
            st["stock"] = stock
        return now

    def _trial(self, v, st, cfg):
        node = st.get("site") or next((n for n in sorted(self.here) if cfg["trial"] in n.split(":")), None)
        if node is None or not v.in_contact(node):
            return
        if not st.get("bound"):
            pair = None if self.wait else self._pair(node)
            if pair:
                trial, control = pair
                self._open(v, st, node, aid(control))
                st["trial"], st["last"] = aid(trial), {aid(a): float(a["health"]) for a in pair}
                row = {"tick": v.tick, "after": 0, "trial": trial["label"], "control": control["label"], "bank_k": _mem(trial)["t"], "control_k": _mem(control)["t"], "health": trial["health"],
                       "control_health": control["health"], "charge": _charge(trial), "control_charge": _charge(control), "limit_counted": self._room(node), "stock_t": round(st["stock"], 1)}
                st["samples"] = [*st["samples"], row][-12:]
                self._say(v, st, "before", **row)
                self._bind(v, st, node, [aid(trial)], NEW, "One bank rests, as a trial")
            return
        banks = self._banks(node)
        if st["trial"] not in banks or st["control"] not in self._banks(node, OLD) or st["trial"] not in self._banks(node, NEW):
            st["tries"] += 1                                 # scrapped, joined or bound by somebody else: that says nothing about resting
            self._say(v, st, "again", tries=st["tries"])
            if st["tries"] >= TRIES:
                return self._stop(v, st, ["no pair of banks stayed as it was for 30 ticks"])
            st["bound"] = {}
            if st["trial"] in self._banks(node, NEW):
                self._bind(v, st, node, [st["trial"]], OLD, "The control is gone: another pair")
            return
        now = self._reading(v, st)
        taken = max((r["after"] for r in st["samples"] if r["tick"] > st["since"]), default=0)
        mark = max((m for m in MARKS if m <= now["after"]), default=0)
        if now["after"] < MARKS[0]:
            return
        bad = judge(now, now["after"] if mark == MARKS[-1] else MARKS[0])         # until then only what would do harm
        st["strikes"] = st["strikes"] + 1 if bad else 0
        if taken < mark or bad:
            st["samples"] = [*st["samples"], dict(now, bad=bad)][-12:]
            self._say(v, st, f"after {now['after']}", **now, bad=bad)
        if st["strikes"] >= 2:
            self._stop(v, st, bad)
        elif mark == MARKS[-1] and not bad:
            st["phase"] = "roll"
            self._say(v, st, "passed", cooler_k=now["cooler_k"], saved=now["lost_control"] - now["lost"])

    def _pair(self, node):
        """Two banks as like as can be: same design and size, health and heat close together."""
        groups = {}
        for a in self._banks(node, OLD).values():
            if _mem(a).get("t") and _charge(a) is not None and float(a["health"]) >= 0.7:
                groups.setdefault((a.get("blueprint_id"), a.get("unit_count")), []).append(a)
        rows = max(groups.values(), key=len, default=[])
        rows = sorted(rows, key=lambda a: (float(a["health"]), str(a["label"])))
        return min(zip(rows, rows[1:]), key=lambda p: abs(_mem(p[0])["t"] - _mem(p[1])["t"]) + 1e4 * abs(float(p[0]["health"]) - float(p[1]["health"])), default=None)

    def _next(self, v, st, cfg):
        """The next site with banks at work: the configured ones first, then the largest. Banks built later at a finished site come last."""
        first = [cfg["trial"], *cfg.get("then", ())]
        todo = [(n in st["sites"], next((k for k, b in enumerate(first) if b in n.split(":")), len(first)), -sum(int(a.get("unit_count") or 1) for a in b.values()), n)
                for n in self.here for b in [self._banks(n, OLD)] if b and v.in_contact(n)]
        return min(todo)[3] if todo else None

    def _roll(self, v, st, cfg):
        if st["site"] is None:
            node = None if self.wait else self._next(v, st, cfg)
            if node is None:
                return
            if node in st["sites"]:                          # built since: the site has passed
                return self._bind(v, st, node, sorted(self._banks(node, OLD))[:PER_LOOK], NEW, "New banks rest")
            self._open(v, st, node, None)
        node = st["site"]
        if not v.in_contact(node):
            return
        work = self._banks(node, OLD)
        if st["control"] not in work:
            st["control"] = max(work, key=lambda i: (int(work[i].get("unit_count") or 1), i), default=None)
        now = None
        if st["bound"]:
            now = self._reading(v, st)
            bad = judge(now, now["after"]) if now["banks"] and now["after"] >= MARKS[0] else []
            st["strikes"] = st["strikes"] + 1 if bad else 0
            if bad:
                self._say(v, st, "bad", **now, bad=bad)
                if st["strikes"] >= 2:
                    self._stop(v, st, bad)
                return
        if self.wait:
            return
        todo = sorted(i for i in work if i != st["control"])
        if todo:
            return self._bind(v, st, node, todo[:PER_LOOK], NEW, f"{min(len(todo), PER_LOOK)} banks rest, {max(0, len(todo) - PER_LOOK)} to go")
        if st["bound"] and v.tick - max(st["bound"].values()) < MARKS[-1]:
            return
        if now:
            self._say(v, st, "site done", **now)
        st["sites"] = [*st["sites"], node]
        last, st["site"] = st["control"], None
        if last:
            self._bind(v, st, node, [last], NEW, "The control rests as well")

    def _undo(self, v, st, cfg):
        left = {n: b for n in self.here for b in [self._banks(n, NEW)] if b}
        if not left:
            st["phase"] = "stopped"
            return self._say(v, st, "stopped", why="; ".join(st["why"]))
        node = max((n for n in left if v.in_contact(n)), key=lambda n: (len(left[n]), n), default=None)
        if node:
            self._bind(v, st, node, sorted(left[node])[:PER_LOOK], OLD, "Back to the old controller")
