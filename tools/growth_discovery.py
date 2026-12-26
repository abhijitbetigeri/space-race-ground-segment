"""Offline rival growth and refinery experiments. No orders, live client or paid requests."""
import argparse
from contextlib import closing
from functools import lru_cache
import json
import math
from pathlib import Path
import sqlite3
from statistics import median

from company import longevity
from tools import build_audit, material_balance as lp, race_intel

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/industry"
BASE = ("smelt_regolith", "refine_rare_earths", "fabricate_parts",
        "fabricate_avionics", "alloy_niobium_nozzles")
XENON = "distill_xenon"
CARBONYL = "carbonyl_pgm_refining"
BANK = {"frame_static": 1, "solar_array": 8, "radiator": 1, "battery_bank": 3}
ORES = ("metals", "rare_earths", "regolith", "silicon", "pgms", "thorium_isotopes")


def segments(rows, company, max_gap=60):
    """Split missing samples, counter resets and gaps. Never interpolate a mining burst."""
    run = []
    for tick, scores in rows:
        entry = scores.get(company, {})
        b, p = entry.get("belt"), entry.get("physical")
        valid = all(isinstance(x, (int, float)) and math.isfinite(x) and x >= 0 for x in (b, p))
        if not valid or (run and (not 0 < tick-run[-1][0] <= max_gap or b < run[-1][1])):
            if run:
                yield run
            run = []
        if valid:
            run.append((tick, b, p))
    if run:
        yield run


def episodes(rows, company, horizon=500, cutoff=100_000):
    """Non-overlapping runs of >0.5 t/tick, joining pauses up to 150 ticks."""
    events = []
    for samples in segments(rows, company):
        runs = []
        for i, (a, b) in enumerate(zip(samples, samples[1:])):
            if b[1]-a[1] <= .5*(b[0]-a[0]):
                continue
            if runs and a[0]-samples[runs[-1][1]][0] <= 150:
                runs[-1][1] = i+1
            else:
                runs.append([i, i+1])
        for i, j in runs:
            start, end = samples[i], samples[j]
            tonnes = end[1]-start[1]
            if tonnes < cutoff:
                continue
            gain = end[2]-start[2]
            row = dict(start=start[0], end=end[0], tonnes=round(tonnes),
                       physical_gain=round(gain), usd_per_t=round(gain/tonnes),
                       tonnes_per_tick=round(tonnes/(end[0]-start[0]), 1),
                       quiet_end=None, post_change=None, retained_usd_per_t=None)
            for t, mined, value in samples[j+1:]:
                if mined-end[1] > .001*tonnes:
                    break
                if t-end[0] >= horizon:
                    row.update(quiet_end=t, post_change=round(value-end[2]),
                               retained_usd_per_t=round((value-start[2])/tonnes))
                    break
            events.append(row)
    return events


