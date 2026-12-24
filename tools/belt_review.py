"""Reprice a saved asteroid campaign against an observed moving target. Offline."""
import argparse
import json
import math
from pathlib import Path

from tools import industry, mine, seed_search

ROOT = Path(__file__).resolve().parents[1]


def capture(page):
    state = json.JSONDecoder().raw_decode(page.read_text().split("const s=",1)[1])[0]
    if state["rank"] != 3:
        raise ValueError("expected third place")
    tick = state["ticks"]["standings"]
    return dict(tick=tick, end=tick+state["race"]["remaining"], gap=state["gap"],
                closing={k:v["closing"] for k,v in state["hurdles"].items()})


def shifted_start(race, lead=100):
    if type(lead) is not int or lead<1:
        raise ValueError("positive lead ticks required")
    start = 50*math.ceil((race["tick"]+lead)/50)
    if start >= race["end"]:
        raise ValueError("no time left in epoch")
    return start


def hurdles(race):
    span = race["end"]-race["tick"]
    if span<=0 or not math.isfinite(race["gap"]) or race["gap"]<0:
        raise ValueError("invalid standings")
    return {k:math.ceil(max(0, race["gap"]-v*span)) for k,v in race["closing"].items()
            if v is not None and math.isfinite(v)}


def accelerated(search, sites, speed, credit=industry.CREDIT):
    cost = 0
    rows = []
    total = dict(materials=0, zero=0, import_cost=0)
    for site in sites:
        candidates = [r for r in search["cases"] if r["site"]==site["site"] and not r["staged"]
                      and r.get("delta") and r["depart"]==site["depart"]]
        chosen = max(candidates, key=lambda r:r["delta"]["materials"])
        spec = industry.Scenario(start=search["start"], horizon=search["end"]-search["start"],
                                 dest=chosen["site"], depart=chosen["depart"], hours=chosen["hours"],
                                 arrays=chosen["arrays"], reserves_t=500000, reserved=cost,
                                 builds_per_tick=speed, credit=credit)
        run = industry.simulate(spec)
        if run["blocked"] or abs(run["mass_error_t"])>1e-5 or abs(run["energy_error_kwh"])>.01:
            raise ValueError("blocked or invalid simulation")
        cost += run["commitment_usd"]
        rows.append(dict(site=spec.dest, arrays=spec.arrays, depart=spec.depart,
                         arrival=run["transfer"]["arrive_tick"], first_copy=run["first_copy_tick"],
                         break_even=run["break_even_tick"]["materials"], units=run["units"],
                         cost=run["commitment_usd"], stop=run["stop"]))
        for k in total:
            total[k] += run["nev_delta_usd"][k]
    return dict(mode=f"independent_x{speed}", sites=rows, cost=cost,
                delta={k:round(v) for k,v in total.items()})


def compare(search, race, speeds=(2,4,8,16)):
    if search["end"]!=race["end"] or search["start"]<race["tick"]:
        raise ValueError("expired or mismatched planning window")
    targets = hurdles(race)
    plans = list(search["portfolio"])
    summary = []
    low = {}
    if plans:
        fleet = max((p for p in plans if p["mode"]=="independent"), key=lambda p:len(p["sites"]))
        for speed in speeds:
            plans.append(accelerated(search, fleet["sites"], speed))
            low[plans[-1]["mode"]] = accelerated(search, fleet["sites"], speed, mine.INFRA)["delta"]
    for plan in plans:
        launches = sorted(s["depart"] for s in plan["sites"])
        if (not launches or launches[0]<search["start"] or launches[-1]>=search["end"]
                or any(b-a<50 for a,b in zip(launches,launches[1:]))):
            raise ValueError("invalid launch schedule")
        gap = {k:v-plan["delta"]["materials"] for k,v in targets.items()}
        summary.append(dict(plan, residual=gap, sites_count=len(launches)))
    def best(mode):
        return max((p for p in summary if p["mode"]==mode), key=lambda p:p["delta"]["materials"], default=None)
    direct = [r for r in search["cases"] if r.get("delta") and not r["staged"]]
    first = min((s["depart"] for p in summary for s in p["sites"]),default=None)
    return dict(earliest_departure=first,launch_lead_ticks=first-race["tick"] if first else None,
                approved_usd=0, decision="hold", assumptions=race, additional_nev_needed=targets,
                best_direct=max(direct,key=lambda r:r["delta"]["materials"],default=None),
                low_credit=dict(share=mine.INFRA, delta=low),
                best={name:best(name) for name in sorted({r["mode"] for r in summary})},
                cheapest_cover={k:min((r["cost"] for r in summary if r["residual"][k]<=0),default=None)
                                for k in targets})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",type=Path)
    parser.add_argument("--search",type=Path,default=ROOT/"plan/belt-search.json")
    parser.add_argument("--race",type=Path,default=ROOT/"plan/belt-race.json")
    parser.add_argument("--refresh",type=Path,help="Rescan future trajectories using this local dashboard HTML")
    parser.add_argument("--lead",type=int,default=100)
    args=parser.parse_args()
    if args.refresh:
        race=capture(args.refresh)
        result=compare(seed_search.search(shifted_start(race,args.lead),race["end"]),race)
    elif args.capture:
        result=capture(args.capture)
    else:
        result=compare(json.loads(args.search.read_text()),json.loads(args.race.read_text()))
    print(json.dumps(result,indent=2,allow_nan=False))
