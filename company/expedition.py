"""Ships that go on from low orbit: wait for a cheap window, transfer, deploy, survey.

A flight brings the ship and its kit to low orbit and hands them over here. Every step is
read from the world, so a restart or a lost message resumes where things really are.
"""
from __future__ import annotations

import math
import time

from . import astro, depot, designs as D, evidence, fuel, routes
from .fuel import LANDING_SHARE
from .planners import CARRIER, KEEPER, MAX_TANKERS, TOFS, aid, expedition_kits, fuel_t, kit_id

LOOK_TICKS = 150
TOP_UPS = 80                # refuelling orders per window. Hydrogen boils off while a ship waits, so topping up goes on until it leaves: with 12
                            # the first ship to ast_s_0169 sat 37 ticks without any and ran dry on the way
REPAIR_SHIP, MAX_REPAIRS = 0.42, 1      # one repair adds 25% and takes 8.3 t of parts, about $67k
FRESH, FRESH_REPAIRS = 0.97, 5          # a hull taken apart yields its health times 60.6 t: 36.3 fresh, 10.8 at 0.30, 9.6 at 0.26. A mine far away starts on it
WRECK = 0.3                 # a waiting ship this worn is taken apart: its debris would hit a hundred stations
LOST_TICKS = 60             # a ship not seen for this long after leaving is gone: the longest flight takes 16


def grid(radius):
    """Swathe centres that cover a body, equator first."""
    step, out = 2 * radius, []
    lats = [0.0, step, -step] if step >= 45 else [i * step for i in (0, 1, -1, 2, -2)]
    for lat in lats:
        if abs(lat) > 85:
            continue
        n = 1 if abs(lat) > 80 else max(3, round(360 * math.cos(math.radians(lat)) / step))
        out += [(round(lat, 1), round(-180 + 360 * (i + 0.5) / n, 1)) for i in range(n)]
    return out + [(85.0, 0.0), (-85.0, 0.0)]


