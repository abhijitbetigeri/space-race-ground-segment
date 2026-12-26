"""Planners. Each looks at the same View and proposes; only the dispatcher sends.

  FlightPlanner       carries one approved flight from purchase to deployment
  MaintenancePlanner  repairs, retires, shelters, rebinds, clears spent stages
  GrowthPlanner       picks the next flight or ground station by payback
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from rules import bridge

from . import answer, approvals, bodies, depot, designs as D, evidence, fuel, mandate, orewatch, radio, routes
from .dispatcher import send_all

ROOT = Path(__file__).resolve().parent.parent
ASCENT, KEEPER = "ascent_v1", "site_fdir_v4"
ASCENT_SRC = (ROOT / "flight_sw" / f"{ASCENT}.py").read_text()
KEEPER_SRC = (ROOT / "flight_sw" / f"{KEEPER}.py").read_text()
REENTRY, CARRIER = "reentry_v1", "site_carrier_v4"
REENTRY_SRC = (ROOT / "flight_sw" / f"{REENTRY}.py").read_text()
SITE_SLOTS, OLD_SITE_SW = 32, ("site_carrier_v1", "site_fdir_v3", "site_carrier_v2")
CARRIER_SRC = (ROOT / "flight_sw" / f"{CARRIER}.py").read_text()
DESCENT = "descent_v1"
DESCENT_SRC = (ROOT / "flight_sw" / f"{DESCENT}.py").read_text()
MICRO = "descent_micro_v2"              # for bodies with almost no gravity; registered once a mission lands on one
MICRO_SRC = (ROOT / "flight_sw" / f"{MICRO}.py").read_text()
GENTLE = "descent_micro_v3"             # the same for a ship of low thrust: it brakes no harder than the engines can. Of 400 simulated landings from
GENTLE_SRC = (ROOT / "flight_sw" / f"{GENTLE}.py").read_text()      # up to 100 km the nuclear ship lost most with v2 and none with this one
LANDING_FUEL_T = 6.5        # the stand used up to 5.4 t with a full load, and leaving orbit takes some more
MAX_TRIES = 4
MAX_TANKERS = 3
SIDE = {"build", "prepare", "supply", "restock", "ready", "deploy", "scrap"}      # steps of a lift that need no answer before the next lift is looked at
PAD_T = 2_450.0             # what the pad's tanks are filled to. They hold 2,624 t; of four purchases made for four rockets at once two were refused
MOST_LAUNCHES = 4           # a tick, for the whole company (docs_actions.md, section 1)
SLOTS = 8                   # lifts prepared side by side. One at a time took 29, 29 and 31 ticks per tanker on 24 December, and hydrogen ships missed their windows
TOFS = (60, 72, 84, 96, 108, 120, 132)      # hours to the Moon and its neighbourhood


class View:
    """One consistent look at the company and the world."""

    def __init__(self, snap, pulse, macro, nodes, cfg, ports=None):
        self.cfg, self.macro, self.nodes = cfg, macro, nodes
        self.pulse_assemblies = (pulse or {}).get("assemblies") or []
        self.tick = max(snap.get("tick") or 0, (pulse or {}).get("tick") or 0)
        self.cash = float(snap.get("cash_usd", snap.get("cash", 0.0)) or 0.0)
        self.debt = float(snap.get("credit_debt") or 0.0)
        self.assemblies = list(_values(snap.get("assemblies")))
        self.kits = list(_values(snap.get("payload_kits")))
        self.inventories = snap.get("inventories") or {}
        self.pads = snap.get("earth_pads") or {}
        self.discovered = snap.get("discovered_asteroids") or {}
        self.intel = (snap.get("company") or {}).get("intel") or snap.get("intel") or {}
        self.links = snap.get("node_links") or {}
        self.blueprints = {b.get("name"): b for b in _values(snap.get("blueprints"))}
        self.flight_sw = {p.get("name"): p for p in _values(snap.get("flight_software"))}
        self.site_sw = {p.get("name"): dict(p, id=k) for k, p in _items(snap.get("site_autonomy_programs"))}
        self.ports, self.home = ports or {}, snap.get("home_spaceport_id")
        self.home_weather = ((pulse or {}).get("home_weather") or {}).get("clearance")

    def mfg(self, port):
        return float((self.ports.get(port) or {}).get("manufacturing_cost_mult") or 1.25)

    def fuel_mult(self, port):
        return float((self.ports.get(port) or {}).get("propellant_cost_mult") or 1.25)

    def pad_ready(self, port):
        p = self.pads.get(port)
        return bool(p) and (p.get("operational_tick") or 0) <= self.tick

    def weather(self, port):
        if port == self.home and self.home_weather:
            return self.home_weather
        return ((self.pads.get(port) or {}).get("weather") or {}).get("clearance", "unknown")

    def asm(self, label):
        return next((a for a in self.assemblies if a.get("label") == label or aid(a) == label), None)

    def kit(self, label):
        return next((k for k in self.kits if k.get("label") == label), None)

    def stock(self, node, com):
        return float((self.inventories.get(node) or {}).get(com, 0.0))

    def in_contact(self, node):
        """The stream reports the link every tick; the snapshot may be a few ticks old. A site that is about to pass behind the Sun counts as silent already."""
        live = [a.get("link_tier") for a in self.pulse_assemblies if a.get("node_id") == node and a.get("link_tier")]
        tier = live[0] if live else (self.links.get(node) or {}).get("tier", "high_gain_pass")
        return tier == "high_gain_pass" and not radio.fades(self.nodes.get(node), self.tick)

    def at(self, node, kind=None):
        return [a for a in self.assemblies if a.get("node_id") == node and not a.get("in_transit")
                and D.kind_of(a.get("label")) and (kind is None or D.kind_of(a.get("label")) == kind)]

    def debris(self, node):
        n = self.nodes.get(node) or {}
        return int(1000 * (n.get("orbital_debris_t") or 0)), int(10 * (n.get("collision_risk_pct") or 0))


def _values(x):
    return (x or {}).values() if isinstance(x, dict) or x is None else x


def _items(x):
    return (x or {}).items() if isinstance(x, dict) or x is None else [(v.get("id") or v.get("program_id"), v) for v in x]


def aid(a):
    return a.get("assembly_id") or a.get("id")


def fuel_t(a):
    return sum(float(a.get(f"fuel_{c}_t") or 0.0) for c in ("lox", "lch4", "lh2"))


def qualification_key(rocket, azimuth, port):
    return f"{rocket}@{port}/{azimuth}:{hashlib.sha256(ASCENT_SRC.encode()).hexdigest()[:16]}"


def descent_program(spec, known):
    """(name, source) of the program that lands this mission."""
    if not bodies.micro(spec, known):
        return DESCENT, DESCENT_SRC
    return (MICRO, MICRO_SRC) if fuel.ship_of(spec) is fuel.CHEMICAL else (GENTLE, GENTLE_SRC)


# ------------------------------------------------------------------ setup
def setup_batch(v: View):
    """Everything the company needs registered once. Free, and safe to repeat after a reset."""
    acts = [{"kind": "register_blueprint", "name": n, "frame": s.get("frame", "frame_orbital"), "modules": s["modules"]}
            for n, s in D.STATIONS.items() if n not in v.blueprints]
    if D.HEAVY not in v.blueprints:
        acts.append(D.HEAVY_SPEC)
    if ASCENT not in v.flight_sw:
        acts.append({"kind": "upload_flight_software", "name": ASCENT, "phase": "ascent", "source": ASCENT_SRC})
    if REENTRY not in v.flight_sw:
        acts.append({"kind": "upload_flight_software", "name": REENTRY, "phase": "atmospheric_reentry", "source": REENTRY_SRC})
    if DESCENT not in v.flight_sw:
        acts.append({"kind": "upload_flight_software", "name": DESCENT, "phase": "powered_descent", "source": DESCENT_SRC})
    if MICRO not in v.flight_sw and bodies.lands_softly(v.cfg, v.nodes):
        acts.append({"kind": "upload_flight_software", "name": MICRO, "phase": "powered_descent", "source": MICRO_SRC})
    if GENTLE not in v.flight_sw and any(descent_program(s, v.nodes)[0] == GENTLE for s in v.cfg.get("expeditions") or []):
        acts.append({"kind": "upload_flight_software", "name": GENTLE, "phase": "powered_descent", "source": GENTLE_SRC})
    if CARRIER not in v.site_sw:
        if len(v.site_sw) >= SITE_SLOTS:         # all slots taken: an old controller of ours that no craft runs makes room
            bound = {a.get("site_autonomy_program_id") for a in v.assemblies}
            acts += [{"kind": "delete_site_autonomy", "program_id": v.site_sw[n]["id"]} for n in OLD_SITE_SW
                     if v.assemblies and n in v.site_sw and not {n, v.site_sw[n]["id"]} & bound][:1]
        acts.append({"kind": "upload_site_autonomy", "name": CARRIER, "source": CARRIER_SRC})
    if KEEPER not in v.site_sw:
        acts.append({"kind": "upload_site_autonomy", "name": KEEPER, "source": KEEPER_SRC})
    return acts


# ------------------------------------------------------------------ flights
def full(ledger, node):
    """All places for lifts to this node are taken. Every pad has its own tanks, so tankers for two ships at two nodes can stand side by side; six
    tankers for one node in a cloud must not take the places of the other one (tick 164,411)."""
    return sum(not f["launched"] and not f.get("blocked") and f.get("dest") == node for f in lifts(ledger)) >= SLOTS


class FlightPlanner:
    name = "flight"

    def __init__(self, ledger, dispatcher, log, qualify):
        self.l, self.d, self.log, self.qualify, self.claimed = ledger, dispatcher, log, qualify, {}
        self.buying = {}                       # tonnes bought for each pad in this round
        self.queue = None                      # orders of this round that go out in one tick
        self.leaving = None                    # launches of this round: together too, before the others
        self.between = lambda: None            # what the service does between the steps of two lifts

    def active(self):
        return self.l.get("flight")

    def flights(self):
        return lifts(self.l)

    def room(self):
        """May another lift be started while these are under way? Only while a ship waits for its window, or while debris or weather holds one on the pad."""
        waits = any(not e.get("done") and not e.get("sent") for e in self.l.get("expeditions") or [])
        if any("supply" not in f for f in self.flights()):      # written by the version before this one: it does not say whose fuel it brings, so it flies alone
            return False
        waits = waits or any(f.get("held") and not f["launched"] for f in self.flights())       # one that stands there keeps no mission from its window
        return waits and sum(not f["launched"] and not f.get("blocked") for f in self.flights()) < 2 * SLOTS      # each of our two pads has its own places, see full()

    def _put(self, f, drop=False):
        """The oldest lift stays under "flight", where the page, the backups and earlier versions of this code look for it."""
        rows = self.flights()
        rows = [f if x["name"] == f["name"] else x for x in rows] if any(x["name"] == f["name"] for x in rows) else rows + [f]
        rows = [x for x in rows if not (drop and x["name"] == f["name"])]
        with self.l.db:                         # both or neither: a lift in neither list would be bought again
            for k, x in (("flight", rows[0] if rows else None), ("lifts", rows[1:])):
                self.l.db.execute("INSERT INTO kv VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(x)))

    def approve(self, v, plan):
        n = self.l.get("next_flight", 1)
        name = f"f{n}"
        letters = "abcdefghij"
        kits = [{"label": (plan.get("labels") or {}).get(bp) or f"{D.STATIONS[bp]['prefix']}-{n}{letters[i]}", "bp": bp} for i, bp in enumerate(plan["kits"])]
        starter = next((a for a in v.assemblies if (a.get("label") or "").startswith("Starter")), None)
        rocket = aid(starter) if plan["rocket"] == D.STARTER_BP and plan.get("own_starter") and starter else f"lift-{n}"
        f = {"n": n, "name": name, "rocket_bp": plan["rocket"], "rocket": rocket, "kits": kits, "cargo": plan["cargo"],
             "dest": plan["dest"], "port": plan["port"], "azimuth": plan["azimuth"], "tries": {}, "approved_tick": v.tick, "launched": False,
             "home": bool(plan.get("home")), "expedition": plan.get("expedition"), "stowed": plan.get("stowed") or [], "supply": bool(plan.get("repair_supply"))}
        to = plan.get("tanker_for") or (plan.get("rider") or {}).get("id")
        if to:                                              # counted as on its way until it is seen in orbit, so that nothing is sent twice
            f["feeds"] = {"id": to, "cargo": plan["cargo"] if plan.get("tanker_for") else plan["rider"]["cargo"]}
        self.l.commit(name, plan["cost"], plan["reason"], v.tick)
        self.l.set("next_flight", n + 1)
        self._put(f)
        self.l.note(v.tick, "growth", "approved", plan["reason"])
        self.log("flight_approved", flight=name, kits=[k["bp"] for k in kits], cost=round(plan["cost"]), reason=plan["reason"])

    def _held(self, v, f):
        if not f.get("held"):
            f["held"] = v.tick
            self._put(f)

    def _hold(self, v, f, why):
        self._held(v, f)
        if self.l.note(v.tick, self.name, "hold", f"{f['name']}: {why}"):
            self.log("flight_hold", flight=f["name"], reason=why)

    def _send(self, v, f, step, actions, reason, cost=0.0, verified=None, then=lambda r: None):
        """`then` is told the result, at once or when the orders of this round have gone out."""
        t = f["tries"].get(step, 0)
        if t >= MAX_TRIES:
            if self.l.note(v.tick, self.name, "stuck", f"{f['name']} {step} failed {t} times"):
                self.log("flight_stuck", flight=f["name"], step=step)
            return None
        order = dict(key=f"{f['name']}@{f['approved_tick']}-{step}-{t}", planner=self.name, actions=actions, reason=reason, cost=cost,
                     commitment=f["name"], cash=v.cash, tick=v.tick, depends_verified=verified)
        def after(r):
            self._sent(v, f, step, t, cost, r)
            then(r)
            return r

        row = self.queue if step in SIDE else self.leaving if step == "launch" and not self._for_hydrogen(v, f) else None
        if row is not None:
            row.append((order, after))
            return None
        return after(self.d.send(**order))

    def _sent(self, v, f, step, t, cost, r):
        if r.state == "failed" or r.reason == "already settled":
            # Settled, yet the world still calls for this step: the next attempt is a new order with its own key.
            f["tries"][step] = t + 1
            self._put(f)
        if r.state == "done" and r.reason != "already settled":
            v.cash -= cost                  # what the next lift may count on in this round
        return r

    def step(self, v: View):
        """Do at most one thing for every lift, judged only from what the world shows."""
        self.claimed, self.buying = {}, {}
        self._round(v, self.flights())

    def _round(self, v, flights):
        """One step for each of these lifts. What does not leave the ground goes out in one tick: one at a time, four tankers took 80 ticks each and one alone 18."""
        self.queue, self.leaving = [], []
        try:
            for f in flights:
                self._one(v, f)
                self.between()                  # a launch takes its tick alone
        finally:
            queue, self.queue, leaving, self.leaving = self.queue, None, self.leaving, None
        while leaving:                          # each was let go by its own look at the weather and the debris
            most = max(1, min(MOST_LAUNCHES, self.l.get("lift:most") or MOST_LAUNCHES))
            group, leaving = leaving[:most], leaving[most:]
            results = send_all(self.d, [o for o, _ in group])
            for (_, after), r in zip(group, results):
                after(r)
            good = sum(r.ok for r in results)
            if 0 < good < len(group) and any(r.state == "failed" and "WEATHER" not in " ".join(r.summaries()) for r in results):
                self.l.set("lift:most", good)   # the server takes fewer in a tick than it says
                self.log("launches_apart", most=good, answers=[" ".join(r.summaries())[:200] for r in results if not r.ok])
            self.between()
        for (_, after), r in zip(queue, send_all(self.d, [o for o, _ in queue])):
            after(r)
        if queue:
            self.between()

    def start(self, v, known):
        """The first step of the lifts approved in this round, after those of the older ones."""
        new = [f for f in self.flights() if f["name"] not in known]
        if new:
            self._round(v, new)

    def _claim(self, port, goods):
        """What an older lift is to take from the pad's store is not there for a younger one."""
        box = self.claimed.setdefault(port, {})
        for c, q in goods.items():
            box[c] = box.get(c, 0.0) + q

    def _for_hydrogen(self, v, f):
        """Does this lift serve a ship that burns hydrogen, or go to the depot where one waits? Hydrogen boils away: brought sooner it was gone before the window, and the
        tankers of the mission were used up (measured_world, 160,144); what any lift there has left is pumped into that ship too. Such lifts keep the pace their plans count on."""
        burns = {s["name"]: s.get("from", "?") for s in v.cfg.get("expeditions") or [] if fuel.ship_of(s).burns == "lh2"}
        waits = {burns.get(e["name"]) for e in self.l.get("expeditions") or [] if not (e.get("sent") or e.get("lost") or e.get("done"))}
        return "lh2" in f["cargo"] or f.get("expedition") in burns or f["dest"] in waits

    def _fuelled(self, v, f):
        """(orders, cost) that buy the propellant and the cargo of a rocket built a moment before in the same order, fill it and load its guidance; None if the pad has no
        room. The server works through an order in sequence, so the tanks of the pad are empty again before the next rocket is filled, and only the cargo stays. In four
        rounds of about seven ticks one pad got two tankers away per round, whatever the server allows."""
        home, need = f["port"], {c: D.ROCKETS[f["rocket_bp"]][c] for c in ("lox", "lch4", "lh2")}
        want = {c: q * 1.0005 + 0.05 for c, q in need.items()}
        for c, q in f["cargo"].items():
            want[c] = want.get(c, 0.0) + q
        theirs = {c: q - f["cargo"].get(c, 0.0) for c, q in (self.claimed.get(home) or {}).items()}         # its own cargo was claimed a moment ago
        short = {c: q - max(0.0, v.stock(home, c) - theirs.get(c, 0.0)) for c, q in want.items()}
        short = {c: q for c, q in short.items() if q > 0.005}
        if sum((v.inventories.get(home) or {}).values()) + self.buying.get(home, 0.0) + sum(short.values()) > PAD_T:
            return None
        self._claim(home, {c: q for c, q in want.items() if c not in f["cargo"]})       # the cargo is claimed already
        self._claim(home, {c: want[c] - f["cargo"][c] for c in f["cargo"]})
        self.buying[home] = self.buying.get(home, 0.0) + max(0.0, sum(short.values()) - sum(need.values()))
        acts = self._purchases(home, short)
        acts.append({"kind": "refuel_assembly", "assembly_id": f["rocket"], **{f"{c}_tonnes": round(q, 3) for c, q in need.items()}})
        acts.append({"kind": "bind_flight_software", "assembly_id": f["rocket"], "phase": "ascent", "program_id": ASCENT})
        return acts, sum(D.buy_cost(c, q, v.fuel_mult(home) if c in need else v.mfg(home)) for c, q in short.items())

    @staticmethod
    def _purchases(home, short):
        acts = []
        for c, q in short.items():
            while q > 1e-6:
                lot = min(q, 495.0)
                acts.append({"kind": "spot_trade", "node_id": home, "commodity": c, "delta_tonnes": round(lot + 0.0005, 3)})
                q -= lot
        return acts

    def _one(self, v, f):
        if "port" not in f:                 # a record written before flights could leave from more than one site
            f["port"] = next((h["port"] for h in v.cfg["hubs"] if h["node"] == f["dest"]), v.home)
            self._put(f)
        home, dest = f["port"], f["dest"]
        rocket = v.asm(f["rocket"])
        kits = {k["label"]: v.kit(k["label"]) for k in f["kits"]}
        up = {k["label"]: v.asm(k["label"]) for k in f["kits"]}
        missing = [k for k in f["kits"] if not kits[k["label"]] and not up[k["label"]]]

        # The world outranks the ledger: a restored backup may predate the launch.
        off_earth = rocket is not None and (rocket.get("in_transit") or not str(rocket.get("node_id")).startswith("earth"))
        if not f["launched"] and (off_earth or any(up.values())):
            f["launched"] = True
            self._put(f)
        on_pad = f["launched"] and rocket is not None and not off_earth and fuel_t(rocket) > 100.0
        if not on_pad and f.pop("on_pad", None) is not None:
            self._put(f)
        elif on_pad and v.tick - f.setdefault("on_pad", v.tick) > 6:      # reported launched, yet it stands there with full tanks
            f.pop("on_pad")
            f["launched"], f["tries"]["launch"] = False, f["tries"].get("launch", 0) + 1
            self.log("launch_disproved", flight=f["name"])
            self._put(f)
        elif on_pad:
            self._put(f)
        if not f["launched"]:
            # 1. hardware on the pad
            if missing or rocket is None:
                self._claim(home, f["cargo"])
                acts = [{"kind": "build_assembly", "blueprint_id": k["bp"], "node_id": home, "packed": True, "label": k["label"],
                         "insured": bool(v.cfg["insure_kits"])} for k in missing]
                cost = sum(D.STATIONS[k["bp"]]["list_usd"] for k in missing) * v.mfg(home) * (1.08 if v.cfg["insure_kits"] else 1.0)
                if rocket is None:
                    acts.append({"kind": "build_assembly", "blueprint_id": f["rocket_bp"], "node_id": home, "label": f["rocket"]})
                    cost += rocket_cost(v, f["rocket_bp"], home)
                slow = rocket is not None or self._for_hydrogen(v, f) or f["tries"].get("prepare") or self.l.get("lift:apart")
                ready = None if slow else self._fuelled(v, f)
                if ready:
                    def done(r):
                        if r.ok:
                            f["prepared"] = True
                            self._put(f)
                        said = [x.get("ok") for x in r.receipts]
                        if r.state == "failed" and len(said) == len(order) and not said[-2] and all(said[:-2]):
                            self.l.set("lift:apart", f["name"])     # built and bought, yet not fuelled: step by step from now on
                            self.log("lift_apart", flight=f["name"], answer=r.summaries()[-2][:200])
                    order = acts + ready[0]
                    return self._send(v, f, "prepare", order, f"Build, fuel and guide the rocket for {f['name']}{f' and build {len(missing)} station kits' if missing else ''}", cost * 1.01 + ready[1], then=done)
                return self._send(v, f, "build", acts, f"Build {f'{len(missing)} station kits and ' if missing else ''}the rocket for {f['name']}", cost * 1.01)
            # 2. propellant and cargo at the pad
            need = {c: D.ROCKETS[f["rocket_bp"]][c] for c in ("lox", "lch4", "lh2")}
            room = D.ROCKETS[f["rocket_bp"]]["payload"] - sum(D.STATIONS[k["bp"]]["mass"] for k in f["kits"])
            wanted = spare_cargo(v, dest, room)
            if f["kits"] and wanted.get("avionics", 0) > f["cargo"].get("avionics", 0) + 0.2:     # needs changed while it stood on the pad
                f["cargo"] = wanted
                self._put(f)
            if f.get("home") and f["tries"].get("supply", 0) >= MAX_TRIES and not f.get("swapped"):
                # The port does not sell this cargo. Repair parts are always wanted, and the way home still gets tested.
                f.update(cargo={"structural_parts": round(room - 0.5, 2)}, swapped=True)
                self._put(f)
                self.log("cargo_swapped", flight=f["name"], cargo=f["cargo"])
            loaded = fuel_t(rocket) >= 0.985 * sum(need.values())
            want = {} if loaded else {c: q * 1.0005 + 0.05 for c, q in need.items()}
            for c, q in f["cargo"].items():         # a tanker carries what it also burns
                want[c] = want.get(c, 0.0) + q
            theirs = dict(self.claimed.get(home) or {})
            self._claim(home, want)
            short = {c: q - max(0.0, v.stock(home, c) - theirs.get(c, 0.0)) for c, q in want.items()}
            short = {c: q for c, q in short.items() if q > 0.005}
            if short and sum((v.inventories.get(home) or {}).values()) + self.buying.get(home, 0.0) + sum(short.values()) > PAD_T and (self.buying.get(home) or theirs):
                return None                         # the pad is full of what other rockets take in a moment
            if short:
                self.buying[home] = self.buying.get(home, 0.0) + sum(short.values())
                acts = self._purchases(home, short)
                cost = sum(D.buy_cost(c, q, v.fuel_mult(home) if c in need else v.mfg(home)) for c, q in short.items())
                return self._send(v, f, "restock" if f.get("swapped") else "supply", acts, f"Buy propellant and cargo for {f['name']}", cost)
            # 3. tanks full, software bound
            bound = "ascent" in (rocket.get("flight_programs") or {})
            if not loaded or not bound:
                acts = []
                if not loaded:
                    acts.append({"kind": "refuel_assembly", "assembly_id": aid(rocket), "lox_tonnes": round(need["lox"], 3),
                                 "lch4_tonnes": round(need["lch4"], 3), "lh2_tonnes": round(need["lh2"], 3)})
                if not bound:
                    acts.append({"kind": "bind_flight_software", "assembly_id": aid(rocket), "phase": "ascent", "program_id": ASCENT})
                return self._send(v, f, "ready", acts, f"Fuel {f['name']} and load its guidance")
            # 4. go or hold
            if not self.qualify(v, f["rocket_bp"], f["azimuth"], home):
                self._hold(v, f, "guidance not qualified on this rocket and heading")
                return None
            debris, risk = v.debris(dest)
            gate = bridge.launch_decision(cash_after=int(v.cash), debris_kg=debris, risk_permille=min(risk, 1000),
                                          repair_on_site=bool(v.at(dest, D.YARD)), units_in_orbit=0, trial_passed=True)
            if bool(f.get("blocked")) != (gate["reason"] in ("debris", "risk") and not gate["allow"]):          # before the weather: a lift held by both must not keep its place
                f["blocked"] = not f.get("blocked")
                self._put(f)
            if v.weather(home) != "clear":
                self._hold(v, f, f"weather {v.weather(home)}")
                return None
            if not gate["allow"]:
                self._held(v, f)
                if self.l.note(v.tick, self.name, "hold", f"{f['name']}: {gate['reason']}"):
                    self.log("launch_hold", flight=f["name"], reason=gate["reason"], debris_kg=debris, risk=risk)
                return None
            def gone(r):
                if r.ok:
                    f["launched"] = True
                    self._put(f)
                    if f.get("prepared"):
                        self.l.set("lift:fast", (self.l.get("lift:fast") or 0) + 1)
                    self.log("launched", flight=f["name"], result=r.summaries()[:1])
            return self._send(v, f, "launch", [{"kind": "launch_transit", "assembly_id": aid(rocket), "destination_node": dest,
                                             "launch_azimuth_deg": f["azimuth"], "kits": [kit_id(k) for k in kits.values()],
                                             **({"cargo": f["cargo"]} if f["cargo"] else {})}],
                           f"Launch {f['name']} to {dest}", verified=True, then=gone)

        # 5. in flight
        if rocket is not None and (rocket.get("in_transit") or not off_earth):
            return None
        if rocket is not None and "in" not in f:
            f["in"] = v.tick
            depot.arrived(v, self.l, f)
            if f.get("feeds") and not f.get("supply"):
                self.l.set("tanker_ticks", (self.l.get("tanker_ticks") or [])[-2:] + [v.tick - f["approved_tick"]])
            self._put(f)
        own = next((s["vessel"] for s in v.cfg.get("expeditions") or [] if s["name"] == f.get("expedition") and s.get("vessel")), None)
        if own and rocket is not None:                      # the kit waits for a ship our yard builds there; the stage that brought it is spent
            e = {"id": f["name"], "name": f["expedition"], "rocket": own["label"], "label": own["label"], "kits": f.get("stowed", []) + [k["label"] for k in f["kits"]], "since": v.tick, "tries": {}}
            self.l.set("expeditions", [x for x in self.l.get("expeditions") or [] if x["id"] != f["name"]] + [e])
            f.update(expedition=None, kits=[], drained=True)
            self._put(f)
        if f.get("expedition") and rocket is not None:      # the ship and its kit go on from here; ExpeditionPlanner takes over
            if not v.in_contact(dest):
                return None
            carrier = (v.site_sw.get(CARRIER) or {}).get("id")
            acts = [{"kind": "bind_site_autonomy", "assembly_id": aid(rocket), "program_id": CARRIER}] if rocket.get("site_autonomy_program_id") != carrier else []
            if "powered_descent" not in (rocket.get("flight_programs") or {}):
                spec = next((s for s in v.cfg.get("expeditions") or [] if s["name"] == f["expedition"]), None)
                acts.append({"kind": "bind_flight_software", "assembly_id": aid(rocket), "phase": "powered_descent",
                             "program_id": MICRO if spec and bodies.micro(spec, v.nodes) else DESCENT})
            if f["tries"].get("park", 0) < MAX_TRIES and acts:
                return self._send(v, f, "park", acts, f"Prepare {f['name']} for the way on")
            e = {"id": f["name"], "name": f["expedition"], "rocket": aid(rocket), "label": f["rocket"], "kits": f.get("stowed", []) + [k["label"] for k in f["kits"]], "since": v.tick, "tries": {}}
            self.l.set("expeditions", [x for x in self.l.get("expeditions") or [] if x["id"] != f["name"]] + [e])
            return self._finish(v, f, [])
        waiting = [k for k in f["kits"] if kits[k["label"]] is not None]
        if waiting:
            if not v.in_contact(dest):
                return None
            acts = []
            for k in waiting:
                acts += [{"kind": "deploy_kit", "kit_id": kit_id(kits[k["label"]]), "label": k["label"]},
                         {"kind": "bind_site_autonomy", "assembly_id": k["label"], "program_id": KEEPER}]
            return self._send(v, f, "deploy", acts, f"Deploy {len(waiting)} stations of {f['name']}")
        lost = [k["label"] for k in f["kits"] if up[k["label"]] is None]
        if lost:        # neither stowed nor deployed: give a late report 30 ticks before writing them off
            f.setdefault("lost_since", v.tick)
            self._put(f)
        confirmed = not lost or v.tick - f["lost_since"] > 30
        # 6a. a stage with a heat shield waits in orbit for its return cargo; HomePlanner takes it from here
        if rocket is not None and f.get("home") and confirmed:
            if not v.in_contact(dest):
                return None
            if "atmospheric_reentry" not in (rocket.get("flight_programs") or {}):
                r = self._send(v, f, "park", [{"kind": "bind_site_autonomy", "assembly_id": aid(rocket), "program_id": CARRIER},
                                              {"kind": "bind_flight_software", "assembly_id": aid(rocket), "phase": "atmospheric_reentry", "program_id": REENTRY}],
                               f"Prepare {f['name']} to wait in orbit and fly home")
                if r is None:           # it cannot be prepared: treat it as any other spent stage
                    f["home"] = False
                    self._put(f)
                return r
            homes = self.l.get("homes") or []
            if f["name"] not in [h["name"] for h in homes]:
                self.l.set("homes", homes + [{"name": f["name"], "rocket": aid(rocket), "label": f["rocket"], "node": dest, "port": f["port"],
                                              "since": v.tick, "tries": {}, "sold": False}])
            rocket = None
        # 6. the spent stage goes last, and only once every kit is seen deployed
        if rocket is not None:
            if not v.in_contact(dest):
                return None
            gift = {} if f.get("drained") else depot.leftover(v, self.l, dest, rocket, (f.get("feeds") or {}).get("id"))
            if gift:                    # scrapping throws away what is left in its tanks
                f["drained"] = True
                self._put(f)
                return self._send(v, f, "drain", [gift], f"Pump what {f['name']} has left into the waiting ship")
            return self._send(v, f, "scrap", [{"kind": "scrap_assembly", "assembly_id": aid(rocket)}],
                              f"Scrap the spent stage of {f['name']} so it cannot become debris", verified=confirmed)
        if v.at(dest) and not self.l.get("first_unit", {}).get(dest):
            first = self.l.get("first_unit", {})
            first[dest] = v.tick
            self.l.set("first_unit", first)
        return self._finish(v, f, lost)

    def _finish(self, v, f, lost):
        self.l.close(f["name"])
        self._put(f, drop=True)
        self.l.set("flights_done", self.l.get("flights_done", 0) + 1)
        self.log("flight_done", flight=f["name"], ticks=v.tick - f["approved_tick"], lost=lost)
        return None