def competitors(db_path, ranks, us):
    latest = race_intel.observations(ranks)
    tick = ranks["tick"]
    with closing(sqlite3.connect(db_path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = [(t, json.loads(raw)) for t, raw in db.execute(
            "select tick,scores from standings where tick<? order by tick", (tick,))]
    last = rows[-1][0] if rows else None
    rows.append((tick, latest))
    output = []
    for key, company in sorted(latest.items(), key=lambda pair: pair[1]["rank"]):
        if company["rank"] > 5 and key != us:
            continue
        waves = episodes(rows, key)
        quiet = [r["retained_usd_per_t"] for r in waves if r["quiet_end"] is not None]
        output.append(dict(name=company["name"], rank=company["rank"], nev=round(company["nev"]),
                           waves=waves, quiet_count=len(quiet),
                           median_retained=median(quiet) if quiet else None))
    return last, output


def recipe_trial(ores, records, modules, recipes, budgets=None, dug=None, reserve=0, *, parts_only=0):
    """Keep processor and fabricator work separate. Heat/power are proxy loads per batch."""
    weights = {}
    for key in recipes:
        rec = records[key]
        if rec["requires_co2_atmosphere"] or rec["vibration_sensitive"]:
            raise ValueError("invalid surface recipe")
        module = rec["required_module"]
        for metric in ("energy_multiplier", "heat_multiplier"):
            weights.setdefault(module+"_"+metric, {})["run", key] = rec[metric]
    limits = [(weight, budgets[k]) for k, weight in weights.items()] if budgets is not None else []
    # Reserve parts AND avionics before depletion. Charge the materials, not extra appraisal.
    design = BANK
    if not 0 <= reserve <= longevity.REPAIR_MOST or not 0 <= parts_only <= 1:
        raise ValueError("unsupported reserve")
    if reserve or parts_only:
        bill = lp.bom(BANK, modules)
        spares = {field: 0.0 for field in lp.BOM.values()}
        spares.update(import_cost=0, fab_parts_t=(longevity.REPAIR_PARTS*reserve+parts_only)*bill["structural_parts"],
                      fab_avionics_t=longevity.REPAIR_AVIONICS*reserve*bill["avionics"])
        design = dict(BANK, spares=1)
        modules = dict(modules, spares=spares)
    solution = lp.balance(ores, {"bank": design}, recipes, None, dug, None, .88,
                          modules=modules, records=records, limits=limits)
    amounts = solution["x"]
    load = {k: sum(v*amounts.get(var, 0) for var, v in w.items()) for k, w in weights.items()}
    return dict(gross_usd=round(solution["value"]), extracted_t=solution["dug"],
                loads=load, recipes={r: round(amounts.get(("run", r), 0), 2) for r in recipes})


def experiment(body, records, modules):
    raw = body["commodity_reserves_t"]
    ores = {k: float(raw[k]) for k in ORES if k in raw}
    if not all(math.isfinite(q) and q >= 0 for q in ores.values()):
        raise ValueError("invalid reserves")
    eligible = body.get("spectral_class") == "M" and ores.get("pgms", 0) > 0
    extras = (XENON, CARBONYL) if eligible else (XENON,)
    baseline = recipe_trial(ores, records, modules, BASE)
    trials = {}
    for name, scale in (("matched", 1), ("extra_25", 1.25), ("unlimited", None)):
        budget = None if scale is None else {k: scale*q for k, q in baseline["loads"].items()}
        trials[name] = recipe_trial(ores, records, modules, BASE+extras, budget)
    gain = {k: v["gross_usd"]-baseline["gross_usd"] for k, v in trials.items()}
    # Matched extraction, processor and fabrication budgets, with each supply policy
    # planned before wear. No credit for unused spares or for more than one repair.
    paired = {}
    for name, recipes in (("existing", BASE), ("byproducts", BASE+extras)):
        paired[name] = {}
        for loss in (0, .10, .25):
            run = recipe_trial(ores, records, modules, recipes, baseline["loads"],
                               baseline["extracted_t"], loss)
            paired[name][str(loss)] = run["gross_usd"]
    # One uniform wear event. Compare paired reserves to the same recipes without
    # guaranteed spares. A real controller may repair with salvage or leftover stock.
    recovery = {}
    for name, plans in paired.items():
        recovery[name] = {}
        for loss in (.10, .25):
            full = plans[str(loss)]
            unprotected = plans["0"]
            recovery[name][str(loss)] = dict(
                gain_vs_no_repair=round(full - unprotected*(1-loss)),
                minimum_fraction_repaired=(
                    round((unprotected-full)*(1-loss)/(loss*full), 4) if full else None))
    return dict(base=baseline, trials=trials, gain=gain, matched_spares=paired,
                repair_sensitivity=recovery)


@lru_cache(maxsize=1)
def screen(catalog_inputs, scan):
    modules, recipes = json.loads(catalog_inputs)
    records = {r["id"]: r for r in recipes}
    mods = {m["kind"]: m for m in modules}
    found, used = json.loads(scan)
    results = []
    for name, body in sorted(found.items()):
        if name in used or not name.startswith("ast_"):
            continue
        raw = body.get("commodity_reserves_t") or {}
        if not raw.get("rare_earths") or not (raw.get("thorium_isotopes") or
                (body.get("spectral_class") == "M" and raw.get("pgms") and raw.get("regolith"))):
            continue
        trial = experiment(body, records, mods)
        results.append(dict(body=name, **trial))
    return sorted(results, key=lambda x: x["gain"]["matched"], reverse=True)


def discover(directory, ledger=None, ranks=None, catalog=None):
    if ledger is None:
        ledger = build_audit.latest()
    ranks = ranks or json.loads((directory/"ranks.json").read_text())
    catalog = catalog or json.loads((directory/"catalog.json").read_text())
    us = json.loads((ROOT/"company/config.json").read_text())["company_id"]
    last, rivals = competitors(directory/"decisions.db", ranks, us)
    with closing(sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        row = db.execute("select v from kv where k='belt_scan:nea-low'").fetchone()
        if not row:
            raise ValueError("missing belt scan")
        scan = json.loads(row[0])
        used = sorted({k.split(":")[2] for (k,) in db.execute(
            "select k from kv where k like 'mine:site:ast%:memory'")})
    inputs = json.dumps([catalog["modules"], catalog["recipes"]], sort_keys=True)
    results = screen(inputs, json.dumps([scan["found"], used], sort_keys=True))
    if ranks["tick"] < scan["at"] or abs(catalog["tick"]-ranks["tick"]) > 60:
        raise ValueError("refresh the leaderboard and catalog before comparing")
    return dict(decision="hold", approved_usd=0, tick=ranks["tick"], history_before=last,
                history_gap=last is None or ranks["tick"]-last > 60,
                scan_age_ticks=ranks["tick"]-scan["at"],
                catalog_tick=catalog["tick"], scan_tick=scan["at"], excluded_mines=used,
                warning="Historical scans. Continuous gross material ceilings only. No flight, startup, wear or timing check.",
                competitors=rivals, candidates=results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("ledger", "catalog", "ranks"):
        p.add_argument("--"+key, type=Path)
    p.add_argument("--directory", type=Path, default=DATA)
    args = p.parse_args()
    def read(path):
        return json.loads(path.read_text()) if path else None
    report = discover(args.directory, args.ledger, read(args.ranks), read(args.catalog))
    print(json.dumps(report, indent=2, allow_nan=False))
