"""Fit the mine simulator to one recorded run and test it on ticks it has not seen. Offline, deterministic.

    python -m tools.mine_calibration            read the local caches, write data/industry/mine-calibration.json
    python -m tools.mine_calibration --run X    calibrate a saved run

The fit sees only records up to the split, which is fixed in advance at one and a half light cycles. Its
parameters are then frozen (`frozen_ground`) and everything in `errors` comes from later ticks. `ground` is a
second fit on the whole record, for planning; it is never used to claim accuracy.

The simulator digs both ores without limit unless told otherwise, and the size of a deposit cannot be seen
before it runs out. A fit window that ends earlier therefore leaves `regolith_t` open.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from statistics import mean, stdev

from company import mine as planner
from tools import build_audit, world_state

VERSION = 1
CYCLE, LIT = 82, 54
SPLIT = CYCLE*3//2
LATER = CYCLE*5//2                       # second, later split: reported only, it does not decide the verdict
CLAIM_NIGHT = 28                         # dark ticks the unseen period must hold
WORKERS = 3
ORE, RARE, LOOKS = (1., 1.3, 1.6, 2., 2.5, 3.2, 4.), (1., 3., 6., 9., 12.), (1, 2)
RESERVES = (1900., 2000., 2100., 2200., 2300., 2400.)
SMELT, REFINE = dict(ore=3.2, metals=1.1, silicon=.55), dict(ore=1.6, metals=.3, out=.48)
PARTS, AVIONICS = dict(metals=1.4, silicon=.3, out=1.25), dict(metals=.3, silicon=.8, rare=.35, out=.65)
FULL_REFINED, FULL_RARE = .10, .20       # shares of the store at which the site program stops refining, and leaves rare ore alone
HULL = re.compile(r"\+([\d.]+)t (metals|structural_parts)")


def lit(run, tick):
    return (run["phase"]+tick) % CYCLE < LIT


def listed(design):
    from tools import mine as sim
    from collections import Counter
    return sim.Blueprint(design, **Counter(planner.BLUEPRINTS[design]["modules"])).cost


def units_at(run, tick):
    return sum(n for t, _, n in run["builds"] if t <= tick)


def last_tick(run):
    return max([run["ledger"]]+[o["tick"] for o in run["observations"]])


# ------------------------------------------------------------------ simulation, kept per process
_RUNS = {}


def _one(job):
    from tools import mine_replay
    kwargs, ticks, heard = json.loads(job)
    r = mine_replay.replay(to_ground(kwargs), ticks, marks=range(1, ticks+1), heard=ticks if heard is None else heard)
    return dict(series=r["series"], books=[[p["listed"], p["stock_usd"], p["inventory"], p["mined"]] for p in r["marks"].values()])


def simulate(grounds, ticks, heard=0):
    """Runs do not depend on what was observed, so each is made once however many records it is compared with."""
    jobs = [json.dumps([g, ticks, heard], sort_keys=True) for g in grounds]
    new = [j for j in dict.fromkeys(jobs) if j not in _RUNS]
    if len(new) > 4:
        with ProcessPoolExecutor(max_workers=WORKERS) as pool:
            _RUNS.update(zip(new, pool.map(_one, new, chunksize=4)))
    else:
        _RUNS.update((j, _one(j)) for j in new)
    return [_RUNS[j] for j in jobs]


def to_ground(kwargs):
    from tools import mine_replay
    kw = {k: tuple((c, q) for c, q in sorted(v.items())) if isinstance(v, dict) else math.inf if v is None else v for k, v in kwargs.items()}
    return mine_replay.Ground(**kw)


def ground_of(calibration):
    return to_ground(calibration["ground"])


def start(run):
    """What was known at landing. None is a deposit without a known limit."""
    return dict(phase=run["phase"], regolith=run["grades"]["regolith"], rare=run["grades"]["rare_earths"], cargo=run["cargo"],
                stock=run["stock"], hull=run["hull"], regolith_t=None, rare_t=None, shared_t=None)


# ------------------------------------------------------------------ fit
def rmse(errors):
    return math.sqrt(mean(e*e for e in errors)) if errors else None


def stock_errors(run, books, a, b):
    out = []
    for o in run["observations"]:
        if a < o["tick"] <= b:
            out += [abs(q-books[o["tick"]-1][2].get(c, 0.)) for c, q in o["stock"].items() if q is not None]
    return out


def fit(run, until):
    """Digging rates and the pace of the planner, from builds up to `until` and nothing later."""
    seen = [units_at(run, t) for t in range(1, until+1)]
    grid = [dict(start(run), ore_yield=o, rare_yield=r, cycle=c) for o in ORE for r in RARE for c in LOOKS]
    rows = []
    for g, r in zip(grid, simulate(grid, until, run.get("heard"))):
        stock = stock_errors(run, r["books"], 0, until)
        rows.append((rmse([m-u for m, u in zip(r["series"], seen)])+(mean(stock)/50 if stock else 0.), g))
    rows.sort(key=lambda x: (round(x[0], 9), x[1]["ore_yield"], x[1]["rare_yield"], x[1]["cycle"]))
    best = rows[0][0]
    near = [g for e, g in rows if e <= 1.1*best+1e-9]
    return rows[0][1], best, {k: [min(g[k] for g in near), max(g[k] for g in near)] for k in ("ore_yield", "rare_yield", "cycle")}


def fit_reserve(run, frozen):
    """All records. The deposit shows in the stop of growth and in the stock left behind. Not validated by anything."""
    end = last_tick(run)
    near = lambda grid, x: [g for g in grid if abs(grid.index(g)-grid.index(x)) <= 1]
    grid = [dict(frozen, ore_yield=o, rare_yield=r, regolith_t=q) for o in near(ORE, frozen["ore_yield"]) for r in RARE[1:] for q in RESERVES]
    seen = [units_at(run, t) for t in range(1, end+1)]
    rows = []
    for g, r in zip(grid, simulate(grid, end, run.get("heard"))):
        stock = stock_errors(run, r["books"], 0, end)
        units = rmse([m-u for m, u in zip(r["series"], seen)])
        rows.append((units+(mean(stock)/50 if stock else 0.), units, mean(stock) if stock else None, g))
    rows.sort(key=lambda x: (round(x[0], 9), x[3]["regolith_t"], x[3]["ore_yield"], x[3]["rare_yield"]))
    close = [g["regolith_t"] for e, _, _, g in rows if e <= 1.1*rows[0][0]]
    return rows[0][3], dict(units_rmse=rows[0][1], stock_mae_t=rows[0][2], regolith_t=[min(close), max(close)])


# ------------------------------------------------------------------ measurements
def ore_balance(run):
    """Ore that must have been dug to make what was built and what is left. Recipes of the catalogue, no losses."""
    full = [o for o in run["observations"] if all(o["stock"].get(c) is not None for c in ("metals", "structural_parts", "avionics", "refined_rare", "regolith", "rare_earths"))]
    if not full:
        return None
    o = full[-1]
    left, came = o["stock"], {c: sum(x.get(c, 0.) for x in (run["cargo"], run["hull"], run["stock"])) for c in ("metals", "structural_parts", "avionics", "silicon")}
    used = {c: sum(n*planner.BLUEPRINTS[d]["bom"][c] for t, d, n in run["builds"] if t <= o["tick"] and d not in run["kits"]) for c in ("structural_parts", "avionics")}
    parts, avionics = [(used[c]+left[c]-came[c])/r["out"] for c, r in (("structural_parts", PARTS), ("avionics", AVIONICS))]
    refined = (left["refined_rare"]+AVIONICS["rare"]*avionics)/REFINE["out"]
    metals = (left["metals"]+PARTS["metals"]*parts+AVIONICS["metals"]*avionics-REFINE["metals"]*refined-came["metals"])/SMELT["metals"]
    silicon = (PARTS["silicon"]*parts+AVIONICS["silicon"]*avionics-came["silicon"])/SMELT["silicon"]
    store = 32.+sum(n*_store(d) for t, d, n in run["builds"] if t <= o["tick"])
    known = sum(q for q in left.values() if q)
    return dict(tick=o["tick"], regolith_from_metals_t=round(SMELT["ore"]*metals+left["regolith"], 1), regolith_from_silicon_t=round(SMELT["ore"]*silicon+left["regolith"], 1),
                rare_earths_t=round(REFINE["ore"]*refined+left["rare_earths"], 1), store_t=store, store_used_share=round(known/store, 3),
                refining_stopped_by_program=left["refined_rare"] >= FULL_REFINED*store, rare_digging_stopped_by_program=left["rare_earths"] >= FULL_RARE*store,
                note="Lower bounds: vented material, onboard repairs and unmeasured silicon would add to them.")


def _store(design):
    from tools import mine as sim
    from collections import Counter
    return sim.Blueprint(design, **Counter(planner.BLUEPRINTS[design]["modules"])).store


def credit(run, until=None):
    """Score gained per dollar of list price built, against intervals of the same record in which nothing was built."""
    rows = [r for r in run["appraisal"] if until is None or r[0] <= until]
    steps = []
    for (a, x), (b, y) in zip(rows, rows[1:]):
        if 0 < b-a <= world_state.COMPARABLE:
            steps.append((a, b, y-x, sum(n*listed(d) for t, d, n in run["builds"] if a < t <= b)))
    quiet = [d/(b-a) for a, b, d, value in steps if not value and not (a < 0 <= b)]
    active = [(b-a, d, value) for a, b, d, value in steps if value]
    if len(quiet) < 3 or not active:
        return dict(value=None, low=None, high=None, status="unresolved", isolated=False)
    base, noise = mean(quiet), stdev(quiet)
    square = sum(v*v for _, _, v in active)
    value = sum((d-base*n)*v for n, d, v in active)/square
    error = noise*math.sqrt(sum((n*v)**2 for n, _, v in active))/square
    ratios = [(d-base*n)/v for n, d, v in active]
    total = sum(v for _, _, v in active)
    return dict(value=round(value, 3), low=round(value-2*error, 3), high=round(value+2*error, 3), status="measured, not isolated", isolated=False,
                over_the_whole_run=round(sum(d-base*n for n, d, _ in active)/total, 3), interval_ratios=[round(min(ratios), 3), round(max(ratios), 3)],
                intervals=len(active), control_intervals=len(quiet), control_usd_per_tick=round(base), control_spread_usd_per_tick=round(noise), listed_usd=round(total))


# ------------------------------------------------------------------ test on later ticks
def appraised(run, tick):
    """Last reading at or before a tick."""
    rows = [r for r in run["appraisal"] if r[0] <= tick]
    return rows[-1] if rows else None


def forecast(run, frozen, split):
    """Frozen model and unchanged rate against everything after the split."""
    end = last_tick(run)
    r = simulate([frozen], end, run.get("heard"))[0]
    books, series = r["books"], r["series"]
    ticks = range(split+1, end+1)
    seen = {t: units_at(run, t) for t in ticks}
    rate, now = units_at(run, split)/split, units_at(run, split)
    model, flat = dict(units=rmse([series[t-1]-seen[t] for t in ticks])), dict(units=rmse([now+rate*(t-split)-seen[t] for t in ticks]))

    stock = stock_errors(run, books, split, end)
    model["stock"] = mean(stock) if stock else None
    before = [o for o in run["observations"] if o["tick"] <= split and any(q is not None for q in o["stock"].values())]
    flat["stock"] = None
    if len(before) > 1 and stock:
        a, b = before[0], before[-1]
        errors = [abs(b["stock"][c]+(b["stock"][c]-a["stock"][c])/(b["tick"]-a["tick"])*(o["tick"]-b["tick"])-q) for o in run["observations"] if o["tick"] > split
                  for c, q in o["stock"].items() if q is not None and a["stock"].get(c) is not None and b["stock"].get(c) is not None]
        flat["stock"] = mean(errors) if errors else None

    model["nev"] = flat["nev"] = None
    score, base = credit(run, split), appraised(run, split)
    first = appraised(run, 0)
    later = [x for x in run["appraisal"] if x[0] > split]
    if score["value"] is not None and base and first and base[0] > first[0] and later:
        at = lambda t: score["value"]*books[t-1][0]+books[t-1][1]
        drift, pace = score["control_usd_per_tick"], (base[1]-first[1])/(base[0]-first[0])
        model["nev"] = rmse([at(t)-at(base[0])+drift*(t-base[0])-(x-base[1]) for t, x in later if t <= end])
        flat["nev"] = rmse([pace*(t-base[0])-(x-base[1]) for t, x in later if t <= end])
    clean = lambda d: {k: None if v is None else round(v, 2) for k, v in d.items()}
    return clean(model), clean(flat), dict(units_forecast=series[end-1], units_unchanged_rate=round(now+rate*(end-split), 1), units_seen=units_at(run, end),
                                           regolith_dug_t=round(books[-1][3].get("regolith", 0.)), lit_ticks=sum(lit(run, t) for t in ticks), dark_ticks=sum(not lit(run, t) for t in ticks))


def ran_out(run):
    """Two readings without regolith, daylight between them, and nothing else moving. One zero is only a moment."""
    rows = [o for o in run["observations"] if o["stock"].get("regolith") is not None]
    if len(rows) < 2:
        return False
    a, b = rows[-2:]
    return (a["stock"]["regolith"] == b["stock"]["regolith"] == 0 and any(lit(run, t) for t in range(a["tick"]+1, b["tick"]+1))
            and all(q == a["stock"].get(c) for c, q in b["stock"].items()))


def beats(model, flat):
    return all(model[k] is not None and flat[k] is not None and model[k] < flat[k] for k in ("units", "stock", "nev"))


def calibrate(run, split=SPLIT):
    end = last_tick(run)
    if run["version"] != VERSION or end <= split:
        raise ValueError("no records after the split")
    frozen, loss, spread = fit(run, split)
    model, flat, outcome = forecast(run, frozen, split)
    ground, whole = fit_reserve(run, frozen)
    balance, score = ore_balance(run), credit(run)
    unresolved = [f"{o['units']} units observed at tick {o['tick']}, {units_at(run, o['tick'])} on receipts." for o in run["observations"]
                  if o["tick"] <= run["ledger"] and o["units"] != units_at(run, o["tick"])]
    if model["units"] >= flat["units"]:
        unresolved.append("The frozen forecast does not beat an unchanged building rate: "
                          f"it expects {outcome['units_forecast']} units at tick {end}, {outcome['units_seen']} were there. The deposit is not visible in the fit window.")
    if model["nev"] is None:
        unresolved.append("NEV not tested: too few appraisals around the split.")
    elif model["nev"] >= flat["nev"]:
        unresolved.append("The frozen forecast of value does not beat an unchanged rate.")
    if model["stock"] is None or flat["stock"] is None:
        unresolved.append("Stock not tested against an unchanged rate: no two stock readings before the split.")
    elif model["stock"] >= flat["stock"]:
        unresolved.append("The frozen forecast of stock does not beat an unchanged rate.")
    night = outcome["dark_ticks"] >= CLAIM_NIGHT and outcome["lit_ticks"] > 0
    if not night:
        unresolved.append("The unseen period does not cover a full night and daylight.")
    if score["value"] is None:
        unresolved.append("Score per machine unknown: appraisals missing.")
    else:
        unresolved.append("Score per machine is not isolated: orbital stations change in the same total.")
    drained = balance is not None and ran_out(run)
    if drained:
        unresolved.append("The regolith reserve is one estimate from the period it ran out in. No later data can test it.")
    else:
        ground = dict(ground, regolith_t=None)
        unresolved.append("The regolith reserve is unbounded: no reading shows the site running out.")
    if balance is None or balance["rare_digging_stopped_by_program"]:
        unresolved.append("The rare earth reserve has a lower bound only: digging stopped at the store limit of the site program.")
    unresolved.append("The reserve of any other site, shackleton_rim included, is unmeasured. This run says nothing about it.")
    later = None
    if end > LATER+CLAIM_NIGHT and LATER > split:
        late, _, _ = fit(run, LATER)
        late = dict(late, regolith_t=fit_reserve(cut(run, LATER), late)[0]["regolith_t"])
        a, b, c = forecast(run, late, LATER)
        later = dict(split=LATER, regolith_t=late["regolith_t"], errors=a, baseline_errors=b, outcome=c,
                     note="Growth had already stopped at this split, so a small error is easy. Does not count for the verdict.")
    ok = beats(model, flat) and night
    return dict(version=VERSION, input=hashlib.sha256(json.dumps(run, sort_keys=True).encode()).hexdigest()[:16], node=run["node"],
                split=dict(fit=[1, split], validate=[split+1, end]), samples=dict(
                    builds_fit=sum(t <= split for t, _, _ in run["builds"]), builds_validate=sum(t > split for t, _, _ in run["builds"]),
                    stock_fit=sum(o["tick"] <= split and bool(o["stock"]) for o in run["observations"]), stock_validate=sum(o["tick"] > split and bool(o["stock"]) for o in run["observations"]),
                    appraisals_fit=sum(0 <= t <= split for t, _ in run["appraisal"]), appraisals_validate=sum(t > split for t, _ in run["appraisal"])),
                measured=dict(cargo=run["cargo"], hull=run["hull"], stock_before=run["stock"], phase=run["phase"], grades_told=run["grades"],
                              units=units_at(run, end), last_build=max(t for t, _, _ in run["builds"]), most_built_in_a_tick=max(n for t, _, n in _per_tick(run)), ore=balance),
                assumed=dict(spread, regolith_t=whole["regolith_t"] if drained else [None, None], rare_t=[balance and balance["rare_earths_t"], None]),
                ground=ground, ground_basis="all records; for planning, not validated", ground_fit=whole, frozen_ground=frozen, frozen_fit_units_rmse=round(loss, 2),
                credit=score, errors=model, baseline_errors=flat, outcome=outcome, later_split=later, verdict="validated" if ok else "exploratory", unresolved=unresolved)


def _per_tick(run):
    total = {}
    for t, d, n in run["builds"]:
        total[t] = total.get(t, 0)+n
    return [(t, None, n) for t, n in total.items()]


def cut(run, tick):
    """The record as it stood at a tick."""
    return dict(run, ledger=min(run["ledger"], tick), builds=[b for b in run["builds"] if b[0] <= tick], observations=[o for o in run["observations"] if o["tick"] <= tick],
                appraisal=[r for r in run["appraisal"] if r[0] <= tick])


# ------------------------------------------------------------------ local caches, read only
def capture(directory, ledger, node="malapert_ridge", company=None):
    """The newest mission with builds at a site. Ticks count from landing; no identifiers, cash or company totals."""
    records = world_state.collect(directory, ledger, node)
    snap = world_state.build(records)
    grown = [m for m in snap["missions"] if m["builds"]]
    if not grown:
        raise ValueError("no mission with local builds")
    m = max(grown, key=lambda m: m["landed"])
    zero, own = m["landed"], {a["assembly"] for a in snap["assets"] if a["mission"] == m["mission"]}
    deployed, builds, _, _ = world_state.receipts(records["orders"], node)
    ore = {a["assembly"] for a in snap["assets"] if str(a.get("label")).startswith("mn-ore-")}
    rows = [[d["tick"]-zero, "mn_seed_v3", 1] for d in deployed if d["assembly"] in own]+[[b["tick"]-zero, b["blueprint"], b["units"]] for b in builds if b["assembly"] in own]
    cargo, hull = {}, {}
    db = sqlite3.connect(Path(ledger).resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        for acts, answers in db.execute("select actions,receipts from orders where state='done' and planner='expedition' and actions like ?", (f"%{m['rocket']}%",)):
            for a, r in zip(json.loads(acts), json.loads(answers or "[]")):
                if r.get("ok") and a.get("assembly_id") == m["rocket"]:
                    if a["kind"] == "launch_transit" and a["destination_node"] == node:
                        cargo = a["cargo"]
                    elif a["kind"] == "scrap_assembly":
                        hull = {c: float(q) for q, c in HULL.findall(r["summary"])}
    finally:
        db.close()
    if not cargo or not hull:
        raise ValueError("no cargo or salvage receipt")
    light = records["light"]
    rise = light["tick"]+light["change"]-(LIT if light["flux"] > 0 else 0)

    book = json.loads((Path(planner.__file__).parent/"evidence.json").read_text())["missions"]["lunar-mine"]
    small = planner.BLUEPRINTS["mn_factory_s_v1"]["bom"]["structural_parts"]         # the design ice_review measures its parts gap against
    seen, appraisal = {}, []
    company = company or json.loads((Path(planner.__file__).parent/"config.json").read_text())["company_id"]
    db = sqlite3.connect((directory/"decisions.db").resolve().as_uri()+"?mode=ro", uri=True)
    try:
        for (text,) in db.execute("select decision from decisions where tick>=? order by tick", (zero,)):
            site = ((json.loads(text).get("research") or {}).get("ice") or {}).get("site") or {}
            if site.get("units") is None or site["tick"] < zero:
                continue
            gap = site["recovery"]["parts_gap"]["structural_parts"]
            seen[site["tick"]-zero] = dict(units=site["units"], stock={"structural_parts": round(small-gap, 3)} if gap > 0 else {})
        for t, scores in db.execute("select tick,scores from standings where tick>=? order by tick", (zero-600,)):
            value = (json.loads(scores).get(company) or {}).get("physical")
            if value is not None:
                appraisal.append([t-zero, value])
    finally:
        db.close()
    obs = records["observation"]
    stock = {c: round(q, 3) for c, q in obs["stock"].items()}
    steps = (obs.get("interval") or {}).get("net_stock_t_per_tick")
    if steps:
        n = obs["interval"]["ticks"]
        seen[obs["tick"]-n-zero] = dict(units=obs["units"]-obs["interval"]["unit_change"], stock={c: round(q-steps.get(c, 0.)*n, 3) for c, q in obs["stock"].items()})
    seen[obs["tick"]-zero] = dict(units=obs["units"], stock=stock)
    # the planner began to react to spent ore when it first gave an ore drill the program for rare earths; before that it only waited
    turned = [t for key, t, state, acts, _ in records["orders"] if key.startswith(f"mine-{node}-") and state == "done" for a in acts
              if a["kind"] == "bind_site_autonomy" and str(a["program_id"]).startswith("mine_rare_") and (a["assembly_id"] in ore or str(a["assembly_id"]).startswith("mn-ore-"))]
    return dict(version=VERSION, node=node, heard=min(turned)-zero if turned else None, phase=(zero-rise) % CYCLE, ledger=records["ledger_tick"]-zero, kits=["mn_seed_v3"],
                grades=dict(regolith=book["regolith grade, permille"]["seen"]/1000, rare_earths=book["rare earth grade, permille"]["seen"]/1000),
                cargo=cargo, hull=hull, stock={"metals": 33.3, "structural_parts": 25.2, "avionics": 4.8, "silicon": 3.0},      # read at the site before landing
                builds=sorted(rows), observations=[dict(tick=t, **o) for t, o in sorted(seen.items())],
                appraisal=[[t, round(v-appraisal[0][1])] for t, v in appraisal])


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=root/"data/industry")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if args.run:
        record = json.loads(args.run.read_text())
    else:
        record = capture(args.data, args.ledger or build_audit.latest())
        (args.data/"mine-run.json").write_text(json.dumps(record, allow_nan=False))
    result = calibrate(record)
    if not args.run:
        (args.data/"mine-calibration.json").write_text(json.dumps(result, allow_nan=False))
    print(json.dumps(result, indent=1, allow_nan=False))