def lifts(ledger):
    """Every lift that is not finished, oldest first."""
    first = ledger.get("flight")
    return ([first] if first else []) + (ledger.get("lifts") or [])


def spare_cargo(v, node, room):
    """Fill spare lift with what repairs run short of, most critical first."""
    cargo, room = {}, room - 0.05
    for com, target in (("avionics", v.cfg["avionics_target_t"]), ("silicon", v.cfg["silicon_target_t"]), ("structural_parts", 8.0)):
        want = min(target - v.stock(node, com), room)
        if want > 0.2:
            cargo[com] = round(want, 2)
            room -= want
    return cargo


def expedition_kits(e):
    return e["kits"] if "kits" in e else [e["kit"]]     # the first scout names a single kit; a cargo ship has none


def kit_id(k):
    return k.get("kit_id") or k.get("id") or k.get("label")


def rocket_cost(v, bp, port):
    b = next((b for b in v.blueprints.values() if b.get("id") == bp or b.get("name") == bp), None)
    return float((b or {}).get("import_cost") or 420_000.0) * v.mfg(port)


# ------------------------------------------------------------------ maintenance
IDLE_RECIPE = "zero_g_biopharma"    # needs refined_rare, which no depot holds


PARTS_PER_UNIT = {D.HUB_COMPUTE: 9.9, D.HUB_POWER: 6.2, D.YARD: 11.0, D.BANK: 8.3}      # tonnes of structural parts in one unit


