"""Reconciled state of one production site. Pure: no network, no clock, no controller.

    snapshot = build(records)          one versioned snapshot
    change   = interval(old, new)      like-for-like change between two of them

`records` holds what the local caches already contain. Every part may be missing.

    now          tick of the newest source
    node         site
    page         a full theater page, when one was kept: assemblies with their own health and battery
    observation  the aggregate row of mission_watch, used when there is no page
    expeditions  the ledger's missions: name, rocket, kits, site, down
    orders       [key, tick, state, actions, receipts] of the mine planner
    alarms       [tick, label] of machines the planner called wrecks
    planner      {"look": tick, "order": tick, "cap_seen": [...]}
    light        {"tick", "flux", "change"}
    ledger_tick  newest tick of the ledger

Rules
  * One tick is one server tick. Sources further than ALIGNED ticks behind `now` are stale; a stale source is
    reported and its values are kept with their own tick, never restamped.
  * A value nobody measured is None. Zero always means a measured zero.
  * Inventory belongs to the site. It is never split between missions.
  * A machine belongs to a mission through its kit's deployment receipt, or through the only mission whose
    fabricator could have built it at that tick. Standing at the same place proves nothing: when two missions
    had a working fabricator the machine stays at site level.
  * Only a receipt counts as a build. The same receipt read twice counts once.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from company import mine

VERSION = 1
ALIGNED = 32                 # ticks a source may trail the newest one; the server keeps 32 ticks of stream
COMPARABLE = 64              # longest gap between two snapshots that still counts as one interval
WRECK = 0.05
BUILDS = ("build_assembly", "expand_facility")
STATES = ("active", "wrecked", "unknown")


def number(x):
    """A finite measurement, or None."""
    return x if type(x) in (int, float) and math.isfinite(x) else None


def source(tick, now):
    if type(tick) is not int:
        return dict(tick=None, age=None, status="missing")
    age = now-tick
    return dict(tick=tick, age=age, status="ahead" if age < 0 else "stale" if age > ALIGNED else "ok")


def role(label):
    m = mine.LABEL.match(label or "")
    return m.group(1) if m else None


# ------------------------------------------------------------------ receipts
def receipts(orders, node):
    """Kits set up, machines built and units refused at one site, each receipt once."""
    deployed, builds, refused, seen = [], [], [], set()
    attempts = dict(orders=0, asked=0, built=0, refused=0, unresolved=0, last=None)
    names = {}                                                         # assembly id -> label, for expansions
    for key, tick, state, actions, answers in sorted(orders, key=lambda o: (o[1], o[0])):
        if not key.startswith(f"mine-{node}-"):
            continue
        answers = answers or []
        wants = [a for a in actions if a["kind"] in BUILDS and a.get("use_local_fabrication") is True]
        if (key, "order") not in seen and wants:
            seen.add((key, "order"))
            attempts["orders"] += 1
            attempts["asked"] += sum(a.get("add_units", 1) for a in wants)
            attempts["last"] = tick
        if len(answers) != len(actions):
            if wants and (key, "open") not in seen:
                seen.add((key, "open"))
                attempts["unresolved"] += 1
            continue
        for n, (a, r) in enumerate(zip(actions, answers)):
            kind, at = a["kind"], r.get("tick")
            if kind != "deploy_kit" and a not in wants:
                continue
            same = (kind, r.get("created_id"), at, r.get("summary"))
            if (key, n) in seen or (r.get("ok") is True and same in seen):
                continue
            seen |= {(key, n), same}
            units = a.get("add_units", 1)
            if r.get("ok") is not True or type(at) is not int:
                if kind != "deploy_kit":
                    attempts["refused"] += units
                    refused.append(dict(tick=at if type(at) is int else tick, receipt=f"{key}/{n}", units=units,
                                        reason=str(r.get("reason") or r.get("error") or r.get("summary") or "")[:200]))
                continue
            aid = r.get("created_id") or a.get("assembly_id")
            row = dict(tick=at, receipt=f"{key}/{n}", assembly=aid, units=units)
            if kind == "deploy_kit":
                names[aid] = a.get("label")
                deployed.append(dict(row, label=a.get("label")))
                continue
            if kind == "build_assembly":
                names[aid] = a.get("label")
                row["blueprint"] = a["blueprint_id"]
            builds.append(dict(row, label=names.get(aid)))
            attempts["built"] += units
    designs = {b["assembly"]: b["blueprint"] for b in builds if "blueprint" in b}
    for b in builds:
        b["blueprint"] = designs.get(b["assembly"])
    return deployed, builds, refused, attempts


def owners(node, expeditions, deployed, builds, alarms):
    """{assembly: (mission or None, how)}. A location alone never names an owner."""
    here = [e for e in expeditions if e.get("site") == node and type(e.get("down")) is int]
    out = {}
    for d in deployed:
        match = [e["name"] for e in here if d["label"] in (e.get("kits") or []) and e["down"] <= d["tick"]]
        out[d["assembly"]] = (match[0], "kit receipt") if len(match) == 1 else (None, "ambiguous kit" if match else "no matching mission")
    lost = {}
    for tick, label in alarms:
        lost[label] = min(tick, lost.get(label, tick))
    for b in sorted(builds, key=lambda b: b["tick"]):
        if b["assembly"] in out:
            continue
        # Whose fabricator stood there and was not a wreck yet? Machines of the same mission may build further ones.
        able = {out[d["assembly"]][0] for d in deployed
                if d["tick"] <= b["tick"] and not lost.get(d["label"], math.inf) <= b["tick"]}
        one = len(able) == 1 and None not in able
        out[b["assembly"]] = (able.pop(), "only working fabricator") if one else (None, "ambiguous fabricator" if able else "no fabricator on record")
    return out


# ------------------------------------------------------------------ snapshot
def machine(aid, a, tick):
    health = number(a.get("health"))
    fault = a.get("active_fault") or {}
    sensors = fault.get("sensors") or {}
    return dict(assembly=aid, label=a.get("label"), role=role(a.get("label")), blueprint=a.get("blueprint") or a.get("blueprint_id"),
                units=a.get("unit_count", 1), health=health, state="unknown" if health is None else "wrecked" if health <= WRECK else "active",
                basis="telemetry", battery_kwh=number(a.get("battery_kwh")), power_ratio=number(a.get("last_power_ratio")),
                enabled=(a.get("policy") or {}).get("enabled"), note=a.get("last_output_note"), tick=tick,
                faults=[dict(code=fault["anomaly_code"], since=fault.get("since_tick"), temp=number(sensors.get("bus_temp_k")))]
                if fault.get("anomaly_code") else [])


def from_page(page, node):
    rows = page["assemblies"]
    rows = rows.items() if isinstance(rows, dict) else [(a.get("assembly_id") or a.get("id"), a) for a in rows]
    return [machine(aid, a, page["tick"]) for aid, a in rows if a.get("node_id") == node and not a.get("in_transit")]


def from_receipts(deployed, builds, alarms, obs, issues):
    """Machines on record when only totals were observed. A state is given only where the totals leave no choice."""
    wrecks = {label for _, label in alarms}
    rows = {}
    for r in deployed+builds:
        row = rows.setdefault(r["assembly"], dict(
            assembly=r["assembly"], label=r["label"], role=role(r["label"]), blueprint=r.get("blueprint"), units=0, health=None,
            state="unknown", basis="receipt", battery_kwh=None, power_ratio=None, enabled=None, note=None, tick=None, faults=[]))
        row["units"] += r["units"]
    bad = [r for r in rows.values() if r["label"] in wrecks]
    rest = [r for r in rows.values() if r["label"] not in wrecks]
    if not obs or "units" not in obs:
        return list(rows.values())
    if sum(r["units"] for r in bad) == obs.get("wrecks", 0) and sum(r["units"] for r in rest) == obs["units"]:
        for r in rows.values():
            r.update(state="wrecked" if r in bad else "active", basis="site totals", tick=obs["tick"])
        factories = [r for r in bad if r["role"] in ("parts", "avionics")]
        if len(factories) == 1:                                         # the field describes the one failed factory, nothing else
            factories[0]["battery_kwh"] = number(obs.get("factory_battery_kwh"))
    else:
        issues.append(dict(code="units differ", detail=f"{obs['units']} active and {obs.get('wrecks', 0)} wrecked observed, "
                           f"{sum(r['units'] for r in rest)} and {sum(r['units'] for r in bad)} on record"))
    return list(rows.values())


def build(records):
    now, node, issues = records["now"], records["node"], []
    page, obs = records.get("page"), records.get("observation")
    if page is not None and (node not in page.get("inventories", {}) or type(page.get("tick")) is not int):
        issues.append(dict(code="page unusable", detail="site missing from the page"))
        page = None
    if obs is not None and (obs.get("node") != node or "stock" not in obs):
        obs = None
    light = records.get("light") or {}
    seen = page or obs or {}
    sources = dict(site=source(seen.get("tick"), now), ledger=source(records.get("ledger_tick"), now), light=source(light.get("tick"), now))
    for name, s in sources.items():
        if s["status"] != "ok":
            issues.append(dict(code=f"{name} {s['status']}", detail="" if s["age"] is None else f"{s['age']} ticks"))
    if not seen:
        issues.append(dict(code="no contact", detail="no observation of the site"))
    complete = bool(seen) and not (page or {}).get("has_more")
    if page and page.get("has_more"):
        issues.append(dict(code="page incomplete", detail="counts are lower bounds"))

    deployed, builds, refused, attempts = receipts(records.get("orders") or [], node)
    alarms = [tuple(a) for a in records.get("alarms") or []]
    who = owners(node, records.get("expeditions") or [], deployed, builds, alarms)
    evidence = {}
    for r in deployed+builds:
        evidence.setdefault(r["assembly"], []).append(r["receipt"])
    if page:
        assets = from_page(page, node)
        designs = {b["assembly"]: b["blueprint"] for b in builds}
        for a in assets:                                                 # the page names a design by a number of the server
            a["blueprint"] = designs.get(a["assembly"]) or a["blueprint"]
        known = {}
        for r in deployed+builds:
            known[r["assembly"]] = known.get(r["assembly"], 0)+r["units"]
        for a in assets:
            if a["assembly"] in known and a["units"] != known[a["assembly"]]:
                issues.append(dict(code="units differ", detail=f"{a['label']}: {a['units']} observed, {known[a['assembly']]} on record"))
        if complete:
            for aid in sorted(set(known)-{a["assembly"] for a in assets}, key=str):
                issues.append(dict(code="machine absent", detail=f"{aid} is on record and not on the page"))
    else:
        assets = from_receipts(deployed, builds, alarms, obs, issues)
    for a in assets:
        a["mission"], a["attribution"] = who.get(a["assembly"], (None, "no receipt"))
        a["evidence"] = evidence.get(a["assembly"], [])
        if a["mission"] is None:
            issues.append(dict(code="unattributed", detail=f"{a['label'] or a['assembly']}: {a['attribution']}"))
    assets.sort(key=lambda a: (str(a["label"]), str(a["assembly"])))

    count = lambda rows: {s: sum(a["units"] for a in rows if a["state"] == s) for s in STATES}
    stock = page["inventories"][node] if page else (obs or {}).get("stock") or {}
    missions = []
    for e in records.get("expeditions") or []:
        if e.get("site") != node:
            continue
        own = [a for a in assets if a["mission"] == e["name"]]
        made = [b for b in builds if who.get(b["assembly"], (None,))[0] == e["name"]]
        missions.append(dict(mission=e["name"], rocket=e.get("rocket"), landed=e.get("down"), kits=list(e.get("kits") or []), units=count(own),
                             builds=sum(b["units"] for b in made), last_build=max((b["tick"] for b in made), default=None)))
    observed = count(assets) if page else dict(active=obs["units"], wrecked=obs.get("wrecks"), unknown=0) if obs else dict.fromkeys(STATES)
    out = dict(version=VERSION, node=node, now=now, tick=seen.get("tick"), complete=complete, detail="machines" if page else "totals" if obs else "none",
               sources=sources, light=dict(flux=number(light.get("flux")), change=light.get("change"), tick=light.get("tick")),
               inventory={c: number(q) for c, q in sorted(stock.items())}, inventory_scope="site", units=observed, assets=assets, missions=missions,
               unattributed=count([a for a in assets if a["mission"] is None]), builds=builds, refusals=refused, attempts=attempts,
               planner=records.get("planner") or {}, faults=[f for f in (obs or {}).get("thermal", [])] if not page else [], issues=issues)
    out["input"] = version(out)
    return out


def version(s):
    """Changes when the facts of the site change, not when the clock or the sun moves on."""
    facts = [VERSION, s["node"], s["complete"], s["units"], [[a["assembly"], a["units"], a["state"], a["mission"]] for a in s["assets"]],
             {c: None if q is None else round(q, 1) for c, q in s["inventory"].items()}, [b["receipt"] for b in s["builds"]], s["attempts"]["asked"]]
    return hashlib.sha256(json.dumps(facts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def interval(old, new):
    """Change between two snapshots of equal kind, or (None, reason)."""
    if old["node"] != new["node"] or old["version"] != new["version"]:
        return None, "different site or format"
    if not (old["complete"] and new["complete"]):
        return None, "incomplete observation"
    if old["detail"] != new["detail"]:
        return None, "different level of detail"
    ticks = new["tick"]-old["tick"]
    if ticks <= 0:
        return None, "no time between them"
    if ticks > COMPARABLE:
        return None, f"{ticks} ticks apart"
    both = [c for c, q in new["inventory"].items() if q is not None and old["inventory"].get(c) is not None]
    made = [b for b in new["builds"] if old["tick"] < b["tick"] <= new["tick"]]
    return dict(ticks=ticks, start=old["tick"], end=new["tick"], units=new["units"]["active"]-old["units"]["active"], built=sum(b["units"] for b in made),
                stock_t_per_tick={c: (new["inventory"][c]-old["inventory"][c])/ticks for c in both},
                refused=sum(r["units"] for r in new["refusals"] if old["tick"] < r["tick"] <= new["tick"])), None


# ------------------------------------------------------------------ local caches, read only
def from_ledger(path, node):
    """What the ledger backup says about a site. Opened immutable: nothing can be written."""
    db = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        get = lambda k: next((json.loads(v) for v, in db.execute("select v from kv where k=?", (k,))), None)
        orders = [[k, t, s, json.loads(a), json.loads(r) if r else None] for k, t, s, a, r in db.execute(
            "select key,tick,state,actions,receipts from orders where planner='mine' and key like ? order by tick,rowid", (f"mine-{node}-%",))]
        alarms = {}
        for t, text in db.execute("select tick,reason from notes where planner='mine' and verdict='alarm' and reason like ?", (f"{node}: % is a wreck",)):
            label = text[len(node)+2:-len(" is a wreck")]
            alarms[label] = min(t, alarms.get(label, t))
        memory = get(f"mine:{node}:memory") or {}
        fields = ("name", "rocket", "kits", "site", "down", "abandoned", "lost")
        return dict(ledger_tick=db.execute("select max(tick) from history").fetchone()[0], orders=orders, alarms=[[t, x] for x, t in alarms.items()],
                    expeditions=[{k: e[k] for k in fields if k in e} for e in get("expeditions") or []],
                    planner=dict(look=get(f"mine:{node}:tick"), order=memory.get("sent_tick"), cap_seen=memory.get("cap_seen") or []))
    finally:
        db.close()


def collect(directory, ledger, node="malapert_ridge"):
    load = lambda name: json.loads((directory/name).read_text()) if (directory/name).exists() else None
    obs, cat, page = load("mission-observation.json"), load("catalog.json"), load("site-page.json")
    if obs and obs.get("node") == node and obs.get("machines"):             # the watcher kept every machine of a complete page
        page = dict(tick=obs["tick"], has_more=False, inventories={node: obs["inventory"]}, assemblies=obs["machines"])
    records = dict(node=node, observation=obs, page=page if page and node in page.get("inventories", {}) else None)
    if ledger:
        records.update(from_ledger(ledger, node))
    here = next((n for n in (cat or {}).get("nodes", []) if n["id"] == node), None)
    if here:
        records["light"] = dict(tick=cat["tick"], flux=here.get("solar_flux"), change=here.get("ticks_to_lighting_change"))
    ticks = [t for t in ((obs or {}).get("tick"), (page or {}).get("tick"), (cat or {}).get("tick"), records.get("ledger_tick")) if type(t) is int]
    if not ticks:
        raise ValueError("no local record of the site")
    if records["page"] and obs and obs["tick"] > page["tick"]+ALIGNED:
        records["page"] = None                                          # an old page must not hide a newer count
    return dict(records, now=max(ticks))


if __name__ == "__main__":
    from tools import build_audit
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=root/"data/industry")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--node", default="malapert_ridge")
    args = parser.parse_args()
    print(json.dumps(build(collect(args.data, args.ledger or build_audit.latest(), args.node)), indent=2, allow_nan=False))
