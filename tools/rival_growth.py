"""What the public standings say about growth by mining, and what cash alone can add to a score. Read-only."""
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
STARTING_CASH = 4_000_000
INTEREST = 0.00015             # catalog: credit_interest_per_tick
CREDIT = 0.88                  # physics.md 1.10 for active hardware x catalog salvage_value_factor 0.8
SURFACE_STOCK = 0.08           # catalog: surface_inventory_liquidation_factor
ASK, IMPACT = 1.07, 0.0052     # physics.md section 6: spread, price impact per tonne of parts and avionics
LEO_WEAR = 2.75e-4             # own station value lost per tick, ticks 121399-121407
CLOCK = (136205, 1798058551.58, 5.0016)   # ledger history: tick, time, seconds per tick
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


def required(tick, end, gap, pace, stop=None, after=None):
    """Our total growth per tick to draw level at `end`. At `stop` the rival drops to `after` per tick."""
    left = end-tick
    if left <= 0:
        raise ValueError("no time left")
    gain = pace*left if stop is None or stop >= left else pace*stop+after*(left-stop)
    return (gap+gain)/left


def latest_start(tick, end, need, own, gain):
    """Last tick at which `gain` more per tick still draws level, or None if it is already too late."""
    ticks = max(0, need-own)*(end-tick)/gain
    return math.floor(end-ticks) if ticks <= end-tick else None


def impact(tonnes, before=0.0):
    """Average price multiple for buying `tonnes` after `before` tonnes already bought."""
    return math.exp(IMPACT*before)*math.expm1(IMPACT*tonnes)/(IMPACT*tonnes)


def bank_flight(prices, before=0.0, metals_price=None):
    """One flight whose cargo becomes solar banks in an orbital yard. Day-one score change."""
    f, b, port = FLIGHT, BANK, FLIGHT["port"]*ASK
    per_part = dict(metals=1.4/1.25, silicon=.3/1.25)
    if metals_price is None:       # metals only from the scrapped stage; the rest of the parts is lifted
        made = f["scrap_metals"]/per_part["metals"]
        silicon = made*per_part["silicon"]
        units = (f["payload"]-silicon+f["scrap_parts"]+made)/(b["parts"]+b["avionics"])
        lifted, bought = units*b["parts"]-f["scrap_parts"]-made, 0.0
    else:                          # metals bought in orbit; only avionics and silicon are lifted
        s = per_part["silicon"]
        units = (f["payload"]+s*f["scrap_parts"])/(b["avionics"]+s*b["parts"])
        made = units*b["parts"]-f["scrap_parts"]
        silicon, lifted = made*s, 0.0
        bought = made*per_part["metals"]-f["scrap_metals"]
    avionics = units*b["avionics"]
    cost = (f["rocket"]+f["fuel"]+avionics*prices["avionics"]*port*impact(avionics, before)
            + silicon*prices["silicon"]*port*impact(silicon)
            + (lifted*prices["structural_parts"]*port*impact(lifted) if lifted else 0)
            + bought*(metals_price or 0)*1.005)
    value = units*b["list"]*CREDIT
    return dict(units=units, avionics=avionics, metals=bought, cost=cost, value=value, net=value-cost,
                even_after=(value-cost)/(value*LEO_WEAR))


def bank_series(prices, metals_price=None, stock=math.inf):
    """Flights bought together, each paying the price the last one left, while they still gain."""
    before = metals = total = cost = 0
    n = 0
    while True:
        x = bank_flight(prices, before, metals_price)
        if x["net"] <= 0 or metals+x["metals"] > stock:
            return dict(flights=n, net=total, cost=cost)
        n, before, metals = n+1, before+x["avionics"], metals+x["metals"]
        total, cost = total+x["net"], cost+x["cost"]


def kit_flight(list_per_tonne):
    """Stations built on Earth and placed in orbit: paid at the port multiple, credited at 0.88 of list."""
    worth = FLIGHT["payload"]*list_per_tonne
    return worth*(CREDIT-FLIGHT["port"])-FLIGHT["rocket"]-FLIGHT["fuel"]


def report(path, ours, rival, end, stop_t):
    us, them = load(path, ours), load(path, rival)
    tick, gap = them[-1][0], them[-1][1]-us[-1][1]
    if us[-1][0] != tick:
        raise ValueError("standings differ")
    hour, day = rate(them, 720), rate(them, 17280)
    stop = max(0, stop_t-them[-1][4])/hour["belt"] if hour["belt"] > 0 else None
    cases = {"last hour": required(tick, end, gap, hour["nev"]), "last day": required(tick, end, gap, day["nev"])}
    if stop is not None:
        cases["stops, keeps hardware"] = required(tick, end, gap, hour["nev"], stop, hour["infra"])
        # The rival's own halt cost 82% of its hardware value over ticks 131398-133998.
        lost = .82*(them[-1][2]+hour["physical"]*stop)/(end-tick)
        cases["stops, loses hardware"] = cases["stops, keeps hardware"]-lost
    own = rate(us, 720)["nev"]
    return dict(tick=tick, time=when(tick), end=when(end), gap=gap, own_rate=own, rival_hour=hour, rival_day=day,
                stop_tick=None if stop is None else tick+round(stop),
                stop_time=None if stop is None else when(tick+stop),
                required=cases, multiple={k: v/own for k, v in cases.items()},
                latest_start={k: {g: s and [s, when(s)] for g in (2e6, 5e6, 20e6)
                                  for s in [latest_start(tick, end, v, own, g)]} for k, v in cases.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--standings", type=Path, default=ROOT/"data/industry/decisions.db")
    p.add_argument("--catalog", type=Path, default=ROOT/"data/industry/catalog.json")
    p.add_argument("--leader", default="co-36969")
    p.add_argument("--rival", default="co-36911")
    p.add_argument("--end", type=int, default=141120)
    p.add_argument("--stop-tonnes", type=float, default=2_728_000)
    a = p.parse_args()
    ours = json.loads((ROOT/"company/config.json").read_text())["company_id"]
    catalog = json.loads(a.catalog.read_text())
    lead, rival = load(a.standings, a.leader), load(a.standings, a.rival)
    prices = catalog["spot_prices_earth"]
    modules = {m["kind"]: dict(list=m["import_cost"], parts=m["fab_parts_t"], avionics=m["fab_avionics_t"])
               for m in catalog["modules"] if not (m["fab_semiconductors_t"] or m["fab_rare_t"] or m["fab_thorium_t"])}
    print(json.dumps(dict(
        chase=report(a.standings, ours, a.rival, a.end, a.stop_tonnes),
        leader={f"{s}-{e}": growth(lead, s, e) for s, e in ((127309, 128279), (128402, 129226), (134148, 134398))},
        rival={f"{s}-{e}": growth(rival, s, e) for s, e in ((129126, 131273), (135248, 136003), (136003, rival[-1][0]))},
        leader_mismatch=mismatches(lead), rival_mismatch=mismatches(rival),
        built_per_tonne={k: round(built_per_tonne(m)) for k, m in modules.items()}, bank_per_tonne=built_per_tonne(BANK),
        stock_per_tonne=stock_per_tonne(catalog["economy"]["market"]["base_prices"]),
        bank_flight=bank_flight(prices), bank_series=bank_series(prices),
        bank_flight_orbital_metals=bank_flight(prices, metals_price=300),
        bank_series_orbital_metals=bank_series(prices, 300, 952),
        kit_flight=kit_flight(max(m["import_cost"]/m["mass_t"] for m in catalog["modules"]))), indent=2))
