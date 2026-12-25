"""What the operations page shows, built from the ledger and one look at the world.

Only named fields are copied. The raw company snapshot is never passed through: it holds credentials.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import designs as D, pipeline

STEPS = ("build", "supply", "ready", "launch", "deploy", "scrap")
KIND = {D.HUB_COMPUTE: "compute", D.HUB_POWER: "power", D.YARD: "yard"}
MAX_POINTS = 360
TABLE = ("CREATE TABLE IF NOT EXISTS history (tick INTEGER PRIMARY KEY, at REAL, cash REAL, income REAL, stations INTEGER, "
         "nev REAL, rank INTEGER, compute_price REAL, energy_price REAL)")


def seed(ledger, path):
    """Load history recorded before this table existed: rows of [tick, at, cash, income, stations]."""
    with ledger.db:
        ledger.db.execute(TABLE)
        if Path(path).exists():
            ledger.db.executemany("INSERT OR IGNORE INTO history (tick, at, cash, income, stations) VALUES (?,?,?,?,?)",
                                  json.loads(Path(path).read_text()))


def thin(rows, n=MAX_POINTS):
    """At most about n rows, always keeping the newest."""
    k = -(-len(rows) // n) if rows else 1
    return rows[::-1][::k][::-1]


def _standings(api, company_id, name):
    try:
        rows = api.leaderboard().get("leaderboard") or []
    except Exception:               # the page can do without it; the company must not stop for it
        return None
    out = [{"rank": r.get("rank"), "name": str(r["score"].get("name"))[:40], "nev": round(r["score"].get("net_economic_value") or 0),
            "us": (r["score"].get("company_id") == company_id) if company_id else r["score"].get("name") == name} for r in rows]
    us = next((r for r in out if r["us"]), None)
    return {"of": len(out), "us": us, "top": out[:6] + ([us] if us and us not in out[:6] else [])}


def _order(row):
    receipts = json.loads(row["receipts"] or "[]")
    bad = [str(r.get("summary"))[:200] for r in receipts if not r.get("ok")]
    return {"at": row["updated"], "tick": row["tick"], "who": row["planner"], "text": row["reason"], "cost": round(row["cost"]),
            "state": row["state"], "ok": len(receipts) - len(bad), "bad": len(bad), "why": bad[0] if bad else None}


def _flight(ledger, f):
    if not f:
        return None
    rows = ledger.db.execute("SELECT key, state FROM orders WHERE commitment=?", (f["name"],)).fetchall()
    done = {r["key"].split("-")[1] for r in rows if r["state"] == "done"}
    steps = [s for s in STEPS if s != "deploy" or f["kits"]]
    deal = ledger.commitment(f["name"]) or {}
    return {"name": f["name"], "to": f["dest"], "stations": len(f["kits"]), "cargo_t": round(sum((f["cargo"] or {}).values()), 1),
            "launched": f["launched"], "reason": deal.get("reason"), "steps": [[s, s in done] for s in steps]}


def _price(sector):
    s = sector or {}
    return s.get("clearing_price_usd") or s.get("base_price_usd")


def build(v, ledger, api, status, held=False) -> dict:
    db, now = ledger.db, time.time()
    snap = api.snapshot()
    stand = _standings(api, snap.get("company_id"), snap.get("name"))
    us = (stand or {}).get("us") or {}
    fleet = [a for h in v.cfg["hubs"] for a in v.at(h["node"])]
    prices = {"compute": _price(v.macro.get("orbital_compute")), "energy": _price(v.macro.get("beamed_energy"))}
    with db:
        db.execute(TABLE)
        db.execute("INSERT OR REPLACE INTO history VALUES (?,?,?,?,?,?,?,?,?)",
                   (v.tick, now, v.cash, status["income_per_tick"], len(fleet), us.get("nev"), us.get("rank"), prices["compute"], prices["energy"]))
    history = thin([list(r) for r in db.execute("SELECT tick, at, ROUND(cash), ROUND(income), stations FROM history ORDER BY tick")])

    hubs = []
    for h in v.cfg["hubs"]:
        node, info = h["node"], status["hubs"][h["node"]]
        hubs.append({"node": node, "limit": h["max_stations"], "contact": info["contact"], "parts_t": info["parts_t"],
                     "avionics_t": info["avionics_t"], "debris_t": info["debris_t"], "risk_pct": info["risk_pct"], "stowed": info["stowed"],
                     "stations": sorted([a["label"], KIND.get(D.kind_of(a["label"]), "other"),
                                         None if a.get("health") is None else round(a["health"], 3)] for a in v.at(node))})

    feed = [_order(r) for r in db.execute("SELECT * FROM orders ORDER BY updated DESC LIMIT 60")]
    feed += [{"at": r["at"], "tick": r["tick"], "who": r["planner"], "text": r["reason"], "state": r["verdict"]}
             for r in db.execute("SELECT * FROM notes WHERE verdict != 'approved' ORDER BY id DESC LIMIT 20")]
    counts = {r[0]: r[1] for r in db.execute("SELECT state, COUNT(*) FROM orders GROUP BY state")}
    last = db.execute("SELECT verdict, reason FROM notes WHERE planner='growth' ORDER BY id DESC LIMIT 1").fetchone()
    sites = [r[0] for r in db.execute("SELECT k FROM kv WHERE k LIKE 'mine:%:report' ORDER BY k")]
    mines = [m for m in (ledger.get(k) for k in sites) if m and v.tick - m["tick"] < 2000]
    queue, missions = pipeline.candidates(), v.cfg.get("expeditions") or []
    worth = [list(r) for r in db.execute("SELECT tick, nev FROM history WHERE nev IS NOT NULL ORDER BY tick")]
    tracks = {k.split(":", 1)[1].rsplit(":", 1)[0]: ledger.get(k) or [] for (k,) in db.execute("SELECT k FROM kv WHERE k LIKE 'mine:%:track'")}
    return dict(status, steady=pipeline.steady(tracks, queue, v.tick, missions), pace=pipeline.pace(worth, v.tick), mines=mines, expansion=pipeline.ahead(queue, v.tick, missions), at=now, held=bool(held), nev=us.get("nev"), rank=us.get("rank"), standings=stand, prices=prices,
                history=history, hubs=hubs, flight=_flight(ledger, ledger.get("flight")),
                growth=dict(last) if last else None, feed=sorted(feed, key=lambda x: -x["at"])[:60],
                orders={"confirmed": counts.get("done", 0), "failed": counts.get("failed", 0),
                        "open": sum(counts.get(s, 0) for s in ("sending", "sent", "unresolved")),
                        "resent": db.execute("SELECT COUNT(*) FROM orders WHERE attempts > 1").fetchone()[0]})
