"""Puts machines without work to sleep and cleans their stacks: one machine first, the others only after it passed, and all back if anything is wrong.

At a dug out mine a clean machine asleep loses 0.83e-5 of its health a tick, a fouled stack 12e-5 to 26e-5, a drill turning in empty ground 5e-5
to 11e-5 (six sites, ticks 161063 to 161175). mine_care_v1 sleeps and bakes the stack out. Off unless the configuration has `idle_care`:
    {"run": 1, "sites": ["ast_m_0119", "ast_m_0155"], "jobs": ["stack", "drill"], "first": "mn-smelt-s-5"}
`first` is tried first if it is fouled, else the machine worth least. A higher `run` starts again after a stop.

  trial   one machine of a job. It passes once it is clean (a drill: stands still) and then wears like the sleepers beside it for WEAR_TICKS.
  roll    the others of that job, a site a look. Then the next job begins with one machine of its own.
  undo    no better after FALL_TICKS, not passed after DEADLINE, or hot, low or worn on two looks in a row: every machine gets the program
          back that it had, then `stopped`

Which machines have no work is said by company/mine.py (`no_work` in its memory), and by nobody else. The same planner wakes a machine when its
ore or its input is back, and gives all of them their own program again when `idle_care` leaves the configuration.
"""
from __future__ import annotations

from statistics import median

from . import mine
from .planners import aid

KEY = "trial:idle_care"
NEW = mine.CARE
JOBS = {"stack": ("smelt", "refine"), "drill": (*mine.DRILLS, *mine.LATE)}
FOUL, TURNS = 0.05, 1.0                         # above these a stack is fouled, a drill turns (rpm)
FALL_TICKS, FALL = 20, 0.9                      # by then a stack must be below this share of what it began with
WEAR_TICKS, DEADLINE = 12, 60
REST_WEAR, NEAR = 0.9e-5, 2.0                   # a clean sleeper, for a site without one to compare; how many times that still passes
HOT_K, WARMER_K = 345.0, 8.0                    # too hot is above both this and what the sleepers beside it have: some bodies are hot themselves
CHARGE, SETTLE = 0.5, 10                        # a drill that has just stopped may be at 350 K: it has SETTLE ticks to cool
PER_LOOK = 100                                  # orders in one batch; the server takes 256 a tick
TRIES, SEEN_BY = 3, 8
LEAST = 0.1                                     # health: below it wear stops at a floor and nothing is left to save


def _hw(a, key):
    return float((a.get("hardware") or {}).get(key) or 0.0)


def _sick(a, job):
    return _hw(a, "stack_fouling") > FOUL if job == "stack" else abs(_hw(a, "drill_rpm")) > TURNS


def _charge(a):
    full = float((a.get("site_autonomy_mem") or {}).get("c") or 0.0) * int(a.get("unit_count") or 1)
    return None if a.get("battery_kwh") is None or full <= 0.0 else float(a["battery_kwh"]) / full


def _health(a):
    return float(a.get("health") or 0.0)


