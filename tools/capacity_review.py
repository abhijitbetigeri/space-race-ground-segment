"""Read-only comparison of deposit-aware terminal batches on fixed flight slots."""
import argparse
import json
import math
from pathlib import Path

from company import astro
from tools import industry, mine

ROOT = Path(__file__).resolve().parents[1]


def target(arrays, reserves, fraction=1.):
    if not math.isfinite(reserves) or reserves < 0 or not 0 < fraction <= 1:
        raise ValueError("invalid reserve scenario")
    bp = industry.blueprint("solar", arrays)
    ore = sum(industry.requirements(bp.bom, {})[0].values())
    # The first unit is imported. Repairs may reduce actual attainable copies.
    return min(mine.MAX_UNITS, 1+math.floor(reserves*fraction/ore))


def duration(row):
    # Recover the original seed_search grid point and check the arrival in simulate.
    start = 240 if row["site"].startswith("nea_") else 4500
    possible = [h for h in range(start,21001,480)
                if math.ceil(h/astro.TICK_H-1e-9)+row["depart"]==row["arrival"]]
    if len(possible)!=1:
        raise ValueError("unrecognized transfer grid")
    return possible[0]


def portfolio(data, speed, strategy, stress=False, shared=False, credit=industry.CREDIT):
    rows = data["best"]["independent_x8"]["sites"]
    if strategy not in ("original","sized","buffer","compact","adaptive") or not rows or len({r["site"] for r in rows})!=len(rows):
        raise ValueError("invalid search or duplicate deposit")
    slots = sorted(r["depart"] for r in rows)
    if any(b-a<50 for a,b in zip(slots,slots[1:])):
        raise ValueError("launch conflict")
    reserves = 50000 if stress else 500000
    start, end = data["assumptions"]["tick"], data["assumptions"]["end"]
    sites = []
    cost = materials = zero = listed = 0
    for index, row in enumerate(rows):
        arrays = min(row["arrays"],4) if strategy=="compact" else row["arrays"]
        limit = mine.MAX_UNITS if strategy in ("original","adaptive") else target(
            arrays,reserves,.95 if strategy=="buffer" else 1.)
        case = industry.Scenario(start=start,horizon=end-start,dest=row["site"],
            depart=row["depart"], hours=duration(row), arrays=arrays, reserved=cost,
            builds_per_tick=speed, fit_reserves=strategy=="adaptive", max_units=limit, reserves_t=reserves,
            production_exponent=.8 if stress else 1, rare_grade=.004 if stress else .02,
            stride=len(rows) if shared else 1, slot=index if shared else 0, credit=credit)
        r = industry.simulate(case)
        if r["blocked"] or r["transfer"]["arrive_tick"]!=row["arrival"]:
            raise ValueError("flight not feasible")
        mined = sum(r["ledger_t"]["mined"].values())
        if (mined>reserves+1e-5 or r["units"]>limit or abs(r["mass_error_t"])>1e-5
                or abs(r["energy_error_kwh"])>.01):
            raise ValueError("resource balance failed")
        gain = r["nev_delta_usd"]["materials"]
        cost += r["commitment_usd"]
        materials += gain
        zero += r["nev_delta_usd"]["zero"]
        listed += r["nev_delta_usd"]["import_cost"]
        stop = r["stop"]
        if stop=="unit cap" and limit<mine.MAX_UNITS:
            stop="planned batch limit"
        sites.append(dict(site=row["site"], arrays=arrays, limit=limit, units=r["units"],
                          stop=stop, tick=r["tick"], spare_payload_t=round(r["spare_t"],3),
                          mined_t=round(mined,3), materials=round(gain)))
    return dict(speed=speed, strategy=strategy, stress=stress, shared=shared, credit=credit,
                cost=cost, materials=round(materials), listed=round(listed), zero=round(zero), sites=sites)


def no_candidate(data):
    """The search ran and no portfolio gains anything. Not an error: there is nothing to replay."""
    best = data.get("best_direct")
    row = {k:best[k] for k in ("site","depart","arrival","cost","units")} | dict(materials=round(best["delta"]["materials"])) if best else None
    return dict(tick=data["assumptions"]["tick"], end=data["assumptions"]["end"], first=None, approved_usd=0,
                decision="hold", result="no candidate", least_bad=row, trials=[])


def review(data):
    if not data["best"]:
        return no_candidate(data)
    trials = [portfolio(data,8,key) for key in ("original","sized","buffer","compact")]
    if trials[0]["materials"]!=data["best"]["independent_x8"]["delta"]["materials"]:
        raise ValueError("baseline could not be reproduced")
    for speed, stress, shared in ((1,False,False),(4,False,False),(8,True,False),(1,False,True)):
        trials.extend(portfolio(data,speed,k,stress,shared) for k in ("original","sized"))
    trials.append(portfolio(data,8,"adaptive"))
    trials.extend(portfolio(data,8,k,credit=mine.INFRA) for k in ("original","sized"))
    return dict(tick=data["assumptions"]["tick"], end=data["assumptions"]["end"],
                first=min(row["depart"] for row in data["best"]["independent_x8"]["sites"]),
                approved_usd=0, decision="hold", trials=trials)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast",type=Path,default=ROOT/"plan/belt-later.json")
    args = parser.parse_args()
    print(json.dumps(review(json.loads(args.forecast.read_text())),indent=2,allow_nan=False))
