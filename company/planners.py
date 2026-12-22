"""Planners. Each looks at the same View and proposes; only the dispatcher sends.

  FlightPlanner       carries one approved flight from purchase to deployment
  MaintenancePlanner  repairs, retires, shelters, rebinds, clears spent stages
  GrowthPlanner       picks the next flight or ground station by payback
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from rules import bridge

from . import designs as D

ROOT = Path(__file__).resolve().parent.parent
ASCENT, KEEPER = "ascent_v1", "site_fdir_v4"
ASCENT_SRC = (ROOT / "flight_sw" / f"{ASCENT}.py").read_text()
KEEPER_SRC = (ROOT / "flight_sw" / f"{KEEPER}.py").read_text()
MAX_TRIES = 4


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
        """The stream reports the link every tick; the snapshot may be a few ticks old."""
        live = [a.get("link_tier") for a in self.pulse_assemblies if a.get("node_id") == node and a.get("link_tier")]
        tier = live[0] if live else (self.links.get(node) or {}).get("tier", "high_gain_pass")
        return tier == "high_gain_pass"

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


# ------------------------------------------------------------------ setup
def setup_batch(v: View):
    """Everything the company needs registered once. Free, and safe to repeat after a reset."""
    acts = [{"kind": "register_blueprint", "name": n, "frame": "frame_orbital", "modules": s["modules"]}
            for n, s in D.STATIONS.items() if n not in v.blueprints]
    if D.HEAVY not in v.blueprints:
        acts.append(D.HEAVY_SPEC)
    if ASCENT not in v.flight_sw:
        acts.append({"kind": "upload_flight_software", "name": ASCENT, "phase": "ascent", "source": ASCENT_SRC})
    if KEEPER not in v.site_sw:
        acts.append({"kind": "upload_site_autonomy", "name": KEEPER, "source": KEEPER_SRC})
    return acts


# ------------------------------------------------------------------ flights
class FlightPlanner:
    name = "flight"

    def __init__(self, ledger, dispatcher, log, qualify):
        self.l, self.d, self.log, self.qualify = ledger, dispatcher, log, qualify

    def active(self):
        return self.l.get("flight")

    def approve(self, v, plan):
        n = self.l.get("next_flight", 1)
        name = f"f{n}"
        letters = "abcdefghij"
        kits = [{"label": f"{D.STATIONS[bp]['prefix']}-{n}{letters[i]}", "bp": bp} for i, bp in enumerate(plan["kits"])]
        starter = next((a for a in v.assemblies if (a.get("label") or "").startswith("Starter")), None)
        rocket = aid(starter) if plan["rocket"] == D.STARTER_BP and plan.get("own_starter") and starter else f"lift-{n}"
        f = {"n": n, "name": name, "rocket_bp": plan["rocket"], "rocket": rocket, "kits": kits, "cargo": plan["cargo"],
             "dest": plan["dest"], "port": plan["port"], "azimuth": plan["azimuth"], "tries": {}, "approved_tick": v.tick, "launched": False}
        self.l.commit(name, plan["cost"], plan["reason"], v.tick)
        self.l.set("next_flight", n + 1)
        self.l.set("flight", f)
        self.l.note(v.tick, "growth", "approved", plan["reason"])
        self.log("flight_approved", flight=name, kits=[k["bp"] for k in kits], cost=round(plan["cost"]), reason=plan["reason"])

    def _hold(self, v, f, why):
        if self.l.note(v.tick, self.name, "hold", f"{f['name']}: {why}"):
            self.log("flight_hold", flight=f["name"], reason=why)

    def _send(self, v, f, step, actions, reason, cost=0.0, verified=None):
        t = f["tries"].get(step, 0)
        if t >= MAX_TRIES:
            if self.l.note(v.tick, self.name, "stuck", f"{f['name']} {step} failed {t} times"):
                self.log("flight_stuck", flight=f["name"], step=step)
            return None
        r = self.d.send(key=f"{f['name']}-{step}-{t}", planner=self.name, actions=actions, reason=reason, cost=cost,
                        commitment=f["name"], cash=v.cash, tick=v.tick, depends_verified=verified)
        if r.state == "failed" or r.reason == "already settled":
            # Settled, yet the world still calls for this step: the next attempt is a new order with its own key.
            f["tries"][step] = t + 1
            self.l.set("flight", f)
        return r

    def step(self, v: View):
        """Do at most one thing for the active flight, judged only from what the world shows."""
        f = self.active()
        if not f:
            return None
        if "port" not in f:                 # a record written before flights could leave from more than one site
            f["port"] = next((h["port"] for h in v.cfg["hubs"] if h["node"] == f["dest"]), v.home)
            self.l.set("flight", f)
        home, dest = f["port"], f["dest"]
        rocket = v.asm(f["rocket"])
        kits = {k["label"]: v.kit(k["label"]) for k in f["kits"]}
        up = {k["label"]: v.asm(k["label"]) for k in f["kits"]}
        missing = [k for k in f["kits"] if not kits[k["label"]] and not up[k["label"]]]

        # The world outranks the ledger: a restored backup may predate the launch.
        off_earth = rocket is not None and (rocket.get("in_transit") or not str(rocket.get("node_id")).startswith("earth"))
        if not f["launched"] and (off_earth or any(up.values())):
            f["launched"] = True
            self.l.set("flight", f)
        if not f["launched"]:
            # 1. hardware on the pad
            if missing or rocket is None:
                acts = [{"kind": "build_assembly", "blueprint_id": k["bp"], "node_id": home, "packed": True, "label": k["label"],
                         "insured": bool(v.cfg["insure_kits"])} for k in missing]
                cost = sum(D.STATIONS[k["bp"]]["list_usd"] for k in missing) * v.mfg(home) * (1.08 if v.cfg["insure_kits"] else 1.0)
                if rocket is None:
                    acts.append({"kind": "build_assembly", "blueprint_id": f["rocket_bp"], "node_id": home, "label": f["rocket"]})
                    cost += rocket_cost(v, f["rocket_bp"], home)
                return self._send(v, f, "build", acts, f"Build {len(missing)} station kits and the rocket for {f['name']}", cost * 1.01)
            # 2. propellant and cargo at the pad
            need = {c: D.ROCKETS[f["rocket_bp"]][c] for c in ("lox", "lch4", "lh2")}
            room = D.ROCKETS[f["rocket_bp"]]["payload"] - sum(D.STATIONS[k["bp"]]["mass"] for k in f["kits"])
            wanted = spare_cargo(v, dest, room)
            if f["kits"] and wanted.get("avionics", 0) > f["cargo"].get("avionics", 0) + 0.2:     # needs changed while it stood on the pad
                f["cargo"] = wanted
                self.l.set("flight", f)
            loaded = fuel_t(rocket) >= 0.985 * sum(need.values())
            short = {} if loaded else {c: q * 1.0005 + 0.05 - v.stock(home, c) for c, q in need.items()}
            short.update({c: q - v.stock(home, c) for c, q in f["cargo"].items()})
            short = {c: q for c, q in short.items() if q > 0.005}
            if short:
                acts = []
                for c, q in short.items():
                    while q > 1e-6:
                        lot = min(q, 495.0)
                        acts.append({"kind": "spot_trade", "node_id": home, "commodity": c, "delta_tonnes": round(lot + 0.0005, 3)})
                        q -= lot
                cost = sum(D.buy_cost(c, q, v.fuel_mult(home) if c in need else v.mfg(home)) for c, q in short.items())
                return self._send(v, f, "supply", acts, f"Buy propellant and cargo for {f['name']}", cost)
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
            if v.weather(home) != "clear":
                self._hold(v, f, f"weather {v.weather(home)}")
                return None
            debris, risk = v.debris(dest)
            gate = bridge.launch_decision(cash_after=int(v.cash), debris_kg=debris, risk_permille=min(risk, 1000),
                                          repair_on_site=bool(v.at(dest, D.YARD)), units_in_orbit=0, trial_passed=True)
            if not gate["allow"]:
                if self.l.note(v.tick, self.name, "hold", f"{f['name']}: {gate['reason']}"):
                    self.log("launch_hold", flight=f["name"], reason=gate["reason"], debris_kg=debris, risk=risk)
                return None
            r = self._send(v, f, "launch", [{"kind": "launch_transit", "assembly_id": aid(rocket), "destination_node": dest,
                                             "launch_azimuth_deg": f["azimuth"], "kits": [kit_id(k) for k in kits.values()],
                                             **({"cargo": f["cargo"]} if f["cargo"] else {})}],
                           f"Launch {f['name']} to {dest}", verified=True)
            if r and r.ok:
                f["launched"] = True
                self.l.set("flight", f)
                self.log("launched", flight=f["name"], result=r.summaries()[:1])
            return r

        # 5. in flight
        if rocket is not None and (rocket.get("in_transit") or not off_earth):
            return None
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
            self.l.set("flight", f)
        confirmed = not lost or v.tick - f["lost_since"] > 30
        # 6. the spent stage goes last, and only once every kit is seen deployed
        if rocket is not None:
            if not v.in_contact(dest):
                return None
            return self._send(v, f, "scrap", [{"kind": "scrap_assembly", "assembly_id": aid(rocket)}],
                              f"Scrap the spent stage of {f['name']} so it cannot become debris", verified=confirmed)
        if v.at(dest) and not self.l.get("first_unit", {}).get(dest):
            first = self.l.get("first_unit", {})
            first[dest] = v.tick
            self.l.set("first_unit", first)
        self.l.close(f["name"])
        self.l.set("flight", None)
        self.l.set("flights_done", self.l.get("flights_done", 0) + 1)
        self.log("flight_done", flight=f["name"], ticks=v.tick - f["approved_tick"], lost=lost)
        return None


def spare_cargo(v, node, room):
    """Fill spare lift with what repairs run short of, most critical first."""
    cargo, room = {}, room - 0.05
    for com, target in (("avionics", v.cfg["avionics_target_t"]), ("silicon", v.cfg["silicon_target_t"]), ("structural_parts", 8.0)):
        want = min(target - v.stock(node, com), room)
        if want > 0.2:
            cargo[com] = round(want, 2)
            room -= want
    return cargo


def kit_id(k):
    return k.get("kit_id") or k.get("id") or k.get("label")


def rocket_cost(v, bp, port):
    b = next((b for b in v.blueprints.values() if b.get("id") == bp or b.get("name") == bp), None)
    return float((b or {}).get("import_cost") or 420_000.0) * v.mfg(port)


# ------------------------------------------------------------------ maintenance
class MaintenancePlanner:
    name = "maintenance"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def plan(self, v: View, flying: dict | None):
        """Return (node, actions, reason) batches, safety first."""
        out, flight_labels = [], set()
        if flying:
            flight_labels = {flying["rocket"]} | {k["label"] for k in flying["kits"]}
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
            retire, pack, bind, repair = [], [], [], []
            parts, avionics = v.stock(node, "structural_parts"), v.stock(node, "avionics")
            yard = [a for a in here if D.kind_of(a.get("label")) == D.YARD and (a.get("health") or 0) > 0.05]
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
                if s["action"] == "pack":
                    pack.append(a)
                    continue
                if keeper and a.get("site_autonomy_program_id") != keeper:
                    bind.append(a)
                if D.kind_of(label) == D.YARD and (a.get("policy") or {}).get("recipe") != "fabricate_parts":
                    out.append((node, [{"kind": "set_policy", "assembly_id": aid(a), "recipe": "fabricate_parts", "enabled": True,
                                        "duty_cycle": 1.0}], "Set the yard to make repair parts from scrap metal"))
                if health < v.cfg["repair_below"] and yard and parts >= 1.1:
                    if health >= 0.66:
                        repair.append(a)
                        parts -= 1.1
                    elif avionics >= 0.32:
                        repair.append(a)
                        parts, avionics = parts - 1.1, avionics - 0.32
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


# ------------------------------------------------------------------ growth
def price(sector, extra=0.0):
    q = float(sector["tick_world_supply"]) + extra
    return float(sector["base_price_usd"]) / (1.0 + 0.65 * max(q, 0.0) / float(sector["demand_capacity"]))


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

        supply = self._supply(v)            # keeping what we have outranks adding to it
        if supply:
            return supply
        options, blocked = [], []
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
            if len(here) >= hub["max_stations"] or (total >= 8 and len(here) > cfg["max_share_per_hub"] * total):
                blocked.append(f"{node}: full share")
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
                options.append(("flight", cost, gain, kits, cargo, hub))
        second = cfg["second_port"]
        if second not in v.pads and any(c for c, _ in fleet.values()):
            options.append(("dish", 900_000.0, income(v, fleet, 2, mbps) - base, second, None, None))
        for p, m in dish.items():
            if 0 < m < 450 and m == mbps:
                others = [x for q, x in dish.items() if q != p and x > 0]
                options.append(("upgrade", 250_000.0, income(v, fleet, dishes, min([m + 150] + others)) - base, p, None, None))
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
        return {"ground": what, "cost": cost, "payback": payback,
                "reason": f"{'Second ground station' if kind == 'dish' else 'Larger dish'} at {what}: +${gain:,.0f} per tick, repays in {payback:.0f} ticks"}

    def _supply(self, v):
        """A cargo flight for the hub that will run out of repair parts first, sent while there is still time."""
        cfg, worst = v.cfg, None
        for hub in cfg["hubs"]:
            node = hub["node"]
            fleet = v.at(node)
            if not fleet or not v.at(node, D.YARD) or not v.pad_ready(hub["port"]):
                continue
            use = cfg["parts_per_station_tick"] * len(fleet)
            metals, silicon, parts = (v.stock(node, c) for c in ("metals", "silicon", "structural_parts"))
            parts += 1.25 * min(metals / 1.4, silicon / 0.3)            # what the yard can still make
            stranded = [a for a in fleet if a.get("health") is not None and a["health"] < 0.66]
            left = parts / use
            if left < cfg["supply_horizon_ticks"] or (len(stranded) >= 2 and v.stock(node, "avionics") < 0.32):
                if worst is None or left < worst[0]:
                    worst = (left, hub, metals, silicon)
        if worst is None:
            return None
        left, hub, metals, silicon = worst
        port, room = hub["port"], D.ROCKETS[D.HEAVY]["payload"] - 0.2
        # silicon first: 0.3 t of it turns 1.4 t of scrap (this stage adds 36 t) into 1.25 t of parts
        cargo = {"avionics": max(0.0, round(cfg["avionics_target_t"] * 2 - v.stock(hub["node"], "avionics"), 2)),
                 "silicon": round(min(30.0, max(0.0, (metals + 36.0) * 0.3 / 1.4 - silicon)), 2)}
        cargo["structural_parts"] = round(room - sum(cargo.values()), 2)
        cargo = {c: q for c, q in cargo.items() if q > 0.2}
        cost = rocket_cost(v, D.HEAVY, port) + D.fuel_cost(D.HEAVY, v.fuel_mult(port)) + sum(D.buy_cost(c, q, v.mfg(port)) for c, q in cargo.items())
        plan = self._flight(hub, D.HEAVY, [], cargo, cost, 1.0, "")
        plan["reason"] = f"Supply flight to {hub['node']}: repair parts last {left:.0f} more ticks; ${cost:,.0f}"
        return plan

    def _flight(self, hub, rocket, kits, cargo, cost, gain, why, own_starter=False):
        payback = cost / max(gain, 1.0)
        return {"rocket": rocket, "kits": kits, "cargo": cargo, "cost": cost * 1.03, "dest": hub["node"], "port": hub["port"],
                "azimuth": hub["azimuth_deg"], "own_starter": own_starter, "payback": payback,
                "reason": f"{why}: ${cost:,.0f} for +${gain:,.0f} per tick, repays in {payback:.0f} ticks"}


def kit_cost(v, kits, port):
    return sum(D.STATIONS[k]["list_usd"] for k in kits) * v.mfg(port) * (1.08 if v.cfg["insure_kits"] else 1.0)