class IdleCare:
    name = "idle-care"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    # ------------------------------------------------------------ the world
    def _look(self, v, sites):
        self.new = {NEW, (v.site_sw.get(NEW) or {}).get("id")} - {None}
        self.all = {aid(a): a for a in v.assemblies if mine._role(a.get("label")) and not a.get("in_transit")}
        self.nodes = sorted(n for n in {str(a.get("node_id")) for a in self.all.values()} if set(sites) & set(n.split(":")) and v.in_contact(n))
        self.no_work = {i for n in self.nodes for i in (self.l.get(f"mine:{n}:memory") or {}).get("no_work") or ()}

    def _cared(self):
        return {i: a for i, a in self.all.items() if a.get("site_autonomy_program_id") in self.new}

    def _todo(self, job):
        """Machines of a job that have no work, are sick, and still run their own program."""
        return {i: a for i, a in self.all.items() if i in self.no_work and i not in self._cared() and a.get("node_id") in self.nodes
                and mine._role(a["label"])[0] in JOBS[job] and _health(a) > LEAST and _sick(a, job)}

    # ------------------------------------------------------------ steps
    def step(self, v, wait=False):
        """`wait`: every order takes about a tick, so nothing more is bound; readings and the way back go on."""
        cfg = v.cfg.get("idle_care")
        if not cfg:
            return
        run, old = cfg.get("run", 1), self.l.get(KEY) or {}
        st = dict(old) if old.get("run") == run else {"run": run, "phase": "trial", "n": 0, "tries": 0, "passed": [], "had": old.get("had") or {}, "strikes": 0}
        if st["phase"] == "stopped" or v.tick <= st.get("tick", -1):
            return
        st["tick"] = v.tick
        self._look(v, cfg["sites"])
        if self._arrived(v, st):
            if st["phase"] == "undo":
                self._undo(v, st)
            elif (NEW in v.site_sw or any(self._todo(job) for job in cfg.get("jobs") or JOBS)) and self._registered(v, st, wait):      # no upload for nothing
                self._run(v, st, cfg, wait)
        self.l.set(KEY, st)

    def _say(self, v, st, step, **what):
        self.log("idle_care", step=step, phase=st["phase"], **what)
        self.l.note(v.tick, self.name, step, ", ".join(f"{k} {x}" for k, x in what.items()))

    def _send(self, v, st, actions, why):
        st["n"] += 1
        self.l.set(KEY, st)                                  # first the ledger: after a crash nothing goes out twice under one key
        return self.d.send(key=f"idle-care-{st['run']}-{st['n']}", planner=self.name, tick=v.tick, actions=actions, reason=why)

    def _registered(self, v, st, wait):
        """The program is uploaded only now. All places may be taken: then an old version of the mine's own that nothing runs makes room."""
        if NEW in v.site_sw:
            return True
        if wait or v.tick < st.get("upload", -99) + 3:
            return False
        room = mine.retire_actions(v.site_sw, v.assemblies, want={**mine.PROGRAMS, NEW: ""})
        if len(v.site_sw) - len(room) >= mine.SLOTS:
            self._stop(v, st, ["no place for the program: every controller is in use"])
        elif st.get("uploads", 0) >= TRIES:
            self._stop(v, st, ["the server did not take the program"])
        else:
            st["uploads"], st["upload"] = st.get("uploads", 0) + 1, v.tick
            r = self._send(v, st, [*room, {"kind": "upload_site_autonomy", "name": NEW, "source": mine.CARE_SRC}], "The program for machines without work")
            self._say(v, st, "uploaded", state=r.state, deleted=[n for n, p in v.site_sw.items() if p.get("id") in {a["program_id"] for a in room}], said=[str(x)[:200] for x in r.refusals()[:2]])
        return False

    def _bind(self, v, st, node, programs, why):
        """`programs`: {machine: program}. What an order did is read from the machines, not from its receipt."""
        st["pending"] = {"node": node, "to": programs, "why": why, "key": st["n"] + 1}
        st["n"] += 1
        self.l.set(KEY, st)
        self._arrived(v, st)

    def _arrived(self, v, st):
        """True when no order is open. An open one is sent until it is settled."""
        p = st.get("pending")
        if not p:
            return True
        if "settled" not in p:
            r = self.d.send(key=f"idle-care-{st['run']}-{p['key']}", planner=self.name, tick=v.tick, reason=f"{p['node']}: {p['why']}",
                            actions=[{"kind": "bind_site_autonomy", "assembly_id": i, "program_id": to} for i, to in p["to"].items()])
            if r.state in ("done", "failed"):
                st["pending"] = dict(p, settled=v.tick, refusals=[str(x)[:200] for x in r.refusals()[:3]])
            return False
        if v.tick < p["settled"] + 2 or not v.in_contact(p["node"]):
            return False
        cared = self._cared()
        late = [i for i, to in p["to"].items() if i in self.all and (i in cared) != (to == NEW)]
        if late and v.tick < p["settled"] + SEEN_BY:
            return False
        del st["pending"]
        self._say(v, st, "bound", site=p["node"], why=p["why"], machines=len(p["to"]) - len(late), refused=len(late), said=p["refusals"])
        if st["phase"] != "undo":
            st["since"] = dict(st.get("since") or {}, **{i: p["settled"] for i in p["to"] if i in cared})
            if late:
                self._stop(v, st, [f"the server did not bind {len(late)} machines: {p['refusals'][:1]}"])
        return True

    def _stop(self, v, st, why):
        st.update(phase="undo", why=why)
        self._say(v, st, "alarm", why="; ".join(why) + "; every machine gets its own program back")

    def _undo(self, v, st):
        """Every machine on the new program, wherever it is, gets back what it had before."""
        cared = self._cared()
        nodes = sorted({a["node_id"] for a in cared.values()})
        node = next((n for n in nodes if v.in_contact(n)), None)
        if node:
            ids = sorted(i for i, a in cared.items() if a["node_id"] == node)[:PER_LOOK]
            known = {p["id"] for p in v.site_sw.values()}
            back = lambda i: st["had"].get(i) if st["had"].get(i) in known else mine.program_for(mine._role(cared[i]["label"])[0])
            self._bind(v, st, node, {i: back(i) for i in ids}, "Back to the program it had")
        elif not nodes:
            st["phase"] = "stopped"
            self._say(v, st, "stopped", why="; ".join(st["why"]))

    # ------------------------------------------------------------ readings
    def _beside(self):
        """Clean machines asleep on their own programs at the same sites, factories too."""
        cared = self._cared()
        return {i for i, a in self.all.items() if i not in cared and a.get("node_id") in self.nodes and _health(a) > LEAST and not _hw(a, "heater_kw_cmd")
                and (a.get("policy") or {}).get("duty_cycle") == 0.0 and not any(_sick(a, j) for j in JOBS)}

    def _wear(self, st, ids):
        """Health lost since the last look: the middle one of these machines, and of the clean sleepers beside them. None where nothing can be compared."""
        last, beside = st.get("last") or {}, self._beside()
        falls = lambda some: [last[i] - _health(self.all[i]) for i in some if i in last and i in self.all and last[i] >= _health(self.all[i])]
        ours, theirs = falls(ids), falls(beside)
        st["last"] = {i: _health(self.all[i]) for i in {*ids, *beside} if i in self.all}
        return median(ours) if ours else None, median(theirs) if theirs else None

    def _harm(self, v, st):
        """What would do damage: heat or an empty battery on any machine that has had time to settle."""
        there = [a for i, a in self._cared().items() if a.get("node_id") in self.nodes and v.tick - st.get("since", {}).get(i, v.tick) >= SETTLE]
        limit = max(HOT_K, WARMER_K + median([_hw(self.all[i], "bus_temp_k") for i in self._beside()] or [0.0]))
        hot, low = [a["label"] for a in there if _hw(a, "bus_temp_k") > limit], [a["label"] for a in there if (_charge(a) or 0.0) < CHARGE]
        return [f"hotter than {limit:.0f} K: {hot[:3]}"] * bool(hot) + [f"the battery is running down: {low[:3]}"] * bool(low)

    def _strike(self, v, st, bad):
        """Two bad looks in a row end it."""
        st["strikes"] = st["strikes"] + 1 if bad else 0
        if bad:
            self._say(v, st, "bad", bad=bad)
        if st["strikes"] >= 2:
            self._stop(v, st, bad)
        return bool(bad)

    def _run(self, v, st, cfg, wait):
        rolling = st["passed"] and not st.get("trial")
        if self._strike(v, st, self._harm(v, st) + (self._watch(v, st) if rolling else [])):
            return
        if st.get("trial"):
            return self._trial(v, st)
        if wait:
            return
        for job in cfg.get("jobs") or JOBS:
            todo = self._todo(job)
            if not todo:
                continue
            if job in st["passed"]:
                node = min(a["node_id"] for a in todo.values())
                ids = sorted(i for i, a in todo.items() if a["node_id"] == node)[:PER_LOOK]
                why = f"{len(ids)} more of the job {job} sleep"
            else:
                if any(v.tick - t < DEADLINE for t in st.get("since", {}).values()) and st["passed"]:
                    return                                   # the machines of the job before are watched to the end first
                one = min(todo, key=lambda i: (todo[i]["label"] != cfg.get("first"), int(todo[i].get("unit_count") or 1) * _health(todo[i]), i))
                node, ids, why = todo[one]["node_id"], [one], f"One machine of the job {job}, as a trial: {todo[one]['label']}"
                st["trial"] = {"id": one, "job": job, "label": todo[one]["label"], "tick": v.tick, "foul": _hw(todo[one], "stack_fouling"), "lost": 0.0, "beside": 0.0, "well": None}
                st["last"] = {one: _health(todo[one])}       # a repair before the first reading must not pass for a cleaning
            st["had"] = dict(st["had"], **{i: self.all[i]["site_autonomy_program_id"] for i in ids})
            return self._bind(v, st, node, {i: NEW for i in ids}, why)

    def _again(self, v, st, why):
        """Repaired, scrapped or put back to work: that says nothing about the program."""
        st["tries"] += 1
        self._say(v, st, "again", machine=st["trial"]["label"], why=why, tries=st["tries"])
        one = st["trial"]["id"]
        st["trial"] = None
        if st["tries"] >= TRIES:
            return self._stop(v, st, [f"no machine could be judged: {why}"])
        if one in self._cared():
            self._bind(v, st, self.all[one]["node_id"], {one: st["had"][one]}, "Not judged: back to the program it had")

    def _trial(self, v, st):
        t = st["trial"]
        a = self._cared().get(t["id"])
        if a is None:
            return self._again(v, st, "it no longer runs the program")
        if a["node_id"] not in self.nodes:
            return
        since, health = st["since"].get(t["id"], v.tick), _health(a)
        if health > (st.get("last") or {}).get(t["id"], health) + 1e-9:
            return self._again(v, st, "it was repaired, which cleans a stack as well")
        ours, theirs = self._wear(st, [t["id"]])
        after, sick = v.tick - since, _sick(a, t["job"])
        if sick:
            t.update(well=None, lost=0.0, beside=0.0)
        elif t["well"] is None:                              # its wear counts from the first look at which it is well
            t.update(well=v.tick, seen=v.tick)
        elif ours is not None:
            t.update(lost=t["lost"] + ours, beside=t["beside"] + (REST_WEAR * (v.tick - t["seen"]) if theirs is None else theirs), seen=v.tick)
        row = {"machine": t["label"], "after": after, "foul": round(_hw(a, "stack_fouling"), 3), "foul_before": round(t["foul"], 3), "rpm": round(_hw(a, "drill_rpm"), 1), "k": round(_hw(a, "bus_temp_k")),
               "charge": _charge(a), "health": round(health, 6), "lost": round(t["lost"], 7), "beside": round(t["beside"], 7)}
        rested = t["well"] is not None and t["seen"] - t["well"] >= WEAR_TICKS
        if rested and t["lost"] <= NEAR * t["beside"]:
            st["passed"], st["trial"], st["tries"] = [*st["passed"], t["job"]], None, 0
            return self._say(v, st, "passed", job=t["job"], **row)
        if after - t.get("said", 0) >= 5:
            t["said"] = after
            self._say(v, st, "reading", **row)
        if rested:
            self._stop(v, st, [f"{t['label']} is well and still wears {t['lost'] / max(t['beside'], 1e-12):.1f} times as fast as its neighbours"])
        elif after >= DEADLINE:
            self._stop(v, st, [f"{t['label']} did not pass in {DEADLINE} ticks"])
        elif t["job"] == "stack" and after >= FALL_TICKS and sick and _hw(a, "stack_fouling") > FALL * t["foul"]:
            self._stop(v, st, [f"the fouling of {t['label']} did not fall in {after} ticks: {t['foul']:.2f} to {_hw(a, 'stack_fouling'):.2f}"])

    def _watch(self, v, st):
        """After the trial: are the others as well as the first one?"""
        there = {i: a for i, a in self._cared().items() if a.get("node_id") in self.nodes and v.tick - st["since"].get(i, v.tick) >= DEADLINE}
        job = lambda a: "stack" if mine._role(a["label"])[0] in JOBS["stack"] else "drill"
        sick = [a["label"] for a in there.values() if _sick(a, job(a))]
        w = st.get("window") or {"tick": v.tick, "lost": 0.0, "beside": 0.0}
        ours, theirs = self._wear(st, {i for i, a in self._cared().items() if not _sick(a, job(a)) and v.tick - st["since"].get(i, v.tick) >= SETTLE})
        if ours is not None and theirs is not None:
            w = dict(w, lost=w["lost"] + ours, beside=w["beside"] + theirs)
        ripe = v.tick - w["tick"] >= WEAR_TICKS
        worn = ripe and w["lost"] > NEAR * w["beside"]
        st["window"] = None if ripe and not worn else w
        many = 3 * len(sick) > len(there)
        return ["they wear faster than their neighbours"] * worn + [f"{len(sick)} of {len(there)} are no better after {DEADLINE} ticks: {sorted(sick)[:3]}"] * many