class ExpeditionPlanner:
    name = "expedition"

    def __init__(self, ledger, dispatcher, log, api, sleep=time.sleep, qualify=lambda *a: False):
        self.l, self.d, self.log, self.api, self.sleep, self.qualify = ledger, dispatcher, log, api, sleep, qualify

    def _save(self, e):
        self.l.set("expeditions", [x if x["name"] != e["name"] else e for x in self.l.get("expeditions") or []])

    def _send(self, v, e, step, actions, reason, verified=None):
        t = e["tries"].get(step, 0)
        if t >= (TOP_UPS if step.startswith("fuel-") else 12):
            if self.l.note(v.tick, self.name, "stuck", f"{e['name']} {step} failed {t} times"):
                self.log("expedition_stuck", expedition=e["name"], step=step)
            return None
        r = self.d.send(key=f"{e['id']}@{e['since']}-{step}-{t}", planner=self.name, actions=actions, reason=reason, tick=v.tick, depends_verified=verified)
        if r.state == "failed" or r.reason == "already settled":
            e["tries"][step] = t + 1
            self._save(e)
        return r

    def step(self, v):
        self._harvest()
        self.allocated = {}
        pending = self.l.get("expeditions") or []
        for e in sorted(pending, key=lambda x: ((x.get("window") or [0, math.inf])[1], x["since"])):
            if not e.get("done"):
                self._one(v, e)

    # ---- the way out
    def window(self, v, origin, dest, first, rank=None, spec=None):
        """Rank achievable departure windows, or minimize delta-v for trajectory-only callers."""
        if spec and routes.solar(spec):
            seen = [(rank(*x), x) for x in routes.flights(v.nodes, spec, origin, first, first + spec.get("look_ticks", routes.LOOK_TICKS))]
            return min((x for x in seen if x[0] is not None), default=(None, None))[1]
        cat, best = {"nodes": list(v.nodes.values())}, None
        for tick in range(first, first + LOOK_TICKS):
            for tof in TOFS:
                try:
                    dv = astro.transfer(cat, origin, dest, tick, float(tof)).dv_total
                except (astro.LambertError, ValueError, ZeroDivisionError):
                    continue
                score = rank(dv, tick, tof) if rank else dv
                if score is not None and (best is None or score < best[0]):
                    best = (score, (dv, tick, tof))
        return best[1] if best else None

    def _one(self, v, e):
        spec = next((x for x in v.cfg.get("expeditions", []) if x["name"] == e["name"]), None)
        if spec is None or e.get("worn"):
            return self._abandon(v, e, worn=bool(e.get("worn")))
        ship, names = v.asm(e["rocket"]) or v.asm(e["label"]), expedition_kits(e)
        kits, units, dest = [v.kit(n) for n in names], [v.asm(n) for n in names], spec["dest"]
        if spec.get("land"):
            if ship is not None and ship.get("in_transit"):
                return
            if any(units) or (ship is not None and ship.get("node_id") != spec["from"]) or any(k and k.get("node_id") != spec["from"] for k in kits):
                return self._landed(v, e, spec, ship, names)
            if ship is None and not any(kits):          # nothing of it is left to see: taken apart on the ground, or lost on the way
                if e.get("down"):
                    return self._landed(v, e, spec, None)
                if e.get("sent") and v.tick - e["sent"] > LOST_TICKS + e.get("flight_ticks", 0):
                    e.update(done=True, lost=True)
                    self._save(e)
                    self.log("expedition_lost", expedition=e["name"], sent=e["sent"])
                return
        else:
            probe, kit = units[0], kits[0]
            if probe is not None and not probe.get("in_transit"):
                return self._survey(v, e, spec, probe)
            if ship is None or ship.get("in_transit"):
                return
            if kit is not None and kit.get("node_id") == dest:
                if v.in_contact(dest):
                    self._send(v, e, "deploy", [{"kind": "deploy_kit", "kit_id": kit_id(kit), "label": names[0]},
                                                {"kind": "bind_site_autonomy", "assembly_id": names[0], "program_id": KEEPER}], f"Deploy {names[0]} at {dest}")
                return
        if ship is None or not all(kits) or ship.get("node_id") == dest:
            return
        late = spec.get("give_up_ticks") and v.tick - e["since"] > spec["give_up_ticks"] and e.get("fuel_state") != "ready"
        if late or (ship.get("health") is not None and ship["health"] < WRECK):
            e["worn"] = True
            self._save(e)
            return self._abandon(v, e, worn=True)
        worn, most = (FRESH, FRESH_REPAIRS) if routes.solar(spec) and spec.get("land") else (REPAIR_SHIP, MAX_REPAIRS)
        if ship.get("health") is not None and ship["health"] < worn and e.get("repairs", 0) < most and v.in_contact(ship["node_id"]) \
                and v.at(ship["node_id"], D.YARD) and v.stock(ship["node_id"], "structural_parts") > 150 and v.tick - e.get("repaired", -99) > 10:
            e.update(repairs=e.get("repairs", 0) + 1, repaired=v.tick)
            self._save(e)
            self._send(v, e, f"repair-{e['repairs']}", [{"kind": "repair_assembly", "assembly_id": aid(ship)}], f"Repair the waiting ship {e['label']} at {ship['health']:.0%}")
        cooler = (v.site_sw.get(CARRIER) or {}).get("id")
        if cooler and ship.get("site_autonomy_program_id") != cooler and v.in_contact(ship["node_id"]):
            self._send(v, e, f"cooling-{CARRIER}", [{"kind": "bind_site_autonomy", "assembly_id": aid(ship), "program_id": CARRIER}],
                       f"Load the current tank cooling program on {e['label']}")
        if spec.get("land") and not self.qualify(v, spec, self._payload(spec)):     # before any fuel is bought for it
            return
        node = ship["node_id"]
        held = self.allocated.setdefault(node, {c: 0.0 for c in fuel.CAP})
        stock = {c: max(0, v.stock(node, c) - held[c]) for c in fuel.CAP}
        aboard = {c: ship.get(f"fuel_{c}_t") for c in fuel.CAP}
        payload = self._payload(spec)
        lack = depot.lacking(spec, lambda c: v.stock(node, c))
        if e.get("payload") != payload:             # another cargo needs another window
            e.update(payload=payload, window=None)

        def forecast(dv, tick):
            return fuel.plan(payload, spec.get("land"), dv, tick-v.tick, aboard, stock, **routes.terms(spec))

        def rank(dv, tick, tof):
            if not 0 < dv < 100 or not depot.lands_in_light(v, spec, tick, tof):
                return None
            if routes.solar(spec) and not (routes.lands(spec, payload, tof) and routes.fits(spec, payload, dv) and routes.keeps(spec, payload, dv, tof)):
                return None
            f = forecast(dv, tick)
            if f.state == "infeasible":
                return None
            trips = depot.trips(f.short, lack) if f.short or lack else 0
            late = trips * fuel.TANKER_LEAD + fuel.MIN_LEAD + (4 if trips else 0) > tick - v.tick
            remaining = spec.get("max_tankers", MAX_TANKERS) - depot.sent(self.l, e)
            over = trips > remaining
            dear = dv > spec.get("max_dv_km_s", 100.0)          # an early but expensive window only wastes the fuel aboard
            if routes.solar(spec):                              # months lie between two windows: what counts is when it lands
                return (over, dear, late, sum(f.short.values()) if over else 0.0, routes.arrival(tick, tof), sum(f.target.values()))
            return (over, dear, late, sum(f.short.values()) if over else 0.0, trips, tick, sum(f.target.values()))

        try:
            w = e.get("window")
            if w and w[1] > v.tick:
                f = forecast(w[0], w[1])
            else:
                w = None
                first = max(v.tick + 4, e.get("look_from", 0), spec.get("not_before_tick", 0))
                best = self.window(v, node, spec.get("orbit", dest), first, rank=rank, **({"spec": spec} if routes.solar(spec) else {}))
                if best:
                    f = forecast(best[0], best[1])
        except ValueError as exc:
            e.update(short={}, fuel_state="invalid")
            self._save(e)
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: {exc}")
            return
        if not w:
            if best is None:
                e.update(window=None, short={})
                self._save(e)
                self.l.note(v.tick, self.name, "hold", f"{e['name']}: no tank-feasible window")
                return
            e["window"] = w = list(best)
            self._save(e)
            self.log("window", expedition=e["name"], dv_km_s=round(best[0], 3), depart_tick=best[1], tof_hours=best[2], in_ticks=best[1] - v.tick, fuel_t=round(fuel_t(ship), 1))
        f = depot.eager(f, aboard, stock)
        if routes.solar(spec) and f.state != "ready" and w[1] - v.tick <= fuel.MIN_LEAD:
            g = fuel.plan(payload, spec.get("land"), w[0], w[1] - v.tick, aboard, stock, **routes.least(spec, payload, w[2]))
            f = g if g.state == "ready" else f
        for c, qty in f.reserve.items():
            held[c] += max(qty, f.load.get(c, 0))
        if not self._fuelled(v, e, ship, f, w):
            return
        if w[1] - v.tick > 3:
            return
        dry = routes.refused(spec, payload, w[0], w[2], ship)
        if dry:
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: {dry}")
            self.log("window_dropped", expedition=e["name"], why=dry, depart_tick=w[1])
            e.update(window=None, look_from=w[1] + 1)
            self._save(e)
            return
        cargo = {c: q for c, q in (spec.get("cargo") or {}).items()}
        if any(v.stock(ship["node_id"], c) < q for c, q in cargo.items()):
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: cargo not in orbit yet")
            return
        now = v.tick
        for _ in range(60):                 # the phase of a low orbit changes completely from one tick to the next
            now = max(now, (self.api.pulse() or {}).get("tick") or 0)
            if now >= w[1] - 1:
                break
            self.sleep(0.4)
        if now != w[1] - 1:                 # missed it: the next look finds another window
            e["window"] = None
            self._save(e)
            return
        ok, why = evidence.ready(spec, v.nodes.get(spec["dest"]))
        if ok and not depot.lands_in_light(v, spec, w[1], w[2]):
            ok, why = False, "it would not land with enough daylight ahead"
        if not ok:                          # asked again here: a measurement may have come in since the ship was bought
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: {why}")
            e["window"] = None
            self._save(e)
            return
        r = self._send(v, e, "depart", [{"kind": "launch_transit", "assembly_id": aid(ship), **self._target(spec),
                                         "kits": [kit_id(k) for k in kits], "tof_hours": float(w[2]), **({"cargo": cargo} if cargo else {})}],
                       f"Send {e['name']} from {ship['node_id']} to {dest}: {w[0]:.2f} km/s", verified=True)
        if r is not None:
            self.log("departure", expedition=e["name"], state=r.state, planned_tick=w[1], receipt_ticks=[x.get("tick") for x in r.receipts], result=r.summaries()[:1])
            e["window"] = None
            if r.ok:
                e["sent"] = v.tick
                if routes.solar(spec):
                    e["flight_ticks"] = routes.arrival(0, w[2])
            self._save(e)

    def _abandon(self, v, e, worn=False):
        """A mission taken off the plan. Its worn ship would break up among the stations, so it is taken apart; the kit stays."""
        ship = v.asm(e["rocket"]) or v.asm(e["label"])
        if not (e["name"] in (v.cfg.get("abandoned") or []) or worn) or (ship is not None and (ship.get("in_transit") or e.get("sent"))):
            return
        if ship is not None:
            if v.in_contact(ship.get("node_id")):
                self._send(v, e, "abandon", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"Take apart the ship of {e['name']}, which will not leave", verified=True)
            return
        e.update(done=True, abandoned=True)
        self._save(e)
        self.log("expedition_abandoned", expedition=e["name"])

    def _fuelled(self, v, e, ship, p, w):
        """Use the same fuel forecast for depot allocation, top-up and dispatch."""
        node = ship["node_id"]
        e.update(short=p.short, reserve=p.reserve, fuel_tick=v.tick, fuel_state=p.state)
        self._save(e)
        if p.state in ("infeasible", "missed"):
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: window {p.state}, needs {p.departure_t:.0f} t")
            self.log("window_dropped", expedition=e["name"], why=p.state, needs_t=round(p.departure_t, 1), depart_tick=w[1])
            e.update(window=None, look_from=w[1] + 1 if p.state == "infeasible" else v.tick + 1)
            self._save(e)
        if p.state == "load" and v.in_contact(node):
            r = self._send(v, e, f"fuel-{w[1]}", [{"kind": "refuel_assembly", "assembly_id": aid(ship), **{f"{c}_tonnes": q for c, q in p.load.items()}}],
                           f"Refuel {e['name']} in orbit: {sum(p.load.values()):.1f} t")
            if r is not None:
                self.log("refuelled", expedition=e["name"], state=r.state, result=r.summaries()[:1])
        return p.state == "ready"

    @staticmethod
    def _payload(spec):
        return depot.payload(spec)

    @staticmethod
    def _target(spec):
        if "lat" in spec:
            return {"target_body": spec["body"], "target_lat_deg": spec["lat"], "target_lon_deg": spec["lon"]}
        return {"destination_node": spec["dest"]}

    def _landed(self, v, e, spec, ship, names=()):
        """On the ground. The empty stage is worth about 60 t of metal and parts to the mine, so it is taken apart."""
        there = [x["node_id"] for x in [v.kit(n) or v.asm(n) for n in names] if x and str(x.get("node_id")).startswith("site:")]
        where = ship.get("node_id") if ship is not None else e.get("site") or (there + [spec["dest"]])[0]      # coordinates get a node of their own
        if ship is not None:
            built = sum(str(a.get("label")).startswith("mn-") and a.get("node_id") == where for a in v.assemblies)
            e.setdefault("down", v.tick)
            packed = any(v.kit(k) for k in names)         # still waiting for sunlight: see mine.daylight
            if (packed and v.tick - e["down"] < 90) or (built < 3 and v.tick - e["down"] < 15):       # a new site cannot store the stage's 60 t until its first machines stand
                e["site"] = where
                self._save(e)
                return
            if e["tries"].get("scrap", 0) < 4 and v.in_contact(where):
                e["site"] = where
                self._save(e)
                self._send(v, e, "scrap", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"Take the landed stage of {e['name']} apart for the mine", verified=True)
            if e["tries"].get("scrap", 0) < 4:
                return
        e["done"] = True
        self._save(e)
        self.log("landed", expedition=e["name"], site=e.get("site", where), ticks=v.tick - e["since"])

    # ---- the survey
    def _survey(self, v, e, spec, probe):
        todo, done = grid(spec["radius_deg"]), e.get("scans", 0)
        if done >= len(todo):
            if v.tick - e["last_scan"] > 40:
                e["done"] = True
                self._save(e)
                self.log("survey_done", expedition=e["name"], cells=len(self.l.get("geoscan") or {}), best=self.best())
            return
        if not v.in_contact(spec["dest"]) or v.tick - e.get("last_scan", -9) < 2:
            return
        lat, lon = todo[done]
        r = self._send(v, e, f"scan{done}", [{"kind": "scan_surface_swathe", "assembly_id": aid(probe), "body_id": spec["body"], "center_lat_deg": lat,
                                              "center_lon_deg": lon, "radius_deg": spec["radius_deg"]}], f"Survey {spec['body']} around {lat}, {lon}")
        if r is None or r.ok:
            e["scans"] = done + 1
            if done == 0 and r is not None:
                self.log("first_scan", result=r.summaries()[:1])
        e["last_scan"] = v.tick
        self._save(e)

    def _harvest(self):
        """Survey cells arrive once on the stream and are kept nowhere else."""
        mark, new = self.l.get("geoscan_mark", 0), 0
        cells = None
        for rowid, p in self.api.packets("recon_geoscan", mark):
            cells = self.l.get("geoscan") or {} if cells is None else cells
            for c in p.get("cells") or []:
                cells[f"{c['body_id']}:{c['lat_deg']}:{c['lon_deg']}"] = {"g": c.get("grades"), "slope": c.get("terrain_slope_deg"), "boulder": c.get("boulder_hazard"),
                                                                           "sun": c.get("horizon_sun_mask"), "sigma": c.get("noise_sigma")}
                new += 1
            mark = rowid
        if cells is not None:
            self.l.set("geoscan", cells)
            self.l.set("geoscan_mark", mark)
            self.log("geoscan", new=new, total=len(cells), best=self.best())

    def best(self):
        """The richest cells seen so far, for each ore."""
        out = {}
        for where, c in (self.l.get("geoscan") or {}).items():
            for ore, g in (c["g"] or {}).items():
                out.setdefault(ore, []).append((g, where, c["slope"]))
        return {ore: sorted(x, reverse=True)[:3] for ore, x in out.items()}
