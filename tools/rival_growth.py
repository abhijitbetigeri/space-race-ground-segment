"""How fast the leaders grow by the public standings, when a mine of ours would catch up, and what cash alone adds. Read-only."""
import argparse
import json
import math
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("nev", "physical", "infra", "belt")
SPANS = (100, 500, 1000, 3000, 5000)
STARTING_CASH = 4_000_000
INTEREST = 0.00015             # catalog: credit_interest_per_tick
CREDIT = 0.88                  # physics.md 1.10 for active hardware x catalog salvage_value_factor 0.8
SURFACE_STOCK = 0.08           # catalog: surface_inventory_liquidation_factor
ASK, IMPACT = 1.07, 0.0052     # physics.md section 6: spread, price impact per tonne of parts and avionics
LEO_WEAR = 2.75e-4             # own station value lost per tick, ticks 121399-121407
CLOCK = (139839, 1798076720.61, 5.0006)   # ledger history: tick, time, seconds per tick
# One heavy flight, receipts at ticks 136204-136210. Scrapping the spent stage in orbit yields metals and parts.
FLIGHT = dict(rocket=301_430, fuel=220_000, payload=54.3, scrap_metals=36.3, scrap_parts=24.2, port=0.84)
BANK = dict(list=148_000, parts=8.3, avionics=1.67)


def load(path, key):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("select tick,scores from standings order by tick").fetchall()
    found = ((tick, json.loads(raw).get(key)) for tick, raw in rows)
    return [[tick, *[score[f] for f in FIELDS]] for tick, score in found
            if score and all(score.get(f) is not None for f in FIELDS)]


def rate(rows, ticks):
    """Per-tick change over the last `ticks`, with the span really covered."""
    end = rows[-1]
    first = next(r for r in rows if r[0] >= end[0]-ticks)
    span = end[0]-first[0]
    if span <= 0:
        raise ValueError("no interval")
    return dict(span=span, **{f: (end[i]-first[i])/span for i, f in enumerate(FIELDS, 1)})


def steps(rows):
    """One record per interval. `rest` is score change explained by neither hardware nor infrastructure revenue."""
    out = []
    for a, b in zip(rows, rows[1:]):
        n = b[0]-a[0]
        nev, physical, infra, belt = ((b[i]-a[i])/n for i in range(1, 5))
        out.append(dict(tick=b[0], span=n, nev=nev, physical=physical, belt=belt, rest=nev-physical-infra,
                        per_tonne=physical/belt if belt > 0 else None))
    return out


def waves(rows, fall=.05, floor=20e6):
    """Climbs of the hardware value. One ends at the highest value before a fall of `fall`."""
    out, low, high = [], rows[0], rows[0]

    def close():
        if high[2]-low[2] >= floor:
            out.append(dict(start=low[0], end=high[0], nev=high[1]-low[1], physical=high[2]-low[2], belt=high[4]-low[4], peak=high[2]))
    for r in rows[1:]:
        if r[2] > high[2]:
            high = r
        elif r[2] < high[2]*(1-fall) or high is low:
            close()
            low = high = r
    close()
    return out


def fastest_doubling(rows, span=200, floor=10e6):
    """Shortest doubling time of the hardware value over any window of about `span` ticks."""
    best = None
    for i, a in enumerate(rows):
        b = next((x for x in rows[i:] if x[0] >= a[0]+span), None)
        if b and a[2] >= floor and b[2] > a[2] and b[0]-a[0] <= 1.3*span:
            t = (b[0]-a[0])*math.log(2)/math.log(b[2]/a[2])
            best = t if best is None else min(best, t)
    return best


def implied_debt(score):
    """capital_efficiency is score over starting cash plus debt, so it shows the debt."""
    return score["net_economic_value"]/score["capital_efficiency"]-STARTING_CASH


def _line(xs, ys):
    mx, my = sum(xs)/len(xs), sum(ys)/len(ys)
    sxx = sum((x-mx)**2 for x in xs)
    slope = sum((x-mx)*(y-my) for x, y in zip(xs, ys))/sxx
    return slope, my-slope*mx


def growth(rows, start, end, field="belt"):
    """Fit the per-tick rate as a line and as an exponential; both errors are in the rate's own units."""
    part = [s for s in steps(rows) if start < s["tick"] <= end and s[field] > 0]
    if len(part) < 4:
        return None
    xs, ys = [s["tick"]-start for s in part], [s[field] for s in part]
    k, a = _line(xs, [math.log(y) for y in ys])
    m, c = _line(xs, ys)
    rms = lambda f: math.sqrt(sum((f(x)-y)**2 for x, y in zip(xs, ys))/len(xs))
    tonnes = sum(s["belt"]*s["span"] for s in part)
    return dict(intervals=len(part), doubling=math.log(2)/k if k > 0 else None,
                exponential_error=rms(lambda x: math.exp(a+k*x)), linear_error=rms(lambda x: m*x+c),
                per_tonne=sum(s["physical"]*s["span"] for s in part)/tonnes if tonnes else None,
                median_per_tonne=median(s["per_tonne"] for s in part if s["per_tonne"] is not None) if tonnes else None)


