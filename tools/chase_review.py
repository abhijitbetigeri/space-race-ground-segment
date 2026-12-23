"""Compare mutually exclusive asteroid portfolios to the moving second-place target."""
import json
import math
from pathlib import Path

from tools import competitor_review

PLAN = Path(__file__).resolve().parents[1]/"plan"


def power_check(sample, utilities, tick):
    """One wrecked factory only. Never pool energy between disconnected assets."""
    if not sample or sample.get("node")!="malapert_ridge" or not 0<=tick-sample["tick"]<=32:
        return None
    # Energy requested by the rejected robotic repair at tick 135850.
    required = 15.0
    battery = sample.get("factory_battery_kwh")
    if battery is not None and (not math.isfinite(battery) or battery<0):
        raise ValueError("invalid battery measurement")
    offers = None
    if utilities and 0 <= tick-utilities["tick"] <= 32:
        offers = len(utilities["public_utilities"])
    return dict(tick=sample["tick"], battery=battery, required=required,
                deficit=None if battery is None else max(0,required-battery),
                kits=sample.get("packed_kits"), listings=offers,
                wrecks=sample.get("wrecks"), active=sample.get("factories"))


def compare(rivalry, search):
    remaining = rivalry["remaining"]
    if remaining<=0 or rivalry["tick"]+remaining!=search["assumptions"]["end"]:
        raise ValueError("epoch mismatch")
    portfolios = search["best"].values()
    if not portfolios:
        raise ValueError("no benchmark")
    n = max(len(p["sites"]) for p in portfolios)
    scenarios = {}
    for p in sorted(portfolios, key=lambda p: p["delta"]["materials"]):
        key = p["mode"]
        if key in scenarios or not p["sites"] or len({s["site"] for s in p["sites"]})!=len(p["sites"]):
            raise ValueError("ambiguous portfolio")
        first = min(s["depart"] for s in p["sites"])
        scenarios[key] = dict(first=first, count=len(p["sites"]), expired=first<=rivalry["tick"], cost=p["cost"],
                              delta=p["delta"]["materials"])
    rates = {}
    for label in ("recent","baseline"):
        window = rivalry["windows"][label]
        us = window["ours"]["nev_rate"]
        rival = window["rival"]["nev_rate"]
        gap = rivalry["gap"]+(rival-us)*remaining
        # Campaign deltas already include costs and replace one another.
        rates[label] = dict(span=window["span"], coverage=window["coverage"],
                            required=math.floor(window["required"])+1, us=us, rival=rival,
                            gap=round(gap), physical=window["rival"]["physical_rate"],
                            belt=window["rival"]["belt_rate"],
                            after={k:dict(shortfall=round(gap-p["delta"]),
                                          extra=max(0,math.floor((gap-p["delta"])/remaining)+1))
                                   for k,p in scenarios.items()})
    direct = search.get("best_direct")
    candidate = None
    if direct and direct["depart"]>rivalry["tick"]:
        candidate = {k:direct[k] for k in ("site","depart","arrival","cost","delta")}
    return dict(candidate=candidate, tick=rivalry["tick"], remaining=remaining, target=rivalry["target"],
                gap=rivalry["gap"], rank=rivalry["rank"], sites=n, scenarios=scenarios,
                rates=rates, decision="hold", approved_usd=0)


def refresh(directory, save, lead=250):
    """Reuse a local trajectory search until the first slot has under 50 ticks left."""
    from tools import belt_review, seed_search

    rivalry = competitor_review.review(competitor_review.capture(directory))
    tick = rivalry["tick"]
    end = tick+rivalry["remaining"]
    path = directory/"belt-forecast.json"
    if path.exists():
        try:
            old = json.loads(path.read_text())
            if (old["assumptions"]["end"]==end and old["assumptions"]["tick"]<=tick
                    and (old["earliest_departure"] or 0)>tick+50):
                return
        except (ValueError, KeyError, TypeError):
            pass
    if rivalry["remaining"]<=lead+50:
        return
    race = dict(tick=tick, end=end, gap=rivalry["gap"], closing={
        name:w["ours"]["nev_rate"]-w["rival"]["nev_rate"] for name,w in rivalry["windows"].items()})
    search = seed_search.search(belt_review.shifted_start(race, lead), end)
    result = belt_review.compare(search, race)
    save(path, json.dumps(result,allow_nan=False))


def benchmark(directory=None):
    data = (competitor_review.capture(directory) if directory else
            json.loads((PLAN/"competitor-input.json").read_text()))
    cache = directory/"belt-forecast.json" if directory else None
    path = cache if cache and cache.exists() else PLAN/"belt-results.json"
    return compare(competitor_review.review(data), json.loads(path.read_text()))


if __name__=="__main__":
    print(json.dumps(benchmark(), indent=2, allow_nan=False))