def closing_round(v, node, worn, parts, room):
    """The optional repair round before a scoring date. The score follows health, and stations otherwise stand anywhere above
    `repair_below`. Off unless the config holds `closing_repair`: {"from_tick", "until_tick", "below", "keep_parts_t"}.

    worn: healthy stations the ordinary repairs leave alone. parts: what those repairs leave in stock. room: how many more
    repairs fit in this tick. A repaired station stands above `below`, so it is not picked again."""
    c = v.cfg.get("closing_repair")
    if not c or not c["from_tick"] <= v.tick < c["until_tick"] or node not in {h["node"] for h in v.cfg["hubs"]}:
        return []
    out = []
    for a in sorted(worn, key=lambda a: a["health"]):
        if len(out) >= room or a["health"] >= c["below"]:
            break
        # a repair takes half of the unit's own parts per unit of health; 10% on top for rounding
        need = 0.55 * PARTS_PER_UNIT[D.kind_of(a["label"])] * int(a.get("unit_count") or 1) * (1 - a["health"])
        if parts - need >= c["keep_parts_t"]:
            out.append(a)
            parts -= need
    return out


class MaintenancePlanner:
    name = "maintenance"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def plan(self, v: View, flying: dict | None):
        """Return (node, actions, reason) batches, safety first."""
        out, flight_labels = [], set()
        for f in [flying] * bool(flying) + (self.l.get("lifts") or []):
            flight_labels |= {f["rocket"]} | {k["label"] for k in f["kits"]}
        flight_labels |= {h[k] for h in self.l.get("homes") or [] for k in ("rocket", "label")}
        flight_labels |= {x for e in self.l.get("expeditions") or [] for x in [e["rocket"], e["label"], *expedition_kits(e)]}
        nodes = {a["node_id"] for a in v.assemblies if not str(a.get("node_id")).startswith("earth") and not a.get("in_transit")}
        nodes |= {k.get("node_id") for k in v.kits if k.get("node_id") and not str(k.get("node_id")).startswith("earth")}
        keeper = (v.site_sw.get(KEEPER) or {}).get("id")
        for node in sorted(n for n in nodes if n):
            if not v.in_contact(node):
                continue
            here = [a for a in v.assemblies if a.get("node_id") == node and not a.get("in_transit")]
            debris, _ = v.debris(node)
            prev, clear = self._history(node, debris, v.tick)
            sheltered = self.l.get(f"sheltered:{node}", False)
            retire, pack, bind, repair, worn = [], [], [], [], []
            parts, avionics = v.stock(node, "structural_parts"), v.stock(node, "avionics")
            yard = [a for a in here if D.kind_of(a.get("label")) == D.YARD and (a.get("health") or 0) > 0.05]
            stays = {aid(a) for a in yard[:1]} if self._ship_waits(v, node) else set()          # a ship with full tanks cannot be packed: the yard that mends it stays out
            for a in here:
                label = a.get("label") or ""
                if a.get("health") is None:      # out of contact: unknown is not zero
                    continue
                health = float(a["health"])
                if label in flight_labels or aid(a) in flight_labels:
                    continue
                if D.is_rocket(label):
                    retire.append(a)
                    continue
                if D.kind_of(label) is None:
                    continue
                temp = (a.get("hardware") or {}).get("bus_temp_k") or 290.0
                r = bridge.retire_decision(health_permille=int(1000 * health), temp_k=int(temp), can_pack=False)
                if r["reason"] in ("engine_error", "invalid_input"):
                    raise RuntimeError(f"rules engine: {r['reason']}")
                if r["action"] == "scrap":
                    retire.append(a)
                    continue
                s = bridge.shelter_decision(health_permille=int(1000 * health), debris_kg=debris, debris_prev_kg=prev,
                                            packed=False, clear_ticks=clear)
                if s["action"] == "pack" and aid(a) not in stays:
                    pack.append(a)
                    continue
                if keeper and a.get("site_autonomy_program_id") != keeper:
                    bind.append(a)
                recipe = (self.l.get("yard_recipe") or {}).get(node, "fabricate_parts")
                rest = D.kind_of(label) == D.YARD and depot.yard_waits(v, self.l, node)
                if rest:                    # the server accepts "enabled: false" and ignores it, so give the yard work it has no input for
                    recipe = IDLE_RECIPE
                if D.kind_of(label) == D.YARD and (a.get("policy") or {}).get("recipe") != recipe:
                    what = "nothing while a ship waits for its silicon" if rest else "repair parts from scrap metal" if recipe == "fabricate_parts" else recipe
                    out.append((node, [{"kind": "set_policy", "assembly_id": aid(a), "recipe": recipe, "enabled": True,
                                        "duty_cycle": 1.0}], f"Set the yard to make {what}"))
                if health < v.cfg["repair_below"] and yard and parts >= 1.1:
                    if health >= 0.66:
                        repair.append(a)
                        parts -= 1.1
                    elif avionics >= 0.32:
                        repair.append(a)
                        parts, avionics = parts - 1.1, avionics - 0.32
                elif health >= v.cfg["repair_below"] and yard and D.kind_of(label) in PARTS_PER_UNIT:
                    worn.append(a)
            closing = closing_round(v, node, worn, parts, 40 - len(repair[:40]))
            if retire:
                out.append((node, [{"kind": "scrap_assembly", "assembly_id": aid(a)} for a in retire],
                            f"Scrap {len(retire)} worn or spent craft before they become debris"))
            if pack:
                out.append((node, [{"kind": "repack_assembly", "assembly_id": aid(a)} for a in pack],
                            f"Pack {len(pack)} stations into kits: {debris/1000:.1f} t of debris"))
                self.l.set(f"sheltered:{node}", True)
            if repair:
                out.append((node, [{"kind": "repair_assembly", "assembly_id": aid(a)} for a in repair[:40]],
                            f"Repair {len(repair[:40])} stations worn below {v.cfg['repair_below']:.0%}"))
            if closing:
                out.append((node, [{"kind": "repair_assembly", "assembly_id": aid(a)} for a in closing],
                            f"Closing repair round: {len(closing)} stations below {v.cfg['closing_repair']['below']:.0%}"))
            if bind:
                out.append((node, [{"kind": "bind_site_autonomy", "assembly_id": aid(a), "program_id": KEEPER} for a in bind],
                            f"Load the current controller on {len(bind)} stations"))
            # kits left in orbit: sheltered ones wait for clear skies, strays are deployed
            stray = [k for k in v.kits if k.get("node_id") == node and k.get("label") not in flight_labels and D.kind_of(k.get("label"))]
            if stray and not pack:
                s = bridge.shelter_decision(health_permille=1000, debris_kg=debris, debris_prev_kg=prev, packed=True, clear_ticks=clear)
                if s["action"] == "deploy" or not sheltered:
                    acts = []
                    for k in stray:
                        acts += [{"kind": "deploy_kit", "kit_id": kit_id(k), "label": k["label"]},
                                 {"kind": "bind_site_autonomy", "assembly_id": k["label"], "program_id": KEEPER}]
                    out.append((node, acts, f"Deploy {len(stray)} stowed stations"))
                    self.l.set(f"sheltered:{node}", False)
        return out

    def _ship_waits(self, v, node):
        """A ship of ours stands there for its departure."""
        for e in self.l.get("expeditions") or []:
            ship = None if e.get("sent") or e.get("done") else v.asm(e["rocket"]) or v.asm(e["label"])
            if ship is not None and ship.get("node_id") == node and not ship.get("in_transit"):
                return True
        return False

    def _history(self, node, debris, tick):
        """Debris about ten ticks ago, and how long it has been under the clear level."""
        h = self.l.get(f"debris:{node}", {"samples": [], "clear_since": tick})
        if not h["samples"] or h["samples"][-1][0] != tick:
            h["samples"] = [s for s in h["samples"] if tick - s[0] <= 12][-20:] + [[tick, debris]]
        if debris >= bridge.limits()["clear_at_kg"]:
            h["clear_since"] = None
        elif h["clear_since"] is None:
            h["clear_since"] = tick
        self.l.set(f"debris:{node}", h)
        return h["samples"][0][1], 0 if h["clear_since"] is None else tick - h["clear_since"]

    def step(self, v, flying):
        for node, actions, reason in self.plan(v, flying):
            n = self.l.get("maint_n", 0) + 1
            self.l.set("maint_n", n)
            self.d.send(key=f"m{n}-{v.tick}", planner=self.name, actions=actions, reason=f"{node}: {reason}", tick=v.tick)