def mismatches(rows, belt=100, physical=1e6):
    """Tonnes mined while hardware value fell, and value gained while nothing was mined in the belt."""
    s = steps(rows)
    idle = [x for x in s if x["belt"] >= belt and x["physical"] <= 0]
    dry = [x for x in s if x["belt"] == 0 and x["physical"] >= physical]
    return dict(mined_without_gain_t=sum(x["belt"]*x["span"] for x in idle),
                gained_without_mining_usd=sum(x["physical"]*x["span"] for x in dry))


def mined_for(parts, avionics):
    """Tonnes of regolith and rare earths behind a bill of materials, by the catalog recipes without mastery."""
    rare = avionics*.35/.65*1.6/.48
    metals = parts*1.4/1.25+avionics*.3/.65-rare*.3/1.6
    silicon = parts*.3/1.25+avionics*.8/.65
    return rare+3.2*max(metals/1.1, silicon/.55)


def built_per_tonne(row):
    return CREDIT*row["list"]/mined_for(row["parts"], row["avionics"])


def stock_per_tonne(prices, credit=SURFACE_STOCK):
    """Most a smelted tonne of regolith can score as stock, ignoring price impact, which only lowers it."""
    return credit*(1.12*prices["lox"]+1.1*prices["metals"]+.55*prices["silicon"])/3.2


def when(tick):
    return datetime.fromtimestamp(CLOCK[1]+(tick-CLOCK[0])*CLOCK[2], timezone.utc).strftime("%Y-%m-%d %H:%M")


def value(curve, age):
    """Value of a mine `age` ticks after landing. Past the last point it keeps the pace of about the last fifth."""
    if age <= 0:
        return 0.0
    points = [[0, 0.0], *curve]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if age <= t1:
            return v0+(v1-v0)*(age-t0)/(t1-t0)
    t1, v1 = points[-1]
    t0, v0 = [q for q in points if q[0] <= .8*t1][-1]
    return v1+(v1-v0)/(t1-t0)*(age-t1)


def stack(curve, later, sites, first=328, every=164):
    """The curve of several independent sites: the second lands `first` ticks after the first one, the others `every` ticks apart."""
    if sites == 1:
        return curve
    starts = [first+every*k for k in range(sites-1)]
    ticks = sorted({p[0] for p in curve} | {s+p[0] for s in starts for p in later} | set(starts))
    return [[t, value(curve, t)+sum(value(later, t-s) for s in starts)] for t in ticks]


def crossing(tick, gap, own, rival, landing, curve, cost=0.0, climb=None, after=0.0, limit=60_000):
    """First tick at which we are level, or None. After `climb` ticks the rival makes only `after` per tick."""
    for n in range(limit):
        theirs = rival*n if climb is None or n <= climb else rival*climb+after*(n-climb)
        if own*n+value(curve, tick+n-landing)-cost >= gap+theirs:
            return tick+n
    return None


def impact(tonnes, before=0.0):
    """Average price multiple for buying `tonnes` after `before` tonnes already bought."""
    return math.exp(IMPACT*before)*math.expm1(IMPACT*tonnes)/(IMPACT*tonnes)


def bank_flight(prices, before=0.0):
    """One flight whose cargo becomes solar banks in an orbital yard. Day-one score change.
    Metals come only from the scrapped stage; the other parts are lifted."""
    f, b, port = FLIGHT, BANK, FLIGHT["port"]*ASK
    made = f["scrap_metals"]/(1.4/1.25)
    silicon = made*.3/1.25
    units = (f["payload"]-silicon+f["scrap_parts"]+made)/(b["parts"]+b["avionics"])
    lifted, avionics = units*b["parts"]-f["scrap_parts"]-made, units*b["avionics"]
    cost = (f["rocket"]+f["fuel"]+avionics*prices["avionics"]*port*impact(avionics, before)
            + silicon*prices["silicon"]*port*impact(silicon)
            + lifted*prices["structural_parts"]*port*impact(lifted))
    worth = units*b["list"]*CREDIT
    return dict(units=units, avionics=avionics, cost=cost, value=worth, net=worth-cost, even_after=(worth-cost)/(worth*LEO_WEAR))


def bank_series(prices):
    """Flights bought together, each paying the price the last one left, while they still gain."""
    n = before = total = cost = 0
    while (x := bank_flight(prices, before))["net"] > 0:
        n, before, total, cost = n+1, before+x["avionics"], total+x["net"], cost+x["cost"]
    return dict(flights=n, net=total, cost=cost)


