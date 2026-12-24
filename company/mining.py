"""Connects the mine planner to the live world: what it sees, what it remembers, and how its orders are sent."""
from __future__ import annotations

import math

from . import bodies, mine

SURVEY_REACH_DEG = 15.0


def surveyed(cells, node, reach=SURVEY_REACH_DEG):
    """Ore grades from the survey cell nearest to a site, or None when nothing close was scanned."""
    at = (node or {}).get("orbital_elements") or {}
    if at.get("lat_deg") is None:
        return None
    a, lon0 = math.radians(at["lat_deg"]), at.get("lon_deg") or 0.0
    best = None
    for where, c in (cells or {}).items():
        body, lat, lon = where.split(":")
        if body != node.get("body_id") or not c.get("g"):
            continue
        b = math.radians(float(lat))
        x = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(math.radians(float(lon) - lon0))
        off = math.degrees(math.acos(max(-1.0, min(1.0, x))))
        if off <= reach and (best is None or off < best[0]):
            best = (off, c["g"])
    return best and best[1]


class MiningPlanner:
    name = "mine"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def setup(self, v):
        """Designs and controllers of the mine, registered once a mine is planned."""
        if not any(s.get("mine") for s in v.cfg.get("expeditions") or []):
            return
        acts = mine.setup_actions(set(v.blueprints), set(v.site_sw))
        if acts:
            n = self.l.get("mine_setup_n", 0)
            r = self.d.send(key=f"mine-setup-{n}-{v.tick}", planner=self.name, actions=acts, reason="Register the mine's designs and controllers", tick=v.tick)
            self.l.set("mine_setup_n", n + 1)
            self.log("mine_setup", state=r.state, refusals=r.refusals()[:3])

    def step(self, v):
        self.setup(v)
        for spec in v.cfg.get("expeditions") or []:
            e = next((e for e in self.l.get("expeditions") or [] if e["name"] == spec["name"]), None)
            if spec.get("mine") and e and e.get("site"):
                grades = spec["mine"].get("grades") or surveyed(self.l.get("geoscan"), v.nodes.get(e["site"])) or bodies.grades(v.intel, e["site"])
                self._site(v, dict(spec["mine"], node=e["site"], grades=grades))

    def _site(self, v, site):
        node, key = site["node"], f"mine:{site['node']}"
        if self.l.get(f"{key}:tick") == v.tick:
            return
        self.l.set(f"{key}:tick", v.tick)
        names = {b.get("id"): b.get("name") for b in v.blueprints.values()}
        taken = {x.get("label") for x in [*v.assemblies, *v.kits] if x.get("node_id") != node}
        for e in self.l.get("expeditions") or []:           # what another mine ordered a moment ago is not in the snapshot yet
            if e.get("site") not in (None, node):
                taken |= set((self.l.get(f"mine:{e['site']}:memory") or {}).get("opened") or ())
        here = [a for a in v.assemblies if a.get("node_id") == node]
        sun = v.nodes.get(node) or {}
        site = dict(site, dark_ticks=bodies.dark_ticks(site.get("dark_ticks"), sun))
        view = {"light": {"flux": sun.get("solar_flux"), "change": sun.get("ticks_to_lighting_change")}, "tick": v.tick, "taken": sorted(x for x in taken if x), "in_contact": v.in_contact(node), "inventory": v.inventories.get(node) or {},
                "assemblies": [dict(a, blueprint=names.get(a.get("blueprint_id"))) for a in here],
                "kits": [{"kit_id": k.get("kit_id") or k.get("id"), "label": k.get("label")} for k in v.kits if k.get("node_id") == node],
                "programs": {n: p["id"] for n, p in v.site_sw.items()}, "refusals": self.l.get(f"{key}:refusals") or []}
        batches, memory = mine.plan(site, view, self.l.get(f"{key}:memory"))
        self.l.set(f"{key}:memory", memory)
        refused = []
        for i, (actions, reason) in enumerate(batches):
            r = self.d.send(key=f"mine-{node}-{v.tick}-{i}", planner=self.name, actions=actions, reason=f"{node}: {reason}", tick=v.tick)
            refused += r.refusals()
        if batches:
            self.l.set(f"{key}:refusals", refused[:20])
        for text in memory.get("alarms") or []:
            if self.l.note(v.tick, self.name, "alarm", f"{node}: {text}"):
                self.log("mine_alarm", site=node, alarm=text)
        if v.tick - (self.l.get(f"{key}:logged") or -99) >= 12:
            self.l.set(f"{key}:logged", v.tick)
            self.log("mine", site=node, units={a["label"]: a.get("unit_count") for a in here if str(a.get("label")).startswith("mn-")},
                     stock={c: round(q, 1) for c, q in view["inventory"].items() if q > 0.05}, cap=memory.get("cap_seen"), refusals=refused[:2])
