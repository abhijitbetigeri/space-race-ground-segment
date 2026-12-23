"""One question put to the live world at a time: build a unit from local stock, expand it, and record what it is worth."""
from __future__ import annotations

from . import designs as D
from .planners import aid

WATCH_TICKS = 8


class Experiment:
    """Phases: build -> watch -> expand -> watch -> done. Values come from our own row of the standings."""
    name = "experiment"

    def __init__(self, ledger, dispatcher, log, api):
        self.l, self.d, self.log, self.api = ledger, dispatcher, log, api

    def step(self, v):
        spec = v.cfg.get("experiment")
        if not spec:
            return
        st = self.l.get(f"experiment:{spec['name']}") or {"phase": spec.get("start", "build"), "at": v.tick, "tries": 0, "values": []}
        if st["phase"] == "done" or st["tries"] >= 3:
            return
        self._step(v, spec, st)
        self.l.set(f"experiment:{spec['name']}", st)

    def _step(self, v, spec, st):
        unit, bom = v.asm(spec["label"]), D.STATIONS[spec["blueprint"]]["bom"]
        worth = self.api.own_score(v.cfg["company_id"])
        st["values"] = st["values"][-80:] + [[v.tick, st["phase"], worth]]
        units = 1 if st["phase"] == "build" else spec["expand"]
        if st["phase"] in ("build", "expand"):
            if v.tick - st["at"] < WATCH_TICKS:                  # a few readings before each change
                return
            short = [c for c, q in bom.items() if v.stock(spec["node"], c) < q * units + (spec["keep_avionics_t"] if c == "avionics" else 0.0)]
            if short or not v.in_contact(spec["node"]) or spec["blueprint"] not in v.blueprints:
                return
            if st["phase"] == "build":
                acts = [{"kind": "build_assembly", "blueprint_id": spec["blueprint"], "node_id": spec["node"], "use_local_fabrication": True, "label": spec["label"]}]
            elif unit is None:
                return
            else:
                acts = [{"kind": "expand_facility", "assembly_id": aid(unit), "add_units": units, "use_local_fabrication": True}]
            r = self.d.send(key=f"exp-{spec['name']}-{st['phase']}-{st['tries']}", planner=self.name, actions=acts, tick=v.tick,
                            reason=f"Experiment {spec['name']}: {st['phase']} {units} unit of {spec['blueprint']} from stock at {spec['node']}")
            self.log("experiment", phase=st["phase"], state=r.state, result=r.summaries()[:1], worth=worth)
            if r.ok:
                st.update(phase="watch" if st["phase"] == "build" else "watch2", at=v.tick, tries=0)
            elif r.state == "failed":
                st["tries"] += 1
            return
        keeper = (v.site_sw.get(spec.get("program")) or {}).get("id")
        if keeper and unit is not None and unit.get("site_autonomy_program_id") != keeper and v.in_contact(spec["node"]):
            self.d.send(key=f"exp-{spec['name']}-bind-{v.tick}", planner=self.name, tick=v.tick, reason=f"Experiment {spec['name']}: give {spec['label']} its controller",
                        actions=[{"kind": "bind_site_autonomy", "assembly_id": aid(unit), "program_id": spec["program"]}])
        self.log("experiment_value", phase=st["phase"], tick=v.tick, worth=worth, units=(unit or {}).get("unit_count"), cost_basis=(unit or {}).get("cost_basis"))
        if v.tick - st["at"] >= WATCH_TICKS:
            st.update(phase="expand" if st["phase"] == "watch" and spec.get("expand") else "done", at=v.tick - WATCH_TICKS)


class Probe:
    """A short list of questions, each asked once; the receipts are the answers. A refusal is an answer too."""
    name = "experiment"

    def __init__(self, ledger, dispatcher, log, api=None):
        self.l, self.d, self.log, self.api = ledger, dispatcher, log, api

    def _measured(self, v, name, i, answered):
        """Score readings for WATCH ticks before and after a step. True once this side has enough of them."""
        key = f"probe:{name}:{i}:score"
        got = self.l.get(key) or {"before": [], "after": []}
        side = got["after" if answered else "before"]
        if not side or side[-1][0] != v.tick:
            side.append([v.tick, self.api.own_score(v.cfg["company_id"])])
            self.l.set(key, got)
        if side[-1][0] - side[0][0] < self.WATCH:
            return False
        if answered:
            self.log("probe_score", probe=name, step=i, before=got["before"], after=got["after"])
        return True

    WATCH = 8

    def step(self, v):
        spec = v.cfg.get("probe")
        if not spec:
            return
        if spec.get("after") and (self.l.get(f"experiment:{spec['after']}") or {}).get("phase") != "done":
            return
        i = self.l.get(f"probe:{spec['name']}") or 0
        if i >= len(spec["steps"]) or not v.in_contact(spec["node"]):
            return
        q = spec["steps"][i]
        sent = self.l.get(f"probe:{spec['name']}:{i}:sent")
        if q.get("measure") and not self._measured(v, spec["name"], i, bool(sent)):
            return
        if sent:
            self.l.set(f"probe:{spec['name']}", i + 1)
            return
        unit = next(iter(v.at(spec["node"], q["kind"])), None)
        if unit is None or v.stock(spec["node"], "avionics") < spec["min_avionics_t"]:
            return
        r = self.d.send(key=f"probe-{spec['name']}-{i}", planner=self.name, tick=v.tick, reason=f"Probe {spec['name']}: ask for {q['units']} more {q['kind']}",
                        actions=[{"kind": "expand_facility", "assembly_id": aid(unit), "add_units": q["units"], "use_local_fabrication": True}])
        if r.state in ("done", "failed"):
            if q.get("measure") and r.state == "done":
                self.l.set(f"probe:{spec['name']}:{i}:sent", v.tick)
            else:
                self.l.set(f"probe:{spec['name']}", i + 1)
            self.log("probe", probe=spec["name"], step=i, state=r.state, result=r.summaries()[:1])