def kit_flight(list_per_tonne):
    """Stations built on Earth and placed in orbit: paid at the port multiple, credited at 0.88 of list."""
    worth = FLIGHT["payload"]*list_per_tonne
    return worth*(CREDIT-FLIGHT["port"])-FLIGHT["rocket"]-FLIGHT["fuel"]


def capture(path, ours, rival, back=5100):
    """The last `back` ticks of both companies, in whole dollars and tonnes."""
    us, them = load(path, ours), load(path, rival)
    if us[-1][0] != them[-1][0]:
        raise ValueError("standings differ")
    keep = lambda rows: [[round(x) for x in r] for r in rows if r[0] >= us[-1][0]-back]
    return dict(fields=["tick", *FIELDS], ours=keep(us), rival=keep(them))


def report(history, missions):
    us, them = history["ours"], history["rival"]
    tick, gap = them[-1][0], them[-1][1]-us[-1][1]
    if us[-1][0] != tick:
        raise ValueError("standings differ")
    pace = {n: dict(ours=rate(us, n), rival=rate(them, n)) for n in SPANS}
    idle, found = pace[100]["rival"]["nev"], waves(them)
    cases = {f"last {n} ticks": dict(rival=pace[n]["rival"]["nev"]) for n in (100, 1000, 3000, 5000)}
    best = max(found, key=lambda w: w["nev"], default=None)
    if best:
        climb = best["end"]-best["start"]
        cases["repeats its best wave"] = dict(rival=best["nev"]/climb, climb=climb, after=idle)
    own, cost, landing = pace[1000]["ours"]["nev"], missions["cost"], missions["landings"][0]
    sites = {}
    for limit in ("500 kt of ore", "three builds a tick"):         # how many sites, if one is too small
        for case, kw in cases.items():
            for n in range(1, 16):
                curve = stack(missions["usd"][limit], missions["usd"]["bare site, "+limit], n)
                t = crossing(tick, gap, own, landing=landing, curve=curve, cost=n*cost, limit=10_000, **kw)
                if t:
                    break
            sites.setdefault(limit, {})[case] = t and dict(sites=n, tick=t, hours=round((t-tick)*CLOCK[2]/3600, 1), cost=n*cost)
    cross = {}
    for name, curve in missions["usd"].items():
        if name.startswith("bare"):
            continue
        for landing in missions["landings"]:
            row = cross.setdefault(name, {}).setdefault(str(landing), {})
            for case, kw in cases.items():
                t = crossing(tick, gap, own, landing=landing, curve=curve, cost=cost, **kw)
                row[case] = t and dict(tick=t, after_landing=t-landing, hours=round((t-tick)*CLOCK[2]/3600, 1), time=when(t))
    return dict(tick=tick, time=when(tick), gap=gap, pace={str(n): p for n, p in pace.items()}, waves=found,
                doubling=fastest_doubling(them), crossing=cross, sites_within_10000_ticks=sites)


def capital(catalog, lead):
    prices = catalog["spot_prices_earth"]
    modules = {m["kind"]: dict(list=m["import_cost"], parts=m["fab_parts_t"], avionics=m["fab_avionics_t"])
               for m in catalog["modules"] if not (m["fab_semiconductors_t"] or m["fab_rare_t"] or m["fab_thorium_t"])}
    return dict(leader={f"{s}-{e}": growth(lead, s, e) for s, e in ((127309, 128279), (128402, 129226), (134148, 134398))},
                leader_mismatch=mismatches(lead), built_per_tonne={k: round(built_per_tonne(m)) for k, m in modules.items()},
                stock_per_tonne=stock_per_tonne(catalog["economy"]["market"]["base_prices"]),
                bank_flight=bank_flight(prices), bank_series=bank_series(prices),
                kit_flight=kit_flight(max(m["import_cost"]/m["mass_t"] for m in catalog["modules"])))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="read the local standings instead of the saved history")
    p.add_argument("--capture", action="store_true", help="print the reduced local history")
    p.add_argument("--capital", action="store_true", help="value per tonne and uses of cash, from the local standings")
    p.add_argument("--standings", type=Path, default=ROOT/"data/industry/decisions.db")
    p.add_argument("--catalog", type=Path, default=ROOT/"data/industry/catalog.json")
    p.add_argument("--leader", default="co-36969")
    p.add_argument("--rival", default="co-36911")
    a = p.parse_args()
    if a.capital:
        print(json.dumps(capital(json.loads(a.catalog.read_text()), load(a.standings, a.leader)), indent=2))
    elif a.live or a.capture:
        ours = json.loads((ROOT/"company/config.json").read_text())["company_id"]
        history = capture(a.standings, ours, a.rival)
        print(json.dumps(history, separators=(",", ":")) if a.capture else
              json.dumps(report(history, json.loads((ROOT/"plan/mission-curves.json").read_text())), indent=2))
    else:
        print(json.dumps(report(*(json.loads((ROOT/"plan"/f).read_text()) for f in ("rival-history.json", "mission-curves.json"))), indent=2))