# ------------------------------------------------------------------ return flights
class HomePlanner:
    """Stages waiting in orbit: load what the yard made, fly home, sell it. Each step is read from the world."""
    name = "return"
    TOF_HOURS = (1.0, 1.5, 3.0, 6.0)        # the server wants a transfer time and does not say which it accepts from low orbit

    def __init__(self, ledger, dispatcher, log, qualify_landing):
        self.l, self.d, self.log, self.qualify = ledger, dispatcher, log, qualify_landing

    def recipe(self, v):
        """Run the product recipe while its ingredients last, repair parts otherwise."""
        p = v.cfg.get("product")
        if not p:
            return
        made = D.PRODUCTS[p["commodity"]]
        have = bool(made["inputs"]) and all(v.stock(p["node"], c) >= q for c, q in made["inputs"].items())
        want = {p["node"]: made["recipe"]} if have else {}
        if want != (self.l.get("yard_recipe") or {}):
            self.l.set("yard_recipe", want)

    def step(self, v):
        self.recipe(v)
        for h in list(self.l.get("homes") or []):
            self._one(v, h)

    def _save(self, h, drop=False):
        self.l.set("homes", [x for x in self.l.get("homes") or [] if x["name"] != h["name"]] + ([] if drop else [h]))

    def _send(self, v, h, step, actions, reason, verified=None):
        t = h["tries"].get(step, 0)
        r = self.d.send(key=f"{h['name']}@{h['since']}-{step}-{t}", planner=self.name, actions=actions, reason=reason, tick=v.tick, depends_verified=verified)
        if r.state == "failed" or r.reason == "already settled":
            h["tries"][step] = t + 1
            self._save(h)
        return r

    def _one(self, v, h):
        p, ship = v.cfg["product"], v.asm(h["rocket"]) or v.asm(h["label"])
        com, made = p["commodity"], D.PRODUCTS[p["commodity"]]
        down = v.stock(h["port"], com)
        if ship is None or str(ship.get("node_id")).startswith("earth"):
            if ship is not None and ship.get("in_transit"):
                return
            if down > 0.01:
                if h["tries"].get("sell", 0) >= 6:
                    if self.l.note(v.tick, self.name, "stuck", f"{h['name']} cannot sell {com}"):
                        self.log("return_stuck", flight=h["name"], step="sell")
                    return
                r = self._send(v, h, "sell", [{"kind": "spot_trade", "node_id": h["port"], "commodity": com, "delta_tonnes": -round(min(down, 499.0) - 0.0005, 3)}],
                               f"Sell {down:.2f} t of {com} brought back by {h['name']}")
                if r.ok and r.reason != "already settled":
                    h["sold"] = True
                    self._save(h)
                    self.log("sold", flight=h["name"], tonnes=round(down, 3), result=r.summaries()[:1])
                return
            if ship is not None:
                if h["tries"].get("clear", 0) < 3:
                    self._send(v, h, "clear", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"Scrap the landed stage of {h['name']}", verified=True)
                    return
            trial = dict(self.l.get("product") or {}, last=h["name"], last_sold=h["sold"])
            self.l.set("product", trial)
            self._save(h, drop=True)
            self.log("return_done", flight=h["name"], sold=h["sold"], ticks=v.tick - h["since"])
            return
        if ship.get("in_transit") or not v.in_contact(h["node"]):
            return
        stock = v.stock(h["node"], com)
        making = bool(made["inputs"]) and all(v.stock(h["node"], c) >= q for c, q in made["inputs"].items())
        waited = v.tick - h["since"]
        load = min(stock, D.ROCKETS[D.RETURN]["payload"], p.get("return_t", 1e9))
        if (making and waited < p["max_wait_ticks"] and load < D.ROCKETS[D.RETURN]["payload"] - 1.0) or (load < 0.2 and waited < p["max_wait_ticks"]):
            return
        why = None
        if load < 0.2:
            why = "nothing was made"
        elif fuel_t(ship) < LANDING_FUEL_T - 3.0 + 0.05 * load:
            why = f"only {fuel_t(ship):.1f} t of fuel left"
        elif h["tries"].get("home", 0) >= len(self.TOF_HOURS):
            why = "the return was refused every time"
        if why:                                 # maintenance scraps a stage nobody is waiting for; the goods stay for the next one
            self.log("return_given_up", flight=h["name"], reason=why)
            self.l.note(v.tick, self.name, "stuck", f"{h['name']}: {why}")
            self._save(h, drop=True)
            return
        if not self.qualify(v, h["port"], load):
            return
        cargo = {com: round(load - 0.0005, 3)}
        r = self._send(v, h, "home", [{"kind": "launch_transit", "assembly_id": aid(ship), "destination_node": h["port"], "cargo": cargo,
                                       "tof_hours": self.TOF_HOURS[h["tries"].get("home", 0)], "entry_fpa_deg": -3.0}],
                       f"Fly {h['name']} home to {h['port']} with {load:.2f} t of {com}", verified=True)
        self.log("homeward", flight=h["name"], state=r.state, result=r.summaries()[:1])


