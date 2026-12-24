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


class BeltScan:
    """Builds one scout from local stock and looks for asteroids with it. What they hold goes into the log and the ledger.

    Off unless the configuration has a `belt_scan`:
        {"name": "nea-low", "node": "leo_freeflyer", "label": "sc-belt-1", "sector_band": "nea", "inclination_band": "low", "scans": 1,
         "gap_ticks": 8, "keep_avionics_t": 20.0, "keep_parts_t": 200.0}
    The number of scans is a hard limit, raised by hand. The documents name no price and no waiting time for a scan.
    """
    name = "experiment"
    TRIES, WAIT, MIN_KWH = 2, 8, 12.0

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def step(self, v):
        spec = v.cfg.get("belt_scan")
        if not spec or not v.in_contact(spec["node"]):
            return
        key = f"belt_scan:{spec['name']}"
        st = self.l.get(key) or {"built": False, "scans": 0, "tries": 0, "at": -999, "known": sorted(v.discovered), "found": {}}
        self._note(v, st)
        if st["tries"] < self.TRIES and v.tick - st["at"] >= (spec["gap_ticks"] if st["scans"] else self.WAIT):
            self._act(v, spec, st)
        if st != self.l.get(key):
            self.l.set(key, st)

    def _note(self, v, st):
        for i, a in v.discovered.items():
            if i not in st["known"]:
                st["known"].append(i)
                st["found"][i] = {k: a.get(k) for k in ("spectral_class", "remaining_reserves_t", "commodity_reserves_t", "orbital_elements", "capturable")}
                self.log("asteroid_found", id=i, tick=v.tick, **st["found"][i])

    def _act(self, v, spec, st):
        unit = v.asm(spec["label"])
        if unit is None:
            bom, keep = D.STATIONS[D.SCOUT]["bom"], {"structural_parts": spec["keep_parts_t"], "avionics": spec["keep_avionics_t"]}
            if st["built"] or D.SCOUT not in v.blueprints or any(v.stock(spec["node"], c) < q + keep[c] for c, q in bom.items()):
                return                                      # a scout that was lost is not replaced by itself
            what, acts = "build", [{"kind": "build_assembly", "blueprint_id": D.SCOUT, "node_id": spec["node"],
                                    "use_local_fabrication": True, "label": spec["label"]}]
        else:
            st["built"] = True                              # maintenance gives it its controller and repairs it, like any station
            if st["scans"] >= spec["scans"] or float(unit.get("battery_kwh") or 0.0) < self.MIN_KWH:
                return
            what, acts = "scan", [{"kind": "scan_belt_sector", "assembly_id": aid(unit), "sector_band": spec["sector_band"],
                                   "inclination_band": spec["inclination_band"]}]
        r = self.d.send(key=f"belt-{spec['name']}-{what}-{st['scans']}-{st['tries']}", planner=self.name, actions=acts, tick=v.tick,
                        reason=f"Belt scan {spec['name']}: {what} with {spec['label']} at {spec['node']}")
        if r.state not in ("done", "failed"):
            return                                          # not settled: the same key goes out again
        self.log("belt_scan", step=what, state=r.state, result=r.summaries()[:1])
        st.update(at=v.tick, tries=0 if r.ok else st["tries"] + 1)
        if what == "scan" and r.ok:
            st["scans"] += 1
        if what == "build" and r.ok:
            st["built"] = True
