"""Read-only portfolio research from the local watcher. Never approves or dispatches."""
import argparse
from collections import Counter
from contextlib import closing
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
import sqlite3
from statistics import median
import time

from company import bodies, depot, fuel, longevity, mine, routes
from tools import build_audit, growth_discovery as growth, prospect, recovery_audit

TARGET_T = 10_000_000
TARGET_RATE = 5500
BASE_PARTS = .04
GRID = 50
RAMP = 480  # first point of prospect.EARLY, not a measured startup on new bodies


def extras(body):
    raw = body["commodity_reserves_t"]
    carbonyl = body.get("spectral_class") == "M" and raw.get("pgms", 0) > 0
    return (growth.XENON, growth.CARBONYL) if carbonyl else (growth.XENON,)


def compare(body, records, modules, cap=None):
    """Compare equal raw reserves and work limits. Baseline gets all avionics for repairs free."""
    raw = body["commodity_reserves_t"]
    ores = {k: float(raw[k]) for k in growth.ORES if k in raw}
    if any(not math.isfinite(x) or x < 0 for x in ores.values()):
        raise ValueError("bad ore quantity")
    base = growth.recipe_trial(ores, records, modules, growth.BASE, dug=cap)
    results = {}
    for name, scale in (("matched", 1), ("extra_25", 1.25)):
        limits = {k: q*scale for k, q in base["loads"].items()}
        old = growth.recipe_trial(ores, records, modules, growth.BASE, limits, cap, parts_only=BASE_PARTS)
        cases = {}
        for wear in (.10, .25):
            # A single wear event, the same convention used for the historical estimates.
            old_value = old["gross_usd"] * (1-wear+min(wear, BASE_PARTS/longevity.REPAIR_PARTS))
            trial = growth.recipe_trial(ores, records, modules, growth.BASE+extras(body), limits, cap, wear)
            full, tonnes = trial["gross_usd"], trial["extracted_t"]
            half = full*(1-wear/2)
            crossover = (old_value/full-(1-wear))/wear if full else None
            cases[str(wear)] = dict(
                baseline=round(old_value), full=full, half=round(half), delta_full=round(full-old_value),
                delta_half=round(half-old_value), no_damage_delta=full-old["gross_usd"],
                break_even_completion=round(max(0, crossover), 4) if crossover is not None else None,
                extracted_t=round(tonnes), gross_per_t=round(full/tonnes) if tonnes else None,
                half_per_t=round(half/tonnes) if tonnes else None, recipes=trial["recipes"])
        results[name] = cases
    return results


def audit(db, tick, span=2000):
    """Only count aligned asteroid repair receipts. Success cannot establish unmet demand."""
    totals = dict(restored=0, rejected=0, unknown=0, unmatched_batches=0, reasons=Counter())
    for state, actions, replies in db.execute("""
        SELECT state,actions,receipts FROM orders WHERE tick BETWEEN ? AND ?
        AND reason LIKE 'site:ast\\_%' ESCAPE '\\' AND actions LIKE '%repair_assembly%'
        """, (tick-span+1, tick)):
        batch, received = json.loads(actions), json.loads(replies or "[]")
        if state not in ("done", "failed") or len(batch) != len(received):
            totals["unmatched_batches"] += 1
            continue
        for act, r in zip(batch, received):
            if act.get("kind") != "repair_assembly":
                continue
            if r.get("ok") is False:
                totals["rejected"] += 1
                text = r.get("summary") or ""
                reason = next((k for k in ("structural_parts", "avionics", "power", "wreck") if k in text), "other")
                totals["reasons"][reason] += 1
            elif (r.get("ok") is True and type(r.get("tick")) is int
                  and tick-span < r["tick"] <= tick and recovery_audit.RESTORED.search(r.get("summary") or "")):
                totals["restored"] += 1
            else:
                totals["unknown"] += 1
    return totals