# ------------------------------------------------------------------ growth
def price(sector, extra=0.0):
    """The clearing price falls faster once supply passes 85% of demand."""
    ratio = max(float(sector["tick_world_supply"]) + extra, 0.0) / float(sector["demand_capacity"])
    return float(sector["base_price_usd"]) / (1.0 + 0.65 * ratio + 1.85 * max(0.0, ratio - 0.85) ** 2)


def income(v: View, fleet: dict, dishes, dish_mbps):
    """Expected revenue per tick of a fleet {hub: (compute, power)}, our own effect on price included."""
    contact = 1.0 if dishes >= 2 else v.cfg["single_dish_contact"]
    cap = v.cfg["dish_pflop_per_150mbps"] * dish_mbps / 150.0      # per hub
    pflop, mwh = D.STATIONS[D.HUB_COMPUTE]["pflop"], D.STATIONS[D.HUB_POWER]["mwh"]
    def sold(f):
        return sum(min(c * pflop, cap) * contact for c, _ in f.values()), sum(p * mwh for _, p in f.values())
    now, then = sold(fleet_now(v)), sold(fleet)
    return (then[0] * price(v.macro["orbital_compute"], then[0] - now[0]) + then[1] * price(v.macro["beamed_energy"], then[1] - now[1]))


def fleet_now(v):
    return {h["node"]: (len(v.at(h["node"], D.HUB_COMPUTE)), len(v.at(h["node"], D.HUB_POWER))) for h in v.cfg["hubs"]}


