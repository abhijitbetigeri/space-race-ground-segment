"""Ships that go on from low orbit: wait for a cheap window, transfer, deploy, survey.

A flight brings the ship and its kit to low orbit and hands them over here. Every step is
read from the world, so a restart or a lost message resumes where things really are.
"""
from __future__ import annotations

import math
import re
import time
from dataclasses import replace

from . import astro, depot, designs as D, evidence, fuel, orewatch, routes
from .experiment import QUOTE
from .fuel import LANDING_SHARE
from .planners import CARRIER, KEEPER, MAX_TANKERS, TOFS, _values, aid, descent_program, expedition_kits, fuel_t, kit_id

LOOK_TICKS = 150
TOP_UPS = 80                # refuelling orders per window. Hydrogen boils off while a ship waits, so topping up goes on until it leaves: with 12
                            # the first ship to ast_s_0169 sat 37 ticks without any and ran dry on the way
REPAIR_SHIP, MAX_REPAIRS = 0.42, 1      # one repair adds 25% and takes 8.3 t of parts, about $67k
FRESH, FRESH_REPAIRS = 0.97, 5          # a hull taken apart yields its health times 60.6 t: 36.3 fresh, 10.8 at 0.30, 9.6 at 0.26. A mine far away starts on it
YARD_SHIP, YARD_REPAIRS = 0.75, 80       # a ship our yard built waits with full tanks and cannot be packed: it is mended well before it would count as a wreck
HURT = 0.6                  # below this a waiting ship is mended every few ticks: in a debris cloud it loses 2.15% per tick and one repair adds 25%
WRECK = 0.3                 # a waiting ship this worn is taken apart: its debris would hit a hundred stations
LEAVE = 8, 14               # least and most ticks before its departure from which the service does nothing but wait for it: with several lifts under way a round of the
                            # service takes up to 10, and a ship whose moment falls between two looks misses it. On 25 December rounds took 12 to 72
PATIENT = 40                # and most of all, while rounds take longer than that: such a wait costs less than a flight
LOST_TICKS = 60             # a ship not seen for this long after leaving is gone: the longest flight takes 16


TANKS = re.compile(r"exceeding active tank capacity ([\d.]+)t")
SLOWEST = 0.92              # of the exhaust speed we plan a new kind of ship with: below it no hydrogen is bought


def too_fast(v, spec, node, tick, bare, own):
    """(hours, km/s) of a flight that needs well over a full tank even at the exhaust speed we count on, or None."""
    for hours in range(int(spec["tof_hours"][0]), 200, -40):
        try:
            dv = astro.transfer({"nodes": list(v.nodes.values())}, node, spec["dest"], tick + 2, float(hours)).dv_total
        except (astro.LambertError, ValueError, ZeroDivisionError):
            continue
        if math.isfinite(dv) and bare * math.expm1(dv / own.ve) > 1.3 * own.tank:
            return hours, dv
    return None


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


LESS = re.compile(r"insufficient (\w+) at '[^']*': need [\d.]+t, have ([\d.]+)t")
HULL_TRIES = 12          # orders to take a landed hull apart, as many as _send allows; then the mine goes on without it