def flights(known, name, now, end, template):
    """One candidate per sampled departure, with the last carrier's payload and fuel rules."""
    spec = dict(template, dest=name, body=name)
    payload = mine.SEED_KIT["mass_t"] + sum(spec["cargo"].values())
    start = now + prospect.PREPARE + prospect.HOLD
    times = range(math.ceil(start/GRID)*GRID, end-RAMP, GRID)
    lo, hi, step = spec["tof_hours"]
    best = {}
    for dv, dep, hours in routes.table(known, spec["from"], name, times, range(lo, hi+1, step)):
        arrival = routes.arrival(dep, hours)
        if (arrival+RAMP >= end or prospect.hull(arrival-dep) < prospect.HULL_LEAST
                or not routes.fits(spec, payload, dv) or not routes.lands(spec, payload, hours)
                or not routes.keeps(spec, payload, dv, hours)):
            continue
        empty = {"lh2": 0, "lox": 0}
        plan = fuel.plan(payload, True, dv, 60, empty, empty, **routes.terms(spec))
        n = depot.trips(plan.short, spec["cargo"])
        if plan.state != "supply" or n > spec["max_tankers"]:
            continue
        if dep not in best or arrival < best[dep]["lands"]:
            best[dep] = dict(body=name, prepare=dep-prospect.HOLD-prospect.PREPARE, depart=dep,
                             lands=arrival, dv=round(dv, 3), tankers=n)
    return list(best.values())


def schedule(options, goal=TARGET_T):
    """Conservative serial shortlist. One body once, no overlap through landing."""
    selected, used = [], set()
    for row in sorted(options, key=lambda x: (-x["tonnes"], x["lands"], x["body"])):
        if not row["eligible"] or row["body"] in used:
            continue
        if any(row["prepare"] <= x["lands"] and x["prepare"] <= row["lands"] for x in selected):
            continue
        selected.append(row)
        used.add(row["body"])
        if sum(x["tonnes"] for x in selected) >= goal:
            break
    return sorted(selected, key=lambda x: x["prepare"])