class GrowthPlanner:
    name = "growth"

    def __init__(self, ledger, log):
        self.l, self.log = ledger, log

    def best(self, v: View):
        """The option with the shortest payback over every hub, or the reason to wait."""
        cfg, fleet = v.cfg, fleet_now(v)
        dish = {p: float(d.get("dish_bandwidth_mbps") or 0) for p, d in v.pads.items() if v.pad_ready(p)}
        live = [m for m in dish.values() if m > 0]
        dishes, mbps = len(live), min(live or [0])
        base = income(v, fleet, dishes, mbps)

        starter = next((a for a in v.assemblies if (a.get("label") or "").startswith("Starter")
                        and str(a.get("node_id")).startswith("earth")), None)
        if starter:
            hub = next(h for h in cfg["hubs"] if h["port"] == starter["node_id"])
            cost = kit_cost(v, [D.HUB_COMPUTE], hub["port"]) + D.fuel_cost(D.STARTER_BP, v.fuel_mult(hub["port"]))
            gain = income(v, dict(fleet, **{hub["node"]: (fleet[hub["node"]][0] + 1, fleet[hub["node"]][1])}), dishes, mbps) - base
            return self._flight(hub, D.STARTER_BP, [D.HUB_COMPUTE], {}, cost, gain, "One trial station on the rocket we already own", own_starter=True)

        supply = self._keep(v)              # keeping what we have outranks adding to it
        if supply:
            return supply
        trial = self._product_trial(v)
        if trial:
            return trial
        onward = self._tanker(v) or self._expedition(v)
        if onward:
            return onward
        options, blocked, compute_flights = [], [], []
        total = sum(len(v.at(h["node"])) for h in cfg["hubs"])
        for hub in cfg["hubs"]:
            node, port = hub["node"], hub["port"]
            here = v.at(node) + [k for k in v.kits if k.get("node_id") == node]
            if not v.pad_ready(port):
                blocked.append(f"{node}: pad under construction" if port in v.pads else f"{node}: no launch site yet")
                continue
            first = (self.l.get("first_unit") or {}).get(node)
            health = [a["health"] for a in v.at(node) if a.get("health") is not None]
            # the typical station, not the worst: one worn-out unit says nothing against the orbit
            passed = first is not None and v.tick - first >= cfg["trial_ticks"] and bool(health) and sorted(health)[len(health) // 2] >= 0.5
            yard = bool(v.at(node, D.YARD))
            debris, risk = v.debris(node)
            gate = bridge.launch_decision(cash_after=int(v.cash), debris_kg=debris, risk_permille=min(risk, 1000), repair_on_site=yard,
                                          units_in_orbit=len(here), trial_passed=passed)
            if not gate["allow"]:
                blocked.append(f"{node}: {gate['reason']}")
                continue
            if len(here) >= hub["max_stations"]:
                blocked.append(f"{node}: at its limit of {hub['max_stations']} stations")
                continue
            if total >= 8 and len(here) > cfg["max_share_per_hub"] * total:
                blocked.append(f"{node}: already holds {100 * len(here) // total}% of the fleet")
                continue
            manifests = [[D.HUB_COMPUTE] * 4, [D.HUB_COMPUTE] * 2 + [D.HUB_POWER] * 3, [D.HUB_POWER] * 6]
            if not yard:        # nothing goes to a hub without the means to repair it
                manifests = [[D.YARD, D.HUB_COMPUTE, D.HUB_COMPUTE, D.HUB_POWER], [D.YARD] + [D.HUB_COMPUTE] * 3, [D.YARD] + [D.HUB_POWER] * 5]
                if not here:    # first flight to a hub carries one of each, so wear can be compared
                    manifests = manifests[:1]
            c, p = fleet[node]
            for kits in manifests:
                cargo = spare_cargo(v, node, D.ROCKETS[D.HEAVY]["payload"] - sum(D.STATIONS[k]["mass"] for k in kits))
                cost = (kit_cost(v, kits, port) + rocket_cost(v, D.HEAVY, port) + D.fuel_cost(D.HEAVY, v.fuel_mult(port))
                        + sum(D.buy_cost(x, q, v.mfg(port)) for x, q in cargo.items()))
                gain = income(v, dict(fleet, **{node: (c + kits.count(D.HUB_COMPUTE), p + kits.count(D.HUB_POWER))}), dishes, mbps) - base
                gain -= cfg["upkeep_usd_per_station_tick"] * len(kits)      # each station also eats repair parts, for good
                options.append(("flight", cost, gain, kits, cargo, hub))
                if kits.count(D.HUB_COMPUTE) == len(kits):
                    compute_flights.append((cost, len(kits), node))
        second = cfg["second_port"]
        if second not in v.pads and any(c for c, _ in fleet.values()):
            options.append(("dish", 900_000.0, income(v, fleet, 2, mbps) - base, second, None, None))
        # The smallest dish sets the capacity, so all of the smallest are one step, and wider dishes earn nothing
        # until there are stations to use them: value the step together with the next compute flight.
        low = [p for p, m in dish.items() if 0 < m < 450 and m == mbps]
        if low and not any((self.l.get("dish_tried") or {}).get(p) == dish[p] for p in low):   # bought before and nothing changed
            wider = min([mbps + 150] + [m for m in dish.values() if m > mbps])
            bill = 250_000.0 * len(low)
            options.append(("upgrade", bill, income(v, fleet, dishes, wider) - base, low[0], None, None))
            for cost, n, node in compute_flights:
                gain = income(v, dict(fleet, **{node: (fleet[node][0] + n, fleet[node][1])}), dishes, wider) - base
                options.append(("upgrade", bill + cost, gain - cfg["upkeep_usd_per_station_tick"] * n, low[0], None, None))
        options = [o for o in options if o[2] > 1.0]
        if not any(o[0] == "flight" for o in options) and any("trial" in b or "debris" in b or "construction" in b for b in blocked):
            return {"wait": "; ".join(blocked)}     # a short hold: keep the money for the next flight
        if not options:
            return {"wait": "; ".join(blocked) or "nothing left that adds income"}
        kind, cost, gain, what, cargo, hub = min(options, key=lambda o: o[1] / o[2])
        payback = cost / gain
        if payback > cfg["max_payback_ticks"]:
            return {"wait": f"best option repays in {payback:.0f} ticks"}
        if kind == "flight":
            return self._flight(hub, D.HEAVY, what, cargo, cost, gain, f"{len(what)} modules to {hub['node']} on the heavy rocket")
        if kind == "upgrade":       # one dish at a time; the payback above is for the whole step
            return {"ground": what, "cost": 250_000.0, "payback": payback, "upgrade_from": dish[what],
                    "reason": f"Larger dish at {what}: with the stations it makes room for, +${gain:,.0f} per tick, repays in {payback:.0f} ticks"}
        return {"ground": what, "cost": cost, "payback": payback,
                "reason": f"Second ground station at {what}: +${gain:,.0f} per tick, repays in {payback:.0f} ticks"}

    def beside(self, v):
        """What may be started while other lifts are under way: only what keeps stations and missions supplied, and the next mission."""
        return self._keep(v) or self._tanker(v) or self._expedition(v) or {"wait": "lifts under way"}

    def _keep(self, v):
        """The supply flight that is due, or the tanker it may wait for."""
        supply = self._supply(v)
        tanker = self._tanker(v) if supply and self._can_wait(v, supply) else None
        return tanker if tanker and self._yard_ship(v, tanker["tanker_for"]) else supply

    def _product_trial(self, v):
        """One capped flight that makes, returns and sells a small batch, to measure the trade before scaling it."""
        p = v.cfg.get("product")
        if not p or (self.l.get("product") or {}).get("trial"):
            return None
        hub = next(h for h in v.cfg["hubs"] if h["node"] == p["node"])
        port, made = hub["port"], D.PRODUCTS[p["commodity"]]
        if not v.at(p["node"], D.YARD) or not v.pad_ready(port) or D.RETURN not in v.blueprints:
            return None
        cargo = {c: round(q * p["trial_batches"] + 0.02, 2) for c, q in made["inputs"].items()} or {"structural_parts": D.ROCKETS[D.RETURN]["payload"] - 0.5}
        cost = rocket_cost(v, D.RETURN, port) + D.fuel_cost(D.RETURN, v.fuel_mult(port)) + sum(D.buy_cost(c, q, v.mfg(port)) for c, q in cargo.items())
        if cost > p["trial_cap_usd"]:
            return None
        out = made["output"] * p["trial_batches"] if made["inputs"] else p["return_t"]
        plan = self._flight(hub, D.RETURN, [], cargo, cost, 1.0, "")
        plan.update(home=True, product=p["commodity"],
                    reason=f"Trial: bring {out:.1f} t of {p['commodity']} home from {p['node']} and sell it; ${cost:,.0f} against about ${out * made['usd_per_t']:,.0f}")
        return plan

    def _tanker(self, v):
        """Fuel for an expedition that waits in low orbit with too little. At most MAX_TANKERS each: more means the plan is wrong."""
        for e in self.l.get("expeditions") or []:
            ship, short = v.asm(e["rocket"]), e.get("short")
            if ship is None and e.get("storing") and not e.get("sent"):       # its ship is built when its fuel is there
                ship = {"node_id": e["storing"]}
            if e.get("done") or short is None or ship is None or ship.get("in_transit"):
                continue
            hub = next((h for h in v.cfg["hubs"] if h["node"] == ship.get("node_id")), None)
            if hub is None or not v.pad_ready(hub["port"]) or full(self.l, hub["node"]):
                continue
            shut = depot.gate(v, hub["node"])
            if shut:
                self.l.note(v.tick, self.name, "hold", f"no tanker for {e['name']}: {hub['node']} is shut, {shut}")
                continue
            spec = next((s for s in v.cfg.get("expeditions") or [] if s["name"] == e["name"]), {})
            if spec.get("beside") and depot.before(self.l, spec, "leave"):          # a ship was lost: no more money for this one
                continue
            on_way = depot.coming(self.l, e, v)
            theirs = depot.promised(v, self.l, e, ship["node_id"])
            lack = depot.lacking(spec, lambda c: v.stock(ship["node_id"], c) + on_way.get(c, 0.0) - theirs.get(c, 0.0))
            if not short and (not lack or on_way):              # goods alone get a flight only once nothing else is coming
                continue
            why = orewatch.why_not(v, self.l, spec) if spec else ""
            if why:                                                                 # somebody began to dig there after its kit was bought
                self.l.note(v.tick, self.name, "hold", f"no more fuel for {e['name']}: {why}")
                continue
            if short and not lack and depot.needless(spec, e, ship, short, on_way, v.tick):
                continue
            if depot.sent(self.l, e) >= spec.get("max_tankers", MAX_TANKERS):
                self.l.note(v.tick, self.name, "stuck", f"{e['name']}: still short of fuel after {depot.sent(self.l, e)} tankers")
                continue
            if not e.get("window") or e.get("fuel_tick") != v.tick:
                continue
            cargo = depot.tanker(short, e["window"][1] - v.tick, lack,
                                  {c: float(ship.get(f"fuel_{c}_t") or 0.0) + (e.get("there") or {}).get(c, 0.0) + on_way.get(c, 0.0) for c in fuel.FUELS},
                                  last=spec.get("max_tankers", MAX_TANKERS) - depot.sent(self.l, e) <= 1, ship=fuel.ship_of(spec), took=depot.took(self.l),
                                  by=depot.HURRY if spec.get("depot_first") and fuel_t(ship) < 0.5 else 0)      # built only once all of it is there: with fast tankers the last one came too late for that
            if not cargo:
                continue
            port = hub["port"]
            cost = rocket_cost(v, D.HEAVY, port) + D.fuel_cost(D.HEAVY, v.fuel_mult(port)) + sum(D.buy_cost(c, q, v.fuel_mult(port) if c in fuel.FUELS else v.mfg(port)) for c, q in cargo.items())
            plan = self._flight(hub, D.HEAVY, [], cargo, cost, 1.0, "")
            plan.update(tanker_for=e["id"], reason=f"Tanker for {e['name']}: {', '.join(f'{q:.1f} t {c}' for c, q in (short or lack).items())} missing at {hub['node']}; ${cost:,.0f}")
            if e["name"] in (v.cfg.get("approved_missions") or {}) and not approvals.mission(self.l, plan, v.cfg, v.tick):
                # beyond its own approval. Offered again every round it kept the tankers of the ships behind it, and every new ship, waiting
                self.l.note(v.tick, self.name, "stuck", f"{e['name']}: its approval does not cover one more tanker; {plan['reason']}")
                continue
            return plan
        return None

    def _expedition(self, v):
        """The next survey or landing that has not left yet. Each leaves once."""
        gone = {e["name"] for e in self.l.get("expeditions") or []} | {f["expedition"] for f in lifts(self.l) if f.get("expedition")}
        no = answer.held(self.l, (v.cfg.get("mandate") or {}).get("since_tick", 0))
        if no:
            self.l.note(v.tick, self.name, "hold", f"no new mission: {no}")
            return None
        for spec in v.cfg.get("expeditions") or []:
            hub = next(h for h in v.cfg["hubs"] if h["node"] == spec["from"])
            if spec["name"] in gone or not v.pad_ready(hub["port"]) or v.site_sw.get(CARRIER) is None:
                continue
            ok, why = evidence.ready(spec, v.nodes.get(spec["dest"]))
            if not ok:                                  # before a ship is bought for it
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: {why}")
                continue
            why = depot.before(self.l, spec, "leave") or orewatch.why_not(v, self.l, spec) or depot.wastes(v, spec, spec["from"])
            if not why and v.tick > spec.get("start_by", v.tick):
                why = f"too late: its fuel flights had to begin by tick {spec['start_by']}"
            if why:
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: {why}")
                continue
            shut = depot.gate(v, hub["node"], ship=True)
            if shut:
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: {hub['node']} is shut, {shut}")
                continue
            port, kits, labels = hub["port"], expedition_kits(spec), spec.get("labels") or {}
            stowed = [labels[k] for k in kits if k in labels and (v.kit(labels[k]) or {}).get("node_id") == spec["from"]]     # left by a ship that never went
            kits = [k for k in kits if labels.get(k) not in stowed]
            if any(k not in v.blueprints for k in kits):
                continue
            # the first launch brings what low orbit lacks; the rest of the manifest is loaded from stock there
            up = {c: round(max(0.0, q + spec.get("keep", {}).get(c, 0.0) - v.stock(spec["from"], c)), 2) for c, q in (spec.get("cargo") or {}).items()}
            up = {c: q for c, q in up.items() if q > 0.05}
            if spec.get("vessel") and not (self.l.get("landing_proven") or {}).get(spec["name"]):
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: its ship has not landed on the stand")
                continue
            rare = depot.materials(v, spec)
            if rare and not (self.l.get("trial:materials") or {}).get("sold"):       # a refusal on the pad would hold up every other flight
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: Earth has not been seen to sell {', '.join(rare)}")
                continue
            up.update(rare)
            if sum(D.STATIONS[k]["mass"] for k in kits) + sum(up.values()) > D.ROCKETS[D.HEAVY]["payload"]:
                self.l.note(v.tick, self.name, "stuck", f"{spec['name']} does not fit on one launch")
                continue
            cost = (kit_cost(v, kits, port) + rocket_cost(v, D.HEAVY, port) + D.fuel_cost(D.HEAVY, v.fuel_mult(port))
                    + sum(D.buy_cost(c, q, v.mfg(port)) for c, q in up.items()))
            if cost > spec["cap_usd"]:
                continue
            if spec.get("max_dv_km_s") or routes.solar(spec):        # the ship goes up when a cheap window is close enough
                if not depot.window_near(v, spec, TOFS):
                    continue
                why = depot.calendar(v, self.l, spec)
                if why:
                    self.l.note(v.tick, self.name, "hold", f"{spec['name']}: {why}")
                    continue
                up = rare                               # what else is missing comes with the hydrogen
            plan = self._flight(hub, D.HEAVY, kits, up, cost, 1.0, "")
            plan.update(expedition=spec["name"], labels=spec.get("labels"), stowed=stowed, reason=f"Expedition {spec['name']}: {', '.join(kits)} to {spec['dest']}; ${cost:,.0f}")
            if spec["name"] in (v.cfg.get("approved_missions") or {}) and not approvals.mission(self.l, plan, v.cfg, v.tick):
                # refused every round, methane-56 kept the three ships behind it from ever being offered (tick 165,414)
                self.l.note(v.tick, self.name, "hold", f"{spec['name']}: its approval does not cover it")
                continue
            return plan
        return None

    def _yard_ship(self, v, expedition):
        name = next((e["name"] for e in self.l.get("expeditions") or [] if e["id"] == expedition), None)
        return any(s["name"] == name and s.get("vessel") for s in v.cfg.get("expeditions") or [])

    def _can_wait(self, v, plan):
        """Propellant to dodge debris, for a hub with parts for `tankers_first_parts_ticks`, waits while a ship from our yard is short of fuel:
        its window closes, and without that propellant the stations only use up more parts, about 2.8 t per tick for a hundred of them."""
        most, node = v.cfg.get("tankers_first_parts_ticks"), plan["dest"]
        if not most or not plan.get("dodge") or plan.get("rider"):
            return False
        return v.stock(node, "structural_parts") >= most * v.cfg["parts_per_station_tick"] * len(v.at(node))

    def _supply(self, v, share=True):
        """A cargo flight for the hub that needs one most, sent while there is still time.

        Stations with propellant at hand dodge debris unharmed; without it every pass wears them. Measured over 6,000
        ticks for 100 stations: 12 repairs per 100 ticks with propellant, 220 without. 0.43 t of it saves 2.8 t of parts."""
        cfg, worst = v.cfg, None
        for hub in cfg["hubs"]:
            node = hub["node"]
            fleet = v.at(node)
            if not fleet or not v.at(node, D.YARD) or not v.pad_ready(hub["port"]):
                continue
            if any((f.get("supply") or "feeds" not in f) and f["dest"] == node and not f.get("in", v.tick) < v.tick for f in lifts(self.l)):
                continue                # its cargo is not in the store yet, so the store says nothing
            use = cfg["parts_per_station_tick"] * len(fleet)
            metals, silicon, parts = (v.stock(node, c) for c in ("metals", "silicon", "structural_parts"))
            parts += 1.25 * min(metals / 1.4, silicon / 0.3)            # what the yard can still make
            stranded = [a for a in fleet if a.get("health") is not None and a["health"] < 0.66]
            rider = self._rider(v, hub) if share else None
            left, burn = parts / use, cfg.get("propellant_per_station_tick", 0.0) * len(fleet)
            dodge = (v.stock(node, "lox") + v.stock(node, "lh2")) / burn if burn else math.inf
            repair = len(stranded) >= 2 and v.stock(node, "avionics") < 0.32
            safe = cfg["supply_horizon_ticks"] * (0.7 if burn and dodge > 20 else 1.0)      # hardly any wear while they can dodge
            if left < 60 or repair:
                rank = (0, left)
            elif rider:                 # a ship leaves soon and part of this flight is for it
                rank = (0.5, dodge)
            elif dodge < cfg.get("propellant_horizon_ticks", 45):
                rank = (1, dodge)
            elif left < safe:
                rank = (2, left)
            else:
                continue
            if worst is None or rank < worst[0]:
                worst = (rank, hub, metals, silicon, left, burn, rider)
        if worst is None:
            return None
        rank, hub, metals, silicon, left, burn, rider = worst
        port, room = hub["port"], D.ROCKETS[D.HEAVY]["payload"] - 0.2
        # silicon first: 0.3 t of it turns 1.4 t of scrap (this stage adds 36 t) into 1.25 t of parts
        cargo = {"avionics": max(0.0, round(cfg["avionics_target_t"] * 2 - v.stock(hub["node"], "avionics"), 2)),
                 "silicon": round(min(30.0, max(0.0, (metals + 36.0) * 0.3 / 1.4 - silicon)), 2)}
        why = f"repair parts last {left:.0f} more ticks"
        if rank[0] in (0.5, 1):
            own = rider["cargo"] if rank[0] == 0.5 else {}
            # a tonne of silicon turns scrap into 4.2 t of parts; not while the yard rests for a docked ship
            scrap = 0.0 if own or depot.yard_waits(v, self.l, hub["node"]) or left > 300 else max(0.0, (metals + 36.0) * 0.3 / 1.4 - silicon)
            cargo["silicon"] = own.get("silicon", 0.0) or round(min(12.0, scrap), 2)
            cargo["lh2"] = own.get("lh2", 0.0)
            cargo["lox"] = round(min(room - sum(cargo.values()), 250 * burn + own.get("lox", 0.0)), 2)
            why = f"propellant to dodge debris lasts {rank[1]:.0f} more ticks"
        cargo["structural_parts"] = round(room - sum(cargo.values()), 2)
        cargo = {c: q for c, q in cargo.items() if q > 0.2}
        cost = rocket_cost(v, D.HEAVY, port) + D.fuel_cost(D.HEAVY, v.fuel_mult(port)) + sum(D.buy_cost(c, q, v.fuel_mult(port) if c in fuel.FUELS else v.mfg(port)) for c, q in cargo.items())
        plan = self._flight(hub, D.HEAVY, [], cargo, cost, 1.0, "")
        plan["repair_supply"] = True
        plan["dodge"] = "lox" in cargo
        plan["reason"] = f"Supply flight to {hub['node']}: {why}; ${cost:,.0f}"
        if rank[0] == 0.5:
            tonnes = sum(rider["cargo"].values())
            share = plan["cost"] * tonnes / sum(cargo.values())
            plan["rider"] = {"id": rider["id"], "usd": share, "cargo": rider["cargo"]}
            plan["reason"] += f", of which {tonnes:.1f} t and ${share:,.0f} for {rider['name']}"
            if not approvals.mission(self.l, plan, cfg, v.tick):        # beyond what was approved: the ship waits, the stations get their own flight in time
                self.l.note(v.tick, self.name, "stuck", f"{rider['name']}: its share of a supply flight, ${share:,.0f}, is more than the approval has left")
                return self._supply(v, share=False)
        return plan

    def _rider(self, v, hub):
        """What a docked ship still needs for its window, small enough to share a supply flight."""
        for e, spec in depot.waiting(v, self.l, hub["node"]):
            grant = (v.cfg.get("approved_missions") or {}).get(e["name"]) or mandate.grant(self.l, v.cfg, e["name"], v.tick, "tankers")[0] or {}
            if not grant.get("share_supply") or not e.get("window") or e.get("fuel_tick") != v.tick:
                continue
            wait = e["window"][1] - v.tick
            if e["window"][0] > spec.get("max_dv_km_s", 100.0) or not fuel.MIN_LEAD + fuel.TANKER_LEAD <= wait <= depot.lead(1, depot.took(self.l)) + depot.LAST:
                continue
            need = e.get("reserve") or {}
            cargo = dict(depot.lacking(spec, lambda c: v.stock(hub["node"], c)))
            for c, m in (("lh2", depot.RIDER_LH2), ("lox", depot.LOX_MARGIN)):
                if need.get(c, 0.0) > 0.05:
                    cargo[c] = round(need[c] * m, 2)
            if set(cargo) & {"lh2", "silicon"} and sum(cargo.values()) < fuel.TANKER_LOAD:
                return {"id": e["id"], "name": e["name"], "cargo": cargo}
        return None

    def _flight(self, hub, rocket, kits, cargo, cost, gain, why, own_starter=False):
        payback = cost / max(gain, 1.0)
        return {"rocket": rocket, "kits": kits, "cargo": cargo, "cost": cost * 1.03, "dest": hub["node"], "port": hub["port"],
                "azimuth": hub["azimuth_deg"], "own_starter": own_starter, "payback": payback,
                "reason": f"{why}: ${cost:,.0f} for +${gain:,.0f} per tick, repays in {payback:.0f} ticks"}


def kit_cost(v, kits, port):
    return sum(D.STATIONS[k]["list_usd"] for k in kits) * v.mfg(port) * (1.08 if v.cfg["insure_kits"] else 1.0)