class ExpeditionPlanner:
    name = "expedition"

    def __init__(self, ledger, dispatcher, log, api, sleep=time.sleep, qualify=lambda *a: False):
        self.l, self.d, self.log, self.api, self.sleep, self.qualify = ledger, dispatcher, log, api, sleep, qualify
        self.seen, self.rounds, self.leave = None, [], LEAVE[0]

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
        self.rounds = (self.rounds + [v.tick - self.seen])[-5:] if self.seen else []
        self.seen, self.leave = v.tick, min(PATIENT, max([LEAVE[0]] + [n + 1 for n in self.rounds]))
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
                if e.get("leaving") and not e.get("sent"):      # the receipt of its departure was lost: the world shows that it left
                    self._left(e, spec, *e["leaving"])
                    self._save(e)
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
        first = bool(spec.get("depot_first") and spec.get("vessel"))
        if first and e.get("quote") is None:            # the server has answered for this kind of ship before: its tank names it
            known = next((x["quote"] for x in self.l.get("expeditions") or [] if abs(((x.get("quote") or {}).get("tank_t") or 0.0) - fuel.ship_of(spec).tank) < 1.0 and x["quote"].get("ve_km_s")), None)
            if known:
                e["quote"] = dict(known)
                self._save(e)
        store = first and ship is None and all(kits) and not e.get("sent") and (e.get("quote") is not None or not fuel.ship_of(spec).unproven)
        if store:                                       # its fuel is collected first; empty tanks stand in for the ship
            ship = {"node_id": spec["from"], "site_autonomy_program_id": (v.site_sw.get(CARRIER) or {}).get("id"), **{f"fuel_{c}_t": 0.0 for c in fuel.ship_of(spec).cap}}
            e["storing"] = spec["from"]
        elif e.pop("storing", None):
            self._save(e)
        if first and ship is None and all(kits):        # a new kind of ship is built for a moment, to ask what it is charged
            shut = depot.gate(v, spec["from"], ship=True)
            if shut:
                self.l.note(v.tick, self.name, "hold", f"{e['name']}: {spec['from']} is shut, {shut}")
                return
        if spec.get("vessel") and all(kits) and not store and not self._built(v, e, spec, ship):
            return
        if ship is None or not all(kits) or ship.get("node_id") == dest:
            return
        late = spec.get("give_up_ticks") and v.tick - e["since"] > spec["give_up_ticks"] and e.get("fuel_state") != "ready"
        if late or (ship.get("health") is not None and ship["health"] < WRECK):
            e["worn"] = True
            self._save(e)
            return self._abandon(v, e, worn=True)
        worn, most = (FRESH, FRESH_REPAIRS) if routes.solar(spec) and spec.get("land") else (REPAIR_SHIP, MAX_REPAIRS)
        if spec.get("vessel"):
            worn, most = YARD_SHIP, YARD_REPAIRS
        if ship.get("health") is not None and ship["health"] < worn and e.get("repairs", 0) < most and v.in_contact(ship["node_id"]) \
                and v.at(ship["node_id"], D.YARD) and v.stock(ship["node_id"], "structural_parts") > 150 and v.tick - e.get("repaired", -99) > (10 if ship["health"] >= HURT else 4):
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
        held = self.allocated.setdefault(node, {c: 0.0 for c in fuel.FUELS})
        own_fuel, free = depot.for_ship(v, self.l, spec, e, node)
        stock = e["there"] = {c: own_fuel[c] + max(0, free[c] - held[c]) for c in fuel.FUELS}         # a tanker's load is its ship's, the rest goes by departure
        aboard = {c: ship.get(f"fuel_{c}_t") for c in fuel.ship_of(spec).cap}
        payload = self._payload(spec)
        on_way, took, close = depot.coming(self.l, e, v), depot.took(self.l), depot.apart(self.l, fuel.ship_of(spec))
        if store:                                       # what the stations burn while it is built and filled is not for it
            stock["lox"] = max(0.0, stock["lox"] - max(depot.STAND, (e.get("window") or [0, 0])[1] - v.tick) * v.cfg.get("propellant_per_station_tick", 0.0) * len(v.at(node)))
        lack = depot.lacking(spec, lambda c: v.stock(node, c) + on_way.get(c, 0.0))
        if e.get("payload") != payload or e.get("bound", spec["dest"]) != spec["dest"]:      # another cargo or another body needs another window
            e.update(payload=payload, window=None)
        e["bound"] = spec["dest"]

        def forecast(dv, tick, more=on_way):            # what is still to be bought counts what flies already; what goes aboard does not
            there = {c: q + more.get(c, 0.0) for c, q in stock.items()}
            return fuel.plan(payload, spec.get("land"), dv, tick-v.tick, aboard, there, **routes.terms(spec))

        def rank(dv, tick, tof):
            if not 0 < dv < 100 or not depot.lands_in_light(v, spec, tick, tof):
                return None
            if routes.solar(spec) and not (routes.lands(spec, payload, tof) and routes.fits(spec, payload, dv) and routes.keeps(spec, payload, dv, tof)):
                return None
            f = forecast(dv, tick)
            if f.state == "infeasible":
                return None
            trips = depot.trips(f.short, lack) if f.short or lack else 0
            late = depot.lead(trips, took, close) > tick - v.tick
            remaining = spec.get("max_tankers", MAX_TANKERS) - depot.sent(self.l, e)
            over = trips > remaining
            dear = dv > spec.get("max_dv_km_s", 100.0)          # an early but expensive window only wastes the fuel aboard
            if routes.solar(spec):                              # months lie between two windows: what counts is when it lands
                return (over, dear, late, sum(f.short.values()) if over else 0.0, routes.arrival(tick, tof), sum(f.target.values()))
            return (over, dear, late, sum(f.short.values()) if over else 0.0, trips, tick, sum(f.target.values()))

        own = self._own_tanks(v, e, spec, node, payload, aboard, depot.lead(1, took), on_way)
        try:
            w = e.get("window")
            if own:
                w = e["window"]
                f = forecast(w[0], w[1])
            elif w and w[1] > v.tick:
                f = forecast(w[0], w[1])
            else:
                w = None
                first = max(v.tick + (depot.HURRY + 15 if store else 4), e.get("look_from", 0), spec.get("not_before_tick", 0))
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
            e.pop("from_tanks", None)
            self._save(e)
            self.log("window", expedition=e["name"], dv_km_s=round(best[0], 3), depart_tick=best[1], tof_hours=best[2], in_ticks=best[1] - v.tick, fuel_t=round(fuel_t(ship), 1))
        gap = self._gap(spec, payload, w, w[1] - v.tick, aboard, stock, on_way, took) if not f.short else 0.0
        f = depot.eager(replace(forecast(w[0], w[1], {}), short=f.short), aboard, stock, fuel.ship_of(spec))
        full = f
        if own:
            f = self._fill(spec, f, aboard, stock, on_way, w[1] - v.tick, took)
        if gap:
            f = replace(f, state="supply" if f.state == "ready" else f.state, short={"lh2": gap})
        if routes.solar(spec) and f.state != "ready" and w[1] - v.tick <= self.leave:
            g = fuel.plan(payload, spec.get("land"), w[0], w[1] - v.tick, aboard, stock, **routes.least(spec, payload, w[2]))
            f = g if g.state == "ready" else f
        burns = fuel.ship_of(spec).burns
        if f.state == "ready" and full.state == "load" and routes.solar(spec) and burns != "lh2":
            # called ready with less than the check at the departure asks for, while there is more in the depot: that goes aboard first (mx-54, tick 162,980)
            fade = math.exp(-routes.docked(fuel.ship_of(spec)) * (w[1] - v.tick))
            if routes.refused(spec, payload, w[0], w[2], {f"fuel_{c}_t": q * (fade if c == burns else 1.0) for c, q in aboard.items()}):
                f = full
        for c, qty in f.reserve.items():
            held[c] += max(0, max(qty, f.load.get(c, 0)) - own_fuel[c])
        if store:
            return self._store(v, e, spec, ship, f, forecast(w[0], w[1], {}).short, w, stock, payload)
        if spec.get("vessel") and not self._priced(v, e, spec, ship):
            return
        if spec.get("depot_first") and fuel_t(ship) < 0.5 and w[1] - v.tick > depot.STAND + LEAVE[1]:
            n = e["parted"] = e.get("parted", 0) + 1            # it has told its price and would stand there empty for hundreds of ticks
            self._save(e)
            self._send(v, e, f"part-{n}", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"Take the empty ship of {e['name']} apart until its fuel is there", verified=True)
            return
        if not self._fuelled(v, e, ship, f, w):
            if f.state != "load" or w[1] - v.tick > self.leave or not routes.least_lh2(spec):       # without that check nothing says whether it has enough
                return
            # its last load went aboard just now, and the next look would come after the flight: methane-104 was full 7 ticks before its last one and stayed (tick 174,633)
            ship, at = self._reread(v, ship)
            if w[1] - at < 1 or routes.refused(spec, payload, w[0], w[2], ship):
                return
            e["fuel_state"] = "ready"
            self._save(e)
        if w[1] - v.tick > self.leave:
            return
        why = orewatch.why_not(v, self.l, spec)
        other = self._elsewhere(v, spec, node, payload, aboard) if why else ""
        if other:                                           # it keeps its fuel: a person changes its target in the configuration
            if self.l.note(v.tick, self.name, "alarm", f"{e['name']} stays in orbit: {why}; {other} is untouched and in reach"):
                self.log("ore_hold", expedition=e["name"], why=why, instead=other, depart_tick=w[1])
            return
        def short_of(seen, at, extra=0.0):                  # counted on what is in the tanks when it leaves, not on what was there at the look
            tank = f"fuel_{fuel.ship_of(spec).burns}_t"
            q = seen.get(tank)
            q = (q + extra) * math.exp(-routes.docked(fuel.ship_of(spec)) * max(0, w[1] - at)) if type(q) in (int, float) else q
            return routes.refused(spec, payload, w[0], w[2], dict(seen, **{tank: q}))

        dry, drop = short_of(ship, v.tick), 0.0
        if dry and w[1] - v.tick > 3:                       # the plan has enough, the count of what will be left at the landing has not
            if fuel.ship_of(spec).burns == "lh2" and v.in_contact(node):
                drop = depot.last_drop(aboard, stock, fuel.ship_of(spec))
            if not drop or short_of(ship, v.tick, drop):      # a last load may still come
                return
            r = self._send(v, e, f"fuel-{w[1]}", [{"kind": "refuel_assembly", "assembly_id": aid(ship), "lh2_tonnes": drop}], f"Last refuelling of {e['name']}: {drop:.1f} t")
            if r is None or not r.ok:
                return
            self.log("refuelled", expedition=e["name"], state=r.state, result=r.summaries()[:1])
        if routes.least_lh2(spec) and w[1] - v.tick > 3:    # that look is old by the time it leaves: the tanks are read again
            self._until(v, w[1] - 5)
            ship, at = self._reread(v, ship)
            dry = short_of(ship, at)
            if dry and w[1] - at > 3:
                return
        dry = dry or depot.before(self.l, spec, "land")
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
        now = self._until(v, w[1] - 1)      # the phase of a low orbit changes completely from one tick to the next
        if now >= w[1] and node == ship.get("node_id") and spec.get("land") and routes.solar(spec) and fuel.ship_of(spec).burns != "lh2":
            # it was chosen from the look, and a slow round comes here 15 to 30 ticks later: methane-97 was full and lost one flight after another (tick 174,982)
            ship, at = self._reread(v, ship)
            best = routes.from_tanks(v.nodes, spec, node, payload, {c: ship.get(f"fuel_{c}_t") for c in aboard}, at, at + 3, at + 3 + LEAVE[1]) if self._read(ship, aboard) else None
            if best and depot.lands_in_light(v, spec, best[1], best[2]):
                self.log("window", expedition=e["name"], dv_km_s=round(best[0], 3), depart_tick=best[1], tof_hours=best[2], in_ticks=best[1] - at, why=f"the one at {w[1]} passed in this round")
                e["window"] = w = list(best)
                self._save(e)
                now = self._until(v, w[1] - 1)
        if now != w[1] - 1:                 # missed it: the next look finds another window
            self.log("window_dropped", expedition=e["name"], why="its tick had passed", depart_tick=w[1], tick=now)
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
        orewatch.leaving(v, self.l, spec, self.log)
        e["leaving"] = [max(v.tick, now), w[2]]
        self._save(e)
        r = self._send(v, e, "depart", [{"kind": "launch_transit", "assembly_id": aid(ship), **self._target(spec),
                                         "kits": [kit_id(k) for k in kits], "tof_hours": float(w[2]), **({"cargo": cargo} if cargo else {})}],
                       f"Send {e['name']} from {ship['node_id']} to {dest}: {w[0]:.2f} km/s", verified=True)
        if r is not None:
            self.log("departure", expedition=e["name"], state=r.state, planned_tick=w[1], receipt_ticks=[x.get("tick") for x in r.receipts], result=r.summaries()[:1])
            e["window"] = None
            if r.ok:
                self._left(e, spec, *e["leaving"])
            self._save(e)

    def _store(self, v, e, spec, ship, f, lacks, w, stock, payload):
        """The fuel for a ship that does not stand there yet. It is built once all of it is in the depot, shortly before it leaves, while the node is clear."""
        node, wait = spec["from"], w[1] - v.tick
        own = fuel.ship_of(spec)
        if own.unproven and not self._priced(v, e, spec, ship):             # its price is known by now, and it was a bad one
            return
        if f.state not in ("infeasible", "missed"):
            f = replace(f, state="supply", load={})
            if lacks and sum(lacks.values()) < depot.MIN_TANKER and not routes.refused(spec, payload, w[0], w[2], {f"fuel_{c}_t": min(stock[c], own.cap[c]) * 0.99 for c in own.cap}):
                lacks, f = {}, replace(f, short={})                         # not worth a lift
            if wait <= depot.HURRY:                                         # too late to build and fill it for this flight: the next one
                f = replace(f, state="missed")
        self._fuelled(v, e, ship, f, w)
        goods = depot.lacking(spec, lambda c: v.stock(node, c))
        if f.state != "supply" or lacks or goods or wait > depot.BEGIN:
            return
        shut = depot.gate(v, node, ship=True)
        if shut:
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: {node} is shut, {shut}")
            return
        self._built(v, e, spec, None)

    def _elsewhere(self, v, spec, node, payload, aboard):
        """An untouched body of another mission that this ship can reach with what is in its tanks, or ""."""
        taken = {orewatch.body(s) for s in v.cfg.get("expeditions") or [] for e in self.l.get("expeditions") or [] if e["name"] == s["name"]}
        for s in v.cfg.get("expeditions") or []:
            to = orewatch.body(s)
            if to in taken or not s.get("tof_hours") or fuel.ship_of(s) is not fuel.ship_of(spec) or not v.nodes.get(to) or orewatch.why_not(v, self.l, dict(s, dug_ok=False)):
                continue
            first = max(v.tick + 4, s.get("not_before_tick", 0))
            if routes.from_tanks(v.nodes, s, node, payload, aboard, v.tick, first, v.tick + s.get("look_ticks", routes.LOOK_TICKS)):
                return to
        return ""

    def _own_tanks(self, v, e, spec, node, payload, aboard, lead, on_way):
        """Is the window one for what is in the tanks? A ship that has enough for a flight takes that one, however the plan counts, and one whose
        window has come too close for another tanker looks for a flight it can still make."""
        ship, w = fuel.ship_of(spec), e.get("window")
        if ship.burns == "lh2" or not routes.solar(spec) or not spec.get("land") or any(type(q) not in (int, float) or not q > 0 for q in aboard.values()):
            return False
        w = w if w and w[1] > v.tick else None
        planned = w and not e.get("from_tanks")
        if w and w[1] - v.tick <= 2 * LEAVE[1] and not planned:         # settled: it is about to leave
            return True
        if planned and (on_way or w[1] - v.tick > lead) and routes.refused(spec, payload, w[0], w[2], {f"fuel_{c}_t": q for c, q in aboard.items()}):
            return False                                                # the tankers of the plan are still coming
        first = max(v.tick + 4, e.get("look_from", 0), spec.get("not_before_tick", 0))
        best = routes.from_tanks(v.nodes, spec, node, payload, aboard, v.tick, first, first + spec.get("look_ticks", routes.LOOK_TICKS))
        if best and not depot.lands_in_light(v, spec, best[1], best[2]):
            best = None
        if best and list(best) != w:
            self.log("window", expedition=e["name"], dv_km_s=round(best[0], 3), depart_tick=best[1], tof_hours=best[2], in_ticks=best[1] - v.tick, fuel_t=round(sum(aboard.values()), 1), why="its own tanks")
        if best or not planned:
            e.update(window=list(best) if best else None, from_tanks=bool(best))
            self._save(e)
        return bool(best)

    @staticmethod
    def _fill(spec, f, aboard, stock, on_way, wait, took):
        """The ship may leave as it is. `fill_t` tonnes would give it more departures to choose from: they are bought while a tanker is surely in
        time, and what is in the depot goes aboard."""
        ship, goal = fuel.ship_of(spec), spec.get("fill_t", 0.0)
        target = {c: fuel.ceil_kg(min(goal * q, ship.cap[c] - fuel.KG)) for c, q in ship.mix}
        reserve = {c: fuel.ceil_kg(target[c] - aboard[c]) for c in target}
        calm = replace(f, state="ready", target=target, reserve={}, short={}, load={})
        if sum(reserve.values()) < depot.MIN_FILL or wait <= LEAVE[1]:
            return calm
        thin, short = ship.burns, {}
        if wait > depot.lead(1, took) + depot.LAST and reserve[thin] - stock[thin] - on_way.get(thin, 0.0) >= depot.MIN_FINE:
            # oxygen in the depot does not count: the stations use it up, and it would make the tanker wait for more to bring
            short = {c: q for c, q in ((c, fuel.ceil_kg(q - on_way.get(c, 0.0) - (stock[c] if c == thin else 0.0))) for c, q in reserve.items()) if q > 0.0}
        return depot.eager(replace(calm, state="supply", reserve=reserve, short=short), aboard, stock, ship)

    @staticmethod
    def _gap(spec, payload, w, wait, aboard, stock, on_way, took):
        """Tonnes of hydrogen the last tanker must bring although the plan has enough: the plan does not charge for surplus oxygen, the
        count of what is left at the landing does, and it decides whether the ship may leave."""
        ship = fuel.ship_of(spec)
        if ship.burns != "lh2" or not routes.least_lh2(spec) or not 2 * fuel.MIN_LEAD < wait <= depot.lead(1, took) + depot.LAST:
            return 0.0
        there = (aboard["lh2"] + stock["lh2"] * depot.KEEP + on_way.get("lh2", 0.0)) * math.exp(-ship.fade * wait)
        left = routes.hydrogen_at_landing(spec, payload, w[0], w[2], aboard.get("lox", 0.0), there)
        miss = routes.least_lh2(spec) + 0.2 - left
        return fuel.ceil_kg(miss * math.exp(ship.fade * (wait + routes.arrival(0, w[2])))) if miss > 0 else 0.0

    @staticmethod
    def _left(e, spec, tick, hours):
        e["sent"] = tick
        if routes.solar(spec):
            e["flight_ticks"] = routes.arrival(0, hours)

    def _until(self, v, tick):
        """Wait for a tick; returns the one it is then."""
        now = v.tick
        for _ in range(130 if tick - now <= 14 else 700):
            now = max(now, (self.api.pulse() or {}).get("tick") or 0)
            if now >= tick:
                break
            self.sleep(0.4)
        return now

    def _reread(self, v, ship):
        """(the ship as it stands now, the tick it was read at). Not to be seen any more counts as tanks that could not be read."""
        snap = self.api.snapshot(max_age=0)
        fresh = next((a for a in _values(snap.get("assemblies")) if aid(a) == aid(ship)), None)
        return fresh or {}, snap.get("tick") or v.tick

    def _priced(self, v, e, spec, ship):
        """Before hydrogen is bought for a new kind of ship: ask, with an empty tank, for a flight no full tank could pay for. The refusal names
        hydrogen and speed, and so the exhaust speed we are charged at. Too low, and the mission holds. Other words teach nothing and change nothing."""
        q, own = e.get("quote"), fuel.ship_of(spec)
        if q is None:
            if fuel_t(ship) > 0.5:
                return not own.unproven
            if not v.in_contact(ship["node_id"]):
                return False
            bare = own.dry + sum(D.STATIONS[k]["mass"] for k in spec["kits"])       # without its cargo, which may not be up yet
            ask = e.get("ask") or too_fast(v, spec, ship["node_id"], v.tick, bare, own)
            if ask is None:
                return not own.unproven
            e["ask"] = ask                                  # an order that got no answer goes out again as it was
            r = self._send(v, e, "price", [{"kind": "launch_transit", "assembly_id": aid(ship), **self._target(spec), "kits": [kit_id(v.kit(n)) for n in expedition_kits(e)],
                                            "tof_hours": float(ask[0])}], f"Ask what {own.blueprint} is charged: this flight must be refused", verified=True)
            if r is None:
                return not own.unproven
            if r.state not in ("done", "failed"):
                return False
            said = next((x for x in map(QUOTE.search, r.summaries()) if x), None)
            need, cruise, keep, dv = (float(x or 0.0) for x in said.groups()) if said else (None,) * 4
            q = e["quote"] = {"tick": v.tick, "ve_km_s": round(dv / 1000 / math.log1p(cruise / (bare + keep)), 3) if said and cruise > 0 else None, "text": r.summaries()[:1]}
            if own.unproven:
                tank = next((x for x in map(TANKS.search, r.summaries()) if x), None)
                q["tank_t"] = float(tank[1]) if tank else None
            self._save(e)
            self.log("price", expedition=e["name"], planned_km_s=round(own.ve, 3), **q)
        if own.unproven and (q["ve_km_s"] is None or (q.get("tank_t") or 0.0) < own.tank - 1.0):
            e.update(short={}, reserve={})
            self._save(e)
            self.l.note(v.tick, self.name, "stuck", f"{e['name']}: the server counts a tank of {q.get('tank_t')} t, planned with {own.tank:.0f} t; no fuel is bought")
            return False
        if q["ve_km_s"] is not None and q["ve_km_s"] < SLOWEST * own.ve:
            e.update(short={}, reserve={})
            self._save(e)
            self.l.note(v.tick, self.name, "stuck", f"{e['name']}: charged at an exhaust speed of {q['ve_km_s']} km/s, planned with {own.ve:.2f}")
            return False
        return True

    def _built(self, v, e, spec, ship):
        """The mission's own ship stands in orbit with its landing program aboard. Our yard builds it once everything is there."""
        own, node = spec["vessel"], spec["from"]
        if ship is not None:
            if "powered_descent" in (ship.get("flight_programs") or {}):
                return True
            if v.in_contact(ship["node_id"]):
                self._send(v, e, "program", [{"kind": "bind_flight_software", "assembly_id": aid(ship), "phase": "powered_descent",
                                              "program_id": descent_program(spec, v.nodes)[0]}], f"Load the landing program on {own['label']}")
            return False
        name = fuel.ship_of(spec).blueprint
        lacks = [c for c, q in {**own["materials"], **(own.get("stock") or {})}.items() if v.stock(node, c) < q]
        if name not in v.blueprints or lacks or not v.at(node, D.YARD) or not v.in_contact(node) or v.tick - e.get("built", -99) < 5:
            self.l.note(v.tick, self.name, "hold", f"{e['name']}: {own['label']} waits for {', '.join(lacks) or 'the yard'}")
            return False
        e["built"] = v.tick
        self._save(e)
        r = self._send(v, e, f"build-{e['parted']}" if e.get("parted") else "build", [{"kind": "build_assembly", "blueprint_id": name, "node_id": node, "use_local_fabrication": True, "label": own["label"]}],
                       f"Build {own['label']} at {node} for {e['name']}")
        if r is not None:
            self.log("vessel", expedition=e["name"], state=r.state, result=r.summaries()[:1])
        return False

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

    @staticmethod
    def _read(ship, tanks):
        return all(type(ship.get(f"fuel_{c}_t")) in (int, float) and ship[f"fuel_{c}_t"] >= 0 for c in tanks)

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
            load = dict(p.load)
            for _ in range(4):                          # the stations burn from the same tanks every tick, so what was seen may be a little more than what is there
                r = self._send(v, e, f"fuel-{w[1]}", [{"kind": "refuel_assembly", "assembly_id": aid(ship), **{f"{c}_tonnes": q for c, q in load.items()}}],
                               f"Refuel {e['name']} in orbit: {sum(load.values()):.1f} t")
                if r is None:
                    break
                self.log("refuelled", expedition=e["name"], state=r.state, result=r.summaries()[:1])
                less = LESS.search(" ".join(map(str, r.summaries()))) if r.state == "failed" else None
                if not less or not load.get(less[1]):
                    break
                there = min(float(less[2]), load[less[1]])
                load[less[1]] = math.floor(1000 * (there - max(0.6, 0.03 * there))) / 1000       # at once, with what there is: a refused load is gone at the next look
                load = {c: q for c, q in load.items() if q >= 0.05}
                if not load:
                    break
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
            n = e["tries"].get("scrap", 0)                 # a light mine stands still without this metal: after four refusals ask every 6 ticks
            if n >= 4 and v.tick - e.get("hull_tick", v.tick - 6) < 6:
                return
            if n < HULL_TRIES and v.in_contact(where):
                e["site"], e["hull_tick"] = where, v.tick
                self._save(e)
                self._send(v, e, "scrap", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"Take the landed stage of {e['name']} apart for the mine", verified=True)
            if e["tries"].get("scrap", 0) < HULL_TRIES:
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
