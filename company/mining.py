"""Connects the mine planner to the live world: what it sees, what it remembers, and how its orders are sent."""
from __future__ import annotations

import math

from . import astro, bodies, longevity, mine
from .trials import colony_mines, lent, oxygen_kept, set_aside, spared
from .dispatcher import send_all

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


def loss_ahead(nodes, node, tick, until=None, seen={}):
    """Health a machine at rest will lose at this site by `until` (the end of the campaign), from the orbit of its body. None when no orbit is known,
    and for the Moon and the planets, whose sites have days and nights instead."""
    at, until = (nodes or {}).get(node) or {}, int(until or longevity.keep_until(tick))
    if at.get("kind") != "asteroid" or not at.get("orbital_elements"):
        return None
    key = (node, tick // 20, until, str(at["orbital_elements"]))
    if key not in seen:
        cat = {"nodes": [at]}
        try:
            seen[key] = longevity.loss_ahead(lambda t: (astro.AU_KM / astro._norm(astro.node_state(cat, node, t * 8.64)[0])) ** 2, tick, until, 20)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return None                     # an orbit that cannot be read is an unknown one
        while len(seen) > 64:
            seen.pop(next(iter(seen)))
    return seen[key]


YOUNG, REST_S, STILL = 10_000, 15.0, 24      # machines up to which a growing mine is served between the other orders; seconds between two such looks; ticks after its last growth
FRESH, FRESH_REST_S = 400, 8.0               # ticks after a landing in which a mine is looked at between all orders, busy or not; seconds between two such looks
HANDS = "requires co-located robotic capability"      # the server's answer when no working machine at the site can repair

SOON = 30                                    # ticks before a departure in which orders that can wait do


def leaving(expeditions, tick):
    """A ship leaves within SOON ticks, or should have left by now."""
    return any(e.get("window") and not (e.get("sent") or e.get("lost") or e.get("done")) and -SOON <= e["window"][1] - tick < SOON for e in expeditions or [])


def hands_off(batches, ids):
    """The batches without the orders that touch one of these machines."""
    touches = lambda a: bool(ids & {a.get("assembly_id"), a.get("primary_assembly_id"), *(a.get("secondary_assembly_ids") or ())})
    left = [([a for a in actions if not touches(a)], reason) for actions, reason in batches]
    return [b for b in left if b[0]]


class MiningPlanner:
    name = "mine"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log, self.tended = ledger, dispatcher, log, -math.inf
        self.packed = None

    def setup(self, v):
        """Designs and controllers of the mine, registered once a mine is planned."""
        if not any(s.get("mine") for s in v.cfg.get("expeditions") or []):
            return
        acts = mine.setup_actions(set(v.blueprints), set(v.site_sw))
        if acts:
            acts = mine.retire_actions(v.site_sw, v.assemblies) + acts
            n = self.l.get("mine_setup_n", 0)
            r = self.d.send(key=f"mine-setup-{n}-{v.tick}", planner=self.name, actions=acts, reason="Register the mine's designs and controllers", tick=v.tick)
            self.l.set("mine_setup_n", n + 1)
            self.log("mine_setup", state=r.state, refusals=r.refusals()[:3])

    def step(self, v, only=None):
        """All mines, or `only` those at these sites. Their orders go out together."""
        self.setup(v)
        todo, kept, borrowed, aside = [], oxygen_kept(v.cfg, self.l), lent(v.cfg, self.l), set_aside(v, self.l)
        alone = spared(v.cfg, self.l)
        flown = [(s, next((e for e in self.l.get("expeditions") or [] if e["name"] == s["name"]), None)) for s in v.cfg.get("expeditions") or []]
        for spec, e in [*flown, *colony_mines(v.cfg, self.l)]:
            if spec.get("mine") and e and e.get("site"):
                grades = spec["mine"].get("grades") or surveyed(self.l.get("geoscan"), v.nodes.get(e["site"])) or bodies.grades(v.intel, e["site"]) or spec["mine"].get("grades_guess")
                if spec["name"] in (self.l.get("control:dump") or ()) and spec["mine"].get("refit"):
                    spec = dict(spec, mine=dict(spec["mine"], refit=dict(spec["mine"]["refit"], dump=True)))
                if kept & set(str(e["site"]).split(":")):
                    spec = dict(spec, mine=dict(spec["mine"], keep_oxygen=True, lent=[x for b, names in borrowed.items() if b in str(e["site"]).split(":") for x in names]))
                held = sum(t for b, t in aside.items() if b in str(e["site"]).split(":"))
                if held:                                     # parts for ships: no repair may have them
                    keep = spec["mine"].get("keep") or {}
                    spec = dict(spec, mine=dict(spec["mine"], keep=dict(keep, structural_parts=max(held, keep.get("structural_parts", 0.0)))))
                hands = [x for b, names in alone.items() if b in str(e["site"]).split(":") for x in names]
                if hands:
                    spec = dict(spec, mine=dict(spec["mine"], lent=[*(spec["mine"].get("lent") or ()), *hands], spared=hands))
                if only is None or e["site"] in only:
                    todo.append(self._orders(v, dict(spec["mine"], node=e["site"], grades=grades, **({"kit_names": e["kits"]} if isinstance(e.get("kits"), dict) else {}))))
        todo = [x for x in todo if x]
        got = iter(send_all(self.d, [o for orders, _ in todo for o in orders]))
        for orders, after in todo:
            after([next(got) for _ in orders])

    def tend(self, look):
        """One look at the growing mines, between the orders of other planners. A round with six tankers takes a minute: on 24 December ast_m_0007 was
        served every 60 to 80 s, and 7,500 t of parts lay idle there. Four at a time, those that waited longest first."""
        young, now, fresh = self.l.get("mine:young") or {}, self.d.clock(), self.l.get("mine:fresh") or {}
        if not (young or fresh) or now - self.tended < (FRESH_REST_S if fresh else REST_S) or self.l.unresolved():
            return
        v = look()                                          # never the view of the round: it is up to a minute old
        new = {n for n, down in fresh.items() if v.tick - down < FRESH}
        due = [n for n in {**fresh, **young} if (n in new or v.tick - young.get(n, -math.inf) <= STILL) and (self.l.get(f"mine:{n}:tick") or -1) < v.tick]
        if due:                                             # a machine more in the first 100 ticks is worth hundreds at 300: a new mine goes first
            self.step(v, only=sorted(due, key=lambda n: (n not in new, self.l.get(f"mine:{n}:tick") or -1, n))[:4])
        self.tended = self.d.clock()

    def _young(self, v, node, here, batches):
        """Notes the tick at which a mine that is still small last had something to build, and which mines have just landed."""
        downs = {e["site"]: e["down"] for e in self._landings() if e.get("site") and e.get("down") is not None and not e.get("lost")}
        fresh = {n: t for n, t in (self.l.get("mine:fresh") or {}).items() if v.tick - t < FRESH}
        if v.tick - downs.get(node, -math.inf) < FRESH:
            fresh[node] = downs[node]
        if sum(a.get("unit_count") or 0 for a in here) >= YOUNG:
            fresh.pop(node, None)
        if fresh != (self.l.get("mine:fresh") or {}):
            self.l.set("mine:fresh", fresh)
        young = {n: t for n, t in (self.l.get("mine:young") or {}).items() if v.tick - t <= STILL}
        if sum(a.get("unit_count") or 0 for a in here) >= YOUNG:
            young.pop(node, None)
        elif any(a["kind"] in ("build_assembly", "expand_facility") for actions, _ in batches for a in actions):
            young[node] = v.tick
        if young != (self.l.get("mine:young") or {}):
            self.l.set("mine:young", young)

    def _landings(self):
        return [*(self.l.get("expeditions") or []), *(self.l.get("colony_mines") or {}).values()]

    def _site(self, v, site):
        """One mine alone."""
        orders, after = self._orders(v, site) or ((), None)
        if after:
            after(send_all(self.d, orders))

    def _orders(self, v, site):
        """The orders for one mine and what to do with their results, or None if it was looked at in this tick."""
        node, key = site["node"], f"mine:{site['node']}"
        if (self.l.get(f"{key}:tick") or -1) >= v.tick:     # a look between other orders was later than the view of this round
            return
        self.l.set(f"{key}:tick", v.tick)
        names = {b.get("id"): b.get("name") for b in v.blueprints.values()}
        taken = {x.get("label") for x in [*v.assemblies, *v.kits] if x.get("node_id") != node}
        for e in self._landings():                          # what another mine ordered a moment ago is not in the snapshot yet
            if e.get("site") not in (None, node):
                taken |= set((self.l.get(f"mine:{e['site']}:memory") or {}).get("opened") or ())
        here = [a for a in v.assemblies if a.get("node_id") == node]
        sun = v.nodes.get(node) or {}
        site = dict(site, dark_ticks=bodies.dark_ticks(site.get("dark_ticks"), sun))
        view = {"left": sun.get("ore_left_t") or {}, "light": {"flux": sun.get("solar_flux"), "change": sun.get("ticks_to_lighting_change")}, "tick": v.tick, "taken": sorted(x for x in taken if x), "in_contact": v.in_contact(node), "inventory": v.inventories.get(node) or {},
                "assemblies": [dict(a, blueprint=names.get(a.get("blueprint_id"))) for a in here],
                "kits": [{"kit_id": k.get("kit_id") or k.get("id"), "label": (site.get("kit_names") or {}).get(k.get("label"), k.get("label"))} for k in v.kits if k.get("node_id") == node],
                "programs": {n: p["id"] for n, p in v.site_sw.items()}, "designs": sorted(n for n in v.blueprints if n), "refusals": self.l.get(f"{key}:refusals") or []}
        view["care"] = bool((getattr(v, "cfg", None) or {}).get("idle_care"))          # may machines without work stay on the program of company/idle_care.py?
        view["until"] = (site.get("preserve") or {}).get("until") or longevity.keep_until(v.tick)
        view["loss_ahead"] = loss_ahead(v.nodes, node, v.tick, view["until"])
        if site.get("pack"):
            view["pack_wait"] = self.packed == v.tick or leaving(self.l.get("expeditions"), v.tick)
            view["pack_lead"] = (self.l.get(f"mine:{site['pack']['after']}:memory") or {}).get("pack") if site["pack"].get("after") else None
        batches, memory = mine.plan(site, view, self.l.get(f"{key}:memory"))
        if site.get("spared"):
            batches = hands_off(batches, {x for a in here if a.get("label") in site["spared"] for x in (a["label"], a.get("assembly_id") or a.get("id"))})
        if any(a["kind"] == "consolidate_assemblies" for actions, _ in batches for a in actions):
            self.packed = v.tick                             # one mine a round
        self.l.set(f"{key}:memory", memory)
        self._young(v, node, here, batches)
        self._watch(v, node, key, view)
        if v.tick < (self.l.get(f"{key}:no_hands") or 0):        # nothing at the site can repair: asking on every look cost a tick each time
            batches = [b for b in batches if any(a["kind"] != "repair_assembly" for a in b[0])]
        orders = [dict(key=f"mine-{node}-{v.tick}-{i}", planner=self.name, actions=actions, reason=f"{node}: {reason}", tick=v.tick) for i, (actions, reason) in enumerate(batches)]
        return orders, lambda results: self._after(v, node, key, here, view, memory, batches, results)

    def _after(self, v, node, key, here, view, memory, batches, results):
        refused = []
        for (actions, _), r in zip(batches, results):
            refused += r.refusals()
            if any(HANDS in str(x) for x in r.refusals()) and all(a["kind"] == "repair_assembly" for a in actions):
                self.l.set(f"{key}:no_hands", v.tick + 100)
        if batches:
            self.l.set(f"{key}:refusals", refused[:20])
        for text in memory.get("alarms") or []:
            if self.l.note(v.tick, self.name, "alarm", f"{node}: {text}"):
                self.log("mine_alarm", site=node, alarm=text)
        if v.tick - (self.l.get(f"{key}:logged") or -99) >= 12:
            self.l.set(f"{key}:logged", v.tick)
            self.log("mine", site=node, units={a["label"]: a.get("unit_count") for a in here if str(a.get("label")).startswith("mn-")},
                     stock={c: round(q, 1) for c, q in view["inventory"].items() if q > 0.05}, cap=memory.get("cap_seen"), refusals=refused[:2])

    def _watch(self, v, node, key, view):
        """The state of the machines for the log and the page, and an alarm when a site loses value fast. Never stops the planner."""
        rows = mine.rows_of(view)
        if not rows or any(r["health"] is None for r in rows):            # out of contact is not a loss
            return
        report = longevity.report(rows, view["inventory"], view["loss_ahead"])
        value = sum(r["units"] * r["price"] * r["health"] for r in rows if r["health"] > longevity.WRECK)
        track = [x for x in self.l.get(f"{key}:track") or [] if v.tick - 400 <= x[0] < v.tick]
        gone = longevity.fell(track, value, v.tick)
        if not track or v.tick - track[-1][0] >= 10:
            self.l.set(f"{key}:track", [*track, [v.tick, round(value)]])
        self.l.set(f"{key}:report", dict(report, node=node, tick=v.tick, value_usd=round(0.88 * value), fell=gone))
        if gone and v.tick - (self.l.get(f"{key}:warned") or -999) >= 100:
            self.l.set(f"{key}:warned", v.tick)
            self.l.note(v.tick, self.name, "alarm", f"{node}: the machines lost {gone:.0%} of their value in 100 ticks; parts cover {report['covered']} of the repairs ahead")
            self.log("mine_value_fell", site=node, share=gone, parts_t=report["parts_t"], parts_needed_t=report["parts_needed_t"], health=report["health"])