def analyze(directory, ledger, *, rolling=False):
    data = json.loads((directory/"growth-discovery.json").read_text())
    ranks = json.loads((directory/"ranks.json").read_text())
    cat = json.loads((directory/"catalog.json").read_text())
    cfg = json.loads((growth.ROOT/"company/config.json").read_text())
    tick = data["tick"]
    if tick != ranks["tick"] or data["catalog_tick"] != cat["tick"]:
        raise ValueError("wait for a consistent watcher snapshot")
    end = ranks["epoch_start_tick"] + ranks["epoch_length_ticks"]
    if not ranks["epoch_start_tick"] <= tick < end:
        raise ValueError("invalid epoch")
    if rolling:
        end = tick + ranks["epoch_length_ticks"]
    with closing(sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        scan = json.loads(db.execute("SELECT v FROM kv WHERE k='belt_scan:nea-low'").fetchone()[0])
        cutoff = db.execute("SELECT max(tick) FROM orders WHERE tick<=?", (tick,)).fetchone()[0]
        repairs = audit(db, cutoff) if cutoff is not None else None
    if scan["at"] != data["scan_tick"]:
        raise ValueError("scan changed since discovery")
    templates = [m for m in cfg["expeditions"] if m.get("dest","").startswith("ast_")]
    template = templates[-1]
    excluded = set(data["excluded_mines"]) | {m["dest"] for m in templates}
    known = {n["id"]: n for n in cat["nodes"]}
    records = {r["id"]: r for r in cat["recipes"]}
    modules = {m["kind"]: m for m in cat["modules"]}
    us = next(r["score"] for r in ranks["leaderboard"] if r["score"]["company_id"] == cfg["company_id"])
    own = next(r for r in data["competitors"] if r["name"] == us["name"])
    rates = [r["tonnes_per_tick"] for r in own["waves"]]
    rate = median(rates) if rates else None
    trials, options, screened = {}, [], 0
    byproducts = {r["body"] for r in data["candidates"]}
    for name, body in sorted(scan["found"].items()):
        raw = body.get("commodity_reserves_t") or {}
        if (name in excluded or not name.startswith("ast_") or not raw.get("rare_earths")
                or not body.get("orbital_elements") or sum(raw.get(k,0) for k in growth.ORES) < 100_000):
            continue
        screened += 1
        known[name] = bodies.node(dict(body, id=name))
        paths = flights(known, name, tick, end, template)
        if not paths and name not in byproducts:
            continue
        trials[name] = compare(body, records, modules)
        # Keep a later alternative for conflicts, evaluated with its own shorter horizon.
        for flight in sorted(paths, key=lambda f: f["lands"]):
            if not rate:
                break
            active = end-flight["lands"]-RAMP
            cap = rate*active
            full_trial = trials[name]["matched"]["0.25"]
            if cap >= sum(raw.get(k, 0) for k in growth.ORES):
                case = full_trial
            else:
                case = compare(body, records, modules, cap)["matched"]["0.25"]
            health = prospect.retained(body["orbital_elements"], flight["lands"], end, hard=True)
            reasons = []
            if not raw.get("regolith"):
                reasons.append("zero-regolith startup unverified")
            if health < .75:
                reasons.append("forecast wear exceeds single repair")
            if case["half_per_t"] is None or case["half_per_t"] < TARGET_RATE:
                reasons.append("below efficiency target")
            if case["delta_half"] < 0:
                reasons.append("underperforms baseline at half restoration")
            options.append(dict(flight, tonnes=case["extracted_t"], half_per_t=case["half_per_t"],
                                delta_half=case["delta_half"], eligible=not reasons, issues=reasons))
    shortlisted_bodies = {r["body"] for r in options}
    best_tonnes = sum(max(r["tonnes"] for r in options if r["body"] == name)
                      for name in shortlisted_bodies)
    shortlist = schedule(options)
    potential = sum(s["tonnes"] for s in shortlist)
    return dict(tick=tick, end=end, rolling=rolling, decision="hold", approved_usd=0, template=template["name"],
                scan_tick=scan["at"], ledger_cutoff=cutoff, repairs=repairs, screened=screened,
                assumed_t_per_tick=rate, target_t=TARGET_T, target_usd_per_t=TARGET_RATE,
                measured_median_usd_per_t=own["median_retained"], potential_t=potential,
                remaining_t=max(0, TARGET_T-potential), shortlisted=shortlist,
                bodies_with_routes=len(shortlisted_bodies), tonnes_before_conflicts_and_filters=best_tonnes,
                exclusions=Counter(reason for row in options for reason in row["issues"]),
                observed_repair_successes_are_not_coverage=True, confirmed_t=None,
                sampled_flights=options, trials=trials,
                warning="Historical reserves, sampled serial routes and gross hardware scenarios. No confirmed tonnage, spend or dispatch.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=growth.DATA)
    parser.add_argument("--ledger", type=Path)
    horizons = parser.add_mutually_exclusive_group()
    horizons.add_argument("--rolling", action="store_true", help="one full epoch ahead from the observation")
    horizons.add_argument("--both", action="store_true", help="current epoch and one full epoch ahead")
    parser.add_argument("--watch", type=int, help="poll local snapshots every N seconds")
    args = parser.parse_args()
    if args.watch is not None and args.watch < 30:
        parser.error("poll interval must be at least 30 seconds")
    last = None
    while True:
        try:
            tick = json.loads((args.directory/"growth-discovery.json").read_text())["tick"]
            if tick != last:
                ledger = args.ledger or build_audit.latest()
                for rolling in ((False, True) if args.both else (args.rolling,)):
                    report = analyze(args.directory, ledger, rolling=rolling)
                    if report["tick"] != tick:
                        raise ValueError("inconsistent ticks")
                    path = args.directory/("retained-rolling.json" if rolling else "retained-growth.json")
                    text = json.dumps(report, allow_nan=False, indent=2)
                    with NamedTemporaryFile(dir=args.directory, mode="w", delete=False) as tmp:
                        tmp.write(text)
                    Path(tmp.name).replace(path)
                    print(path.name, tick, report["screened"], "bodies", report["potential_t"], "t", flush=True)
                last = tick
        except Exception as exc:
            if not args.watch:
                raise
            print("Retained growth unavailable", type(exc).__name__, flush=True)
        if not args.watch:
            return
        time.sleep(args.watch)


if __name__ == "__main__":
    main()
