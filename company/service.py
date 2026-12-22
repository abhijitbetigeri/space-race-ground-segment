"""The company service: one loop, run unattended.

    python -m company.service              operate the company
    python -m company.service --dry-run    look, decide and print; send nothing
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from rules import bridge

from . import designs as D
from .dispatcher import Dispatcher
from .ledger import Ledger
from .planners import (ASCENT_SRC, FlightPlanner, GrowthPlanner, MaintenancePlanner, View, qualification_key, setup_batch)

ROOT = Path(__file__).resolve().parent.parent
BLIND_S = 60.0            # no telemetry for this long: hold all new orders
RECONCILE_WINDOW = 20     # ticks in which an unanswered order may be resent under its own key


def log(event, **kw):
    print(json.dumps({"ts": time.strftime("%m-%d %H:%M:%S"), "event": event, **kw}), flush=True)


class Company:
    def __init__(self, api, ledger, cfg, *, log=log, dispatcher=None):
        self.api, self.ledger, self.cfg, self.log = api, ledger, cfg, log
        self.d = dispatcher or Dispatcher(api, ledger, log)
        self.flight = FlightPlanner(ledger, self.d, log, self._qualified)
        self.maint = MaintenancePlanner(ledger, self.d, log)
        self.growth = GrowthPlanner(ledger, log)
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
            self.macro = self.api.macro()
            self.world_tick = tick
            self.ledger.world_sample(tick, [(n["id"], n.get("collision_risk_pct"), n.get("orbital_debris_t")) for n in nodes
                                            if n.get("collision_risk_pct") is not None and not n["id"].startswith("earth")])
        return View(snap, self.api.pulse(), self.macro, self.nodes, self.cfg, self.ports)

    def cycle(self, hold=False) -> View:
        """Look once, then act in order of urgency: open orders, safety, the flight in progress, growth."""
        v = self.look()
        self.d.reconcile(v.tick, RECONCILE_WINDOW)
        setup = setup_batch(v)
        if setup:
            n = self.ledger.get("setup_n", 0)
            r = self.d.send(key=f"setup-{n}", planner="setup", actions=setup, reason="Register designs and flight software", tick=v.tick)
            if r.state in ("failed", "done"):       # still needed after a settled order: it is a new order, under a new key
                self.ledger.set("setup_n", n + 1)
            if r.state != "done" or r.reason != "already settled":
                return v
        flying = self.flight.active()
        if v.tick - self.last_maint >= 6:
            self.last_maint = v.tick
            self.maint.step(v, flying)
        if flying:
            self.flight.step(v)
            return v
        if hold or self.ledger.unresolved():
            return v
        self._grow(v)
        return v

    def _grow(self, v):
        plan = self.growth.best(v)
        if "wait" in plan:
            if self.ledger.note(v.tick, "growth", "wait", plan["wait"]):
                self.log("growth_wait", reason=plan["wait"])
            return
        ok, why = self.d.can_commit(v.cash, plan["cost"])
        if not ok:
            if self.ledger.note(v.tick, "growth", "saving", f"next: {plan['reason'].split(':')[0]}"):
                self.log("saving", need=round(plan["cost"]), cash=round(v.cash), why=why, next=plan["reason"])
            return
        if "ground" in plan:
            n = self.ledger.get("ground_n", 0) + 1
            self.ledger.set("ground_n", n)
            self.d.send(key=f"ground-{n}", planner="growth", reason=plan["reason"], cost=plan["cost"], cash=v.cash, tick=v.tick,
                        actions=[{"kind": "build_earth_pad", "spaceport_id": plan["ground"], "with_ground_dish": True}])
            return
        if not self._qualified(v, plan["rocket"], plan["azimuth"], plan["port"]):
            return
        self.flight.approve(v, plan)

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
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ledger", default=str(ROOT / "data" / "company.db"))
    ap.add_argument("--cycles", type=int, default=0, help="stop after this many cycles (0 = run on)")
    a = ap.parse_args(argv)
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
    company, seen, seen_at, n, last_status, last_store = Company(api, ledger, cfg), None, time.monotonic(), 0, 0.0, time.monotonic()
    flight_mark = json.dumps(ledger.get("flight"))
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
                v = company.cycle(hold=store.hold())
                if time.monotonic() - last_status > 120:
                    last_status = time.monotonic()
                    s = status(v, ledger, api.pulses())
                    log("status", **s)
                    store.publish(s)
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
