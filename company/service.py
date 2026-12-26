"""The company service: one loop, run unattended.

    python -m company.service              operate the company
    python -m company.service --research   cached analysis only, no controller or network
    python -m company.service --dry-run    look, decide and print; send nothing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from rules import bridge

from . import approvals, board, bodies, depot, designs as D, evidence, fuel, growth_review, orewatch, routes, startnode, target
from .dispatcher import Dispatcher
from .expedition import LANDING_SHARE, ExpeditionPlanner
from .fuel import MICRO_SHARE
from .experiment import BeltScan, ChargeProbe, Experiment, Probe
from .guard import Guard
from .bank_rest import BankRest
from .idle_care import IdleCare
from .trials import Trials
from .export import Export
from .ledger import Ledger
from .mining import MiningPlanner
from .planners import (ASCENT_SRC, DESCENT_SRC, GENTLE_SRC, MICRO_SRC, REENTRY_SRC, FlightPlanner, GrowthPlanner, HomePlanner, MaintenancePlanner, SLOTS, View, descent_program, qualification_key, setup_batch)

ROOT = Path(__file__).resolve().parent.parent
BLIND_S = 60.0            # no telemetry for this long: hold all new orders
RECONCILE_WINDOW = 20     # ticks in which an unanswered order may be resent under its own key


def log(event, **kw):
    print(json.dumps({"ts": time.strftime("%m-%d %H:%M:%S"), "event": event, **kw}), flush=True)


def _spot(cat):
    """The table of spot prices by spaceport, wherever the catalogue keeps it."""
    if "spot_prices_by_hub" in cat:
        return cat["spot_prices_by_hub"] or {}
    return next((x["spot_prices_by_hub"] or {} for x in cat.values() if isinstance(x, dict) and "spot_prices_by_hub" in x), {})


def descent_request(blueprint, site, payload, src=DESCENT_SRC, ship=fuel.CHEMICAL):
    """One paid run of the flight stand, $2,000. The stage there is built lighter than the real one; its payload makes up for it."""
    weight = payload + ship.dry
    if ship is not fuel.CHEMICAL:                       # how light the stand builds this one is not known
        return {"blueprint_id": blueprint, "phase": "powered_descent", "body_node_id": site, "payload_mass_t": round(payload, 2),
                "fuel_fraction": 0.05, "script": src}        # it never loads less: what counts is what the landing burns
    share = LANDING_SHARE if src is DESCENT_SRC else MICRO_SHARE
    return {"blueprint_id": blueprint, "phase": "powered_descent", "body_node_id": site, "payload_mass_t": round(weight - 9.43 - 0.0, 2),
            "fuel_fraction": round(max(0.05, share * weight / 240.0), 4), "script": src}


def burns_little(res, spec):
    """The stand flies with 5% in the tanks, far more than is left after months of flight. A landing that burnt too much of it is not a pass."""
    q = res.get("propellant_used_t")
    ship = fuel.ship_of(spec)
    return type(q) in (int, float) and 0.0 <= q <= 0.8 * routes.least_lh2(spec) / dict(ship.mix)[ship.burns]


class Company:
    def __init__(self, api, ledger, cfg, *, log=log, dispatcher=None, review_growth=True):
        self.review_growth = review_growth
        self.api, self.ledger, self.cfg, self.log = api, ledger, cfg, log
        self.d = dispatcher or Dispatcher(api, ledger, log)
        self.flight = FlightPlanner(ledger, self.d, log, self._qualified)
        self.maint = MaintenancePlanner(ledger, self.d, log)
        self.growth = GrowthPlanner(ledger, log)
        self.home = HomePlanner(ledger, self.d, log, self._landing_qualified)
        self.experiment = Experiment(ledger, self.d, log, api)
        self.probe, self.mining = Probe(ledger, self.d, log, api), MiningPlanner(ledger, self.d, log)
        self.flight.between = self._tend
        self.belt_scan, self.charge_probe = BeltScan(ledger, self.d, log), ChargeProbe(ledger, self.d, log)
        self.trials, self.bank_rest, self.idle_care = Trials(ledger, self.d, log, api), BankRest(ledger, self.d, log), IdleCare(ledger, self.d, log)
        self.export = Export(ledger, self.d, log)
        self.guard = Guard(ledger, self.d, log)
        self.expedition = ExpeditionPlanner(ledger, self.d, log, api, getattr(self.d, "sleep", time.sleep), self._descent_qualified)
        self.nodes, self.macro, self.ports, self.world_tick = {}, {}, {}, -999
        self.last_maint = -999

    def look(self) -> View:
        snap = self.api.snapshot()
        tick = snap.get("tick") or 0
        if tick - self.world_tick >= 4 or not self.nodes:
            cat = self.api.catalog()
            raw = cat["nodes"]
            nodes = raw if isinstance(raw, list) else [dict(n, id=k) for k, n in raw.items()]
            self.nodes = {n["id"]: n for n in nodes}
            self.ports = {p["id"]: p for p in cat.get("earth_spaceports", [])}
            spot = _spot(cat)
            D.live_prices({h["port"]: spot.get(h["port"]) for h in self.cfg["hubs"]}, self.ports)
            self.macro = self.api.macro()
            self.world_tick = tick
            self.ledger.world_sample(tick, [(n["id"], n.get("collision_risk_pct"), n.get("orbital_debris_t")) for n in nodes
                                            if n.get("collision_risk_pct") is not None and not n["id"].startswith("earth")])
        v = View(snap, self.api.pulse(), self.macro, dict(self.nodes, **bodies.nodes(snap, self.cfg, self.nodes)), self.cfg, self.ports)
        startnode.choose(v, self.ledger, self.log)
        target.choose(v, self.ledger, self.log)
        return v

    def cycle(self, hold=False) -> View:
        """Look once, then act in order of urgency: open orders, safety, the flight in progress, growth."""
        v = self.look()
        self.trials.looks = 0
        orewatch.watch(v, self.ledger, self.log)
        self.d.reconcile(v.tick, RECONCILE_WINDOW)
        setup = setup_batch(v)
        if setup:
            n = self.ledger.get("setup_n", 0)
            r = self.d.send(key=f"setup-{n}", planner="setup", actions=setup, reason="Register designs and flight software", tick=v.tick)
            if r.state in ("failed", "done"):       # still needed after a settled order: it is a new order, under a new key
                self.ledger.set("setup_n", n + 1)
            if r.state != "done" or r.reason != "already settled":
                return v
        self._prototypes(v)
        flying = self.flight.active()
        if v.tick - self.last_maint >= 6:
            self.last_maint = v.tick
            self.maint.step(v, flying)
            self._tend()
        self.guard.step(v)
        self.home.step(v)
        self.expedition.step(v)
        self._tend()
        fuelling = self._fuelling(v)
        if not fuelling:                        # every order waits for its receipt, about a tick: what can wait does, until the ship is full
            self.experiment.step(v)
        self.probe.step(v)
        self.belt_scan.step(v, busy=fuelling)
        if not fuelling:
            self.charge_probe.step(v)
            self._tend()
        self._landings(v)
        self.trials.step(v, wait=fuelling)
        self.bank_rest.step(v, wait=fuelling)
        self.idle_care.step(v, wait=fuelling)
        if not fuelling:
            self.export.step(v)
        self.mining.step(v)
        self.trials.hurry(self.look, self.cfg)
        self.flight.claimed, self.flight.buying = {}, {}
        if flying:
            self.flight.step(v)
            if not self.flight.room():
                return v
        if hold or self.ledger.unresolved():
            return v
        known = {f["name"] for f in self.flight.flights()}
        for _ in range(SLOTS):                  # a round takes up to 8 ticks: whatever is wanted now is approved now, and started, not one lift per round
            before = len(self.flight.flights())
            self._grow(v, beside=before > 0)
            if len(self.flight.flights()) == before or not self.flight.room():
                break
        self.flight.start(v, known)
        return v

    def _tend(self):
        self.mining.tend(self.look)
        self.trials.hurry(self.look, self.cfg)

    def _fuelling(self, v):
        """A ship from our yard is short of fuel and its departure is less than 250 ticks away."""
        ours = {s["name"] for s in v.cfg.get("expeditions") or [] if s.get("vessel")}
        return any(e["name"] in ours and (e.get("short") or depot.coming(self.ledger, e)) and not (e.get("sent") or e.get("lost") or e.get("done"))
                   and v.tick - (e.get("fuel_tick") or -999) < 60 and 0 <= (e.get("window") or [0, -1])[1] - v.tick < 250 for e in self.ledger.get("expeditions") or [])

    def _prototypes(self, v):
        """Register designs for the test stand, each tried once. A refusal is logged and never holds up operations."""
        tried = self.ledger.get("prototypes") or {}
        for spec in D.PROTOTYPES:
            if spec["name"] in v.blueprints or spec["name"] in tried:
                continue
            r = self.d.send(key=f"proto-{spec['name']}", planner="setup", actions=[spec], reason=f"Register prototype {spec['name']} for the test stand", tick=v.tick)
            tried[spec["name"]] = r.state
            self.ledger.set("prototypes", tried)
            self.log("prototype", name=spec["name"], state=r.state, result=r.summaries()[:1])

    def _grow(self, v, beside=False):
        plan = self.growth.beside(v) if beside else self.growth.best(v)
        if "wait" in plan:
            if beside:
                return
            if self.ledger.note(v.tick, "growth", "wait", plan["wait"]):
                self.log("growth_wait", reason=plan["wait"])
            return
        ok, why = self.d.can_commit(v.cash, plan["cost"])
        if not ok:
            if self.ledger.note(v.tick, "growth", "saving", f"next: {plan['reason'].split(':')[0]}"):
                self.log("saving", need=round(plan["cost"]), cash=round(v.cash), why=why, next=plan["reason"])
            return
        mission = approvals.mission(self.ledger, plan, self.cfg, v.tick)
        if self.review_growth and not mission and not growth_review.allowed(
                self.ledger, plan, v.tick, self.cfg.get("growth_approval")):
            return
        if "ground" in plan:
            n = self.ledger.get("ground_n", 0) + 1
            self.ledger.set("ground_n", n)
            r = self.d.send(key=f"ground-{n}", planner="growth", reason=plan["reason"], cost=plan["cost"], cash=v.cash, tick=v.tick,
                        actions=[{"kind": "build_earth_pad", "spaceport_id": plan["ground"], "with_ground_dish": True}])
            if "upgrade_from" in plan and r.state == "done":    # if the dish is no wider afterwards, do not buy it again
                self.ledger.set("dish_tried", dict(self.ledger.get("dish_tried") or {}, **{plan["ground"]: plan["upgrade_from"]}))
            return
        if not self._qualified(v, plan["rocket"], plan["azimuth"], plan["port"]):
            return
        self.flight.approve(v, plan)
        if mission:
            approvals.spend(self.ledger, mission, plan)
        to = plan.get("tanker_for") or (plan.get("rider") or {}).get("id")
        if to:
            self.ledger.set("expeditions", [self._sent_to(e, plan) if e["id"] == to else e for e in self.ledger.get("expeditions")])
        if plan.get("product"):
            self.ledger.set("product", {"commodity": plan["product"], "trial": self.ledger.get("flight")["name"], "tick": v.tick})

    @staticmethod
    def _sent_to(e, plan):
        """What this tanker brings is no longer missing: the next one, perhaps of the same round, is for the rest."""
        left = {c: fuel.ceil_kg(q - plan["cargo"].get(c, 0.0)) for c, q in (e.get("short") or {}).items()} if plan.get("tanker_for") else e.get("short")
        return dict(e, tankers=e.get("tankers", 0) + 1, short=left and {c: q for c, q in left.items() if q > 0.0})

    def _landing_qualified(self, v, port, load) -> bool:
        """The landing program must pass the stand at full load, at this port, before any ship comes home with it."""
        key = f"landing@{port}:{hashlib.sha256(REENTRY_SRC.encode()).hexdigest()[:16]}"
        done, tried = self.ledger.get("qualified", {}), self.ledger.get("stand_tries", {})
        if key in done:
            return True
        if tried.get(key, 0) >= 2:
            self.ledger.note(v.tick, "return", "blocked", f"landing at {port} failed qualification")
            return False
        tried[key] = tried.get(key, 0) + 1
        self.ledger.set("stand_tries", tried)
        bp = next((b.get("id") for b in v.blueprints.values() if b.get("name") == D.RETURN), D.RETURN)
        res = self.api.stand({"blueprint_id": bp, "phase": "atmospheric_reentry", "spaceport_id": port, "payload_mass_t": D.ROCKETS[D.RETURN]["payload"],
                              "fuel_fraction": 0.025, "entry_fpa_deg": -3.0, "script": REENTRY_SRC})
        self.log("stand", rocket=D.RETURN, port=port, outcome=res.get("outcome"), diagnostic=str(res.get("diagnostic"))[:200])
        if res.get("outcome") == "success":
            done[key] = {"tick": v.tick, "diagnostic": res.get("diagnostic")}
            self.ledger.set("qualified", done)
            return True
        return False

    def _landings(self, v):
        """A mission whose ship our yard builds lands on the stand before anything is bought for it, a tenth of a tonne of material included."""
        proven = {}
        for spec in v.cfg.get("expeditions") or []:
            if spec.get("vessel") and spec["name"] in (v.cfg.get("approved_missions") or {}) and v.tick >= ((v.cfg.get("trials") or {}).get("materials") or {}).get("from_tick", 0):
                known = v.nodes.get(spec["dest"])
                proven[spec["name"]] = bool(known) and evidence.ready(spec, known)[0] and not depot.before(self.ledger, spec, "leave") and self._descent_qualified(v, spec, depot.payload(spec))
        if proven != (self.ledger.get("landing_proven") or {}):
            self.ledger.set("landing_proven", proven)

    def _descent_qualified(self, v, spec, payload) -> bool:
        """The descent program must land this load at this very site on the stand before the ship leaves low orbit."""
        site = f"site:{spec['body']}:{spec['lat']:.1f}:{spec['lon']:.1f}" if "lat" in spec else spec["dest"]
        src, ship = descent_program(spec, v.nodes)[1], fuel.ship_of(spec)
        kind = "" if ship is fuel.CHEMICAL else f"{ship.blueprint}/"
        key = f"descent@{kind}{site}/{payload:.0f}:{hashlib.sha256(src.encode()).hexdigest()[:16]}"
        done, tried = self.ledger.get("qualified", {}), self.ledger.get("stand_tries", {})
        if key in done:
            return True
        if kind and ship.blueprint not in v.blueprints:                  # the one paid run would be lost on a design the server does not know yet
            return False
        runs = sum(n for k, n in tried.items() if k.startswith(f"descent@{kind}")) if kind else 0
        if tried.get(key, 0) >= (2 if ship is fuel.CHEMICAL else 1) or kind and runs >= (spec.get("vessel") or {}).get("stand_runs", 1):       # counted for all bodies together          # a new kind of ship gets one paid run; another is for a person to decide
            self.ledger.note(v.tick, "expedition", "blocked", f"landing at {site} failed qualification")
            return False
        tried[key] = tried.get(key, 0) + 1
        self.ledger.set("stand_tries", tried)
        bp = next((b.get("id") for b in v.blueprints.values() if b.get("name") == ship.blueprint), ship.blueprint)
        try:
            res = self.api.stand(descent_request(bp, site, payload, src, ship))
        except Exception as x:
            if ship is fuel.CHEMICAL:
                raise
            res = {"outcome": "no answer", "diagnostic": f"{type(x).__name__}: it may have been billed"}
        self.log("stand", rocket=ship.blueprint, site=site, payload_t=round(payload, 1), outcome=res.get("outcome"), burnt_t=res.get("propellant_used_t"), diagnostic=str(res.get("diagnostic"))[:200])
        if res.get("outcome") == "success" and (ship is fuel.CHEMICAL or burns_little(res, spec)):
            done[key] = {"tick": v.tick, "diagnostic": res.get("diagnostic")}
            self.ledger.set("qualified", done)
            return True
        if ship is not fuel.CHEMICAL:
            text = f"{spec['name']} stopped: {ship.blueprint} did not pass its landing at {site} ({res.get('outcome')}, {res.get('propellant_used_t')} t burnt); no second try"
            self.ledger.note(v.tick, "expedition", "alarm", text)
            self.log("landing_alarm", expedition=spec["name"], alarm=text)
        return False

    def _qualified(self, v, rocket, azimuth, port) -> bool:
        """One paid stand run per (guidance, rocket, heading), at the heaviest load it will carry."""
        key = qualification_key(rocket, azimuth, port)
        done = self.ledger.get("qualified", {})
        if key in done:
            return True
        tried = self.ledger.get("stand_tries", {})
        if tried.get(key, 0) >= 2:
            self.ledger.note(v.tick, "flight", "blocked", f"{rocket} failed qualification")
            return False
        tried[key] = tried.get(key, 0) + 1
        self.ledger.set("stand_tries", tried)   # counted before the call: a lost answer may still have been billed
        bp = next((b.get("id") for b in v.blueprints.values() if rocket in (b.get("id"), b.get("name"))), rocket)
        res = self.api.stand({"blueprint_id": bp, "phase": "ascent", "spaceport_id": port, "launch_azimuth_deg": azimuth,
                              "payload_mass_t": D.ROCKETS[rocket]["payload"], "script": ASCENT_SRC})
        self.log("stand", rocket=rocket, port=port, outcome=res.get("outcome"), diagnostic=str(res.get("diagnostic"))[:200])
        if res.get("outcome") == "success":
            done[key] = {"tick": v.tick, "diagnostic": res.get("diagnostic")}
            self.ledger.set("qualified", done)
            return True
        return False


def status(v: View, ledger, pulses) -> dict:
    rev = lambda p: (p.get("orbital_compute_revenue_usd") or 0) + (p.get("beamed_power_revenue_usd") or 0)
    rate = (rev(pulses[-1]) - rev(pulses[0])) / max(1, pulses[-1]["tick"] - pulses[0]["tick"]) if len(pulses) > 1 else 0.0
    f = ledger.get("flight")
    return {"tick": v.tick, "cash": round(v.cash), "debt": round(v.debt), "income_per_tick": round(rate),
            "promised": round(ledger.reserved()), "flights_done": ledger.get("flights_done", 0),
            "flight": f and {"name": f["name"], "launched": f["launched"], "tries": f["tries"]},
            "hubs": {h["node"]: {"stations": {D.STATIONS[n]["prefix"]: len(v.at(h["node"], n)) for n in D.STATIONS},
                                 "stowed": sum(1 for k in v.kits if k.get("node_id") == h["node"]),
                                 "worst_health": min([round(a["health"], 2) for a in v.at(h["node"]) if a.get("health") is not None] or [None], key=lambda x: x or 0),
                                 "parts_t": round(v.stock(h["node"], "structural_parts"), 1), "avionics_t": round(v.stock(h["node"], "avionics"), 2),
                                 "debris_t": v.debris(h["node"])[0] / 1000, "risk_pct": v.debris(h["node"])[1] / 10, "contact": v.in_contact(h["node"])}
                     for h in v.cfg["hubs"]},
            "unresolved": len(ledger.unresolved())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--research", action="store_true", help="Offline only. No orders or paid requests.")
    ap.add_argument("--ledger", default=str(ROOT / "data" / "company.db"))
    ap.add_argument("--cycles", type=int, default=0, help="stop after this many cycles (0 = run on)")
    a = ap.parse_args(argv)
    if a.research:
        from tools.free_research import cached
        print(json.dumps(cached(ROOT / "data/industry"), indent=2, allow_nan=False))
        return 0
    if bridge.limits().get("engine") != "bend":
        log("fatal", error="the rules engine is not available; refusing to operate without it")
        return 2
    from .api import LiveApi
    from . import remote
    cfg = json.loads((ROOT / "company" / "config.json").read_text())
    if a.dry_run:
        api = LiveApi()
        led = Ledger("/tmp/company-dry.db")
        c = Company(api, led, cfg)
        v = c.look()
        print(json.dumps({"tick": v.tick, "cash": v.cash, "weather": {h["port"]: v.weather(h["port"]) for h in cfg["hubs"]}, "setup": len(setup_batch(v)),
                          "plan": c.growth.best(v)}, indent=1))
        return 0

    store = remote.Store.from_env(log)
    if not Path(a.ledger).exists() and store.restore(a.ledger):
        log("ledger_restored")
    ledger = Ledger(a.ledger)
    boot_id = os.urandom(4).hex()
    for o in ledger.unresolved():           # receipt marks from an older database mean nothing here: match by tick
        with ledger.db:
            ledger.db.execute("UPDATE orders SET seq0=? WHERE key=?", (-int(o["tick"]), o["key"]))
    ingest = subprocess.Popen([sys.executable, "-m", "ground_segment.ingestor"], cwd=ROOT, stdout=open(ROOT / "data" / "ingestor.log", "w"))
    api = LiveApi()
    company, seen, seen_at, n, last_status, last_store, last_board = Company(api, ledger, cfg), None, time.monotonic(), 0, 0.0, time.monotonic(), 0.0
    flight_mark = json.dumps(ledger.get("flight"))
    board.seed(ledger, ROOT / "company" / "history_seed.json")
    log("start", boot=boot_id, unresolved=len(ledger.unresolved()))
    try:
        while not a.cycles or n < a.cycles:
            n += 1
            if ingest.poll() is not None:
                log("ingestor_restart", code=ingest.returncode)
                ingest = subprocess.Popen([sys.executable, "-m", "ground_segment.ingestor"], cwd=ROOT,
                                          stdout=open(ROOT / "data" / "ingestor.log", "w"))
            tick = (api.pulse() or {}).get("tick")
            if tick != seen:
                seen, seen_at = tick, time.monotonic()
            blind = tick is None or time.monotonic() - seen_at > BLIND_S
            if blind:
                if ledger.note(tick, "service", "blind", "no telemetry; holding new orders"):
                    log("blind_hold")
                time.sleep(3)
                continue
            try:
                held = store.hold()
                if store.handover(ledger, tick):
                    continue                        # minutes have passed: look again before any order
                ledger.set("control:dump", store.dump)
                v = company.cycle(hold=held)
                if time.monotonic() - last_status > 120:
                    last_status = time.monotonic()
                    s = status(v, ledger, api.pulses())
                    log("status", **s)
                if time.monotonic() - last_board > 60 and store.ready():
                    last_board = time.monotonic()
                    store.publish(board.build(v, ledger, api, status(v, ledger, api.pulses()), held))
                mark = json.dumps(ledger.get("flight"))
                if mark != flight_mark or time.monotonic() - last_store > 300:
                    if store.save(ledger):
                        flight_mark, last_store = mark, time.monotonic()
                    if n % 50 == 0:
                        api.prune()
            except Exception as exc:       # one bad cycle must not stop the company; state is on disk
                log("cycle_error", error=f"{type(exc).__name__}: {exc}"[:400])
                time.sleep(5)
            time.sleep(2.0)
    finally:
        store.save(ledger, wait=True)
        ingest.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
