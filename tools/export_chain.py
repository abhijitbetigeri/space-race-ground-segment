"""Offline Malapert -> lunar depot -> Freeflyer -> Earth campaign search."""
import argparse
import itertools
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from company import astro, designs as D, mining
from rules import bridge
from tools import mine, orbital_market as market


@dataclass(frozen=True)
class Case:
    start_tick: int = 120738
    rare_grade: float = .02
    ice_grade: float = .05
    extractors: int = 12
    processors: int = 2
    production_rate: float = 1.0
    surface_duty: float = .65
    drivers: int = 2
    lines: int = 4
    returns: int = 4
    return_t: float = 5.0
    tug_t: float = 54.5
    propellant_t: float = 240.0
    rare_reserve_t: float = 500.0
    ice_reserve_t: float = 500.0
    setup_usd: int = 0
    surface_usd_tick: int = 3000
    tug_usd: int = 420000
    depot_fuel_usd_t: int = 8000
    budget: int = 5000000
    cash: int = 10000000
    reserved: int = 0
    horizon: int = 500
    window: int = 150
    tug_success: float = .9
    return_success: float = .9
    haircut: float = .1
    transfer_ticks: int = 16

    def validate(self):
        for k, v in asdict(self).items():
            if not math.isfinite(v) or v < 0:
                raise ValueError(k)
            if type(getattr(Case,k)) is int and type(v) is not int:
                raise ValueError(k)
        if not 1 <= self.lines <= 4 or not self.window or not self.horizon or not self.transfer_ticks:
            raise ValueError("invalid schedule")
        if not 0 < self.surface_duty <= 1 or not 0 < self.production_rate <= 4:
            raise ValueError("invalid duty or production rate")
        if max(self.tug_success, self.return_success, self.haircut, self.ice_grade, self.rare_grade) > 1:
            raise ValueError("fraction outside [0,1]")
        if self.tug_t > D.ROCKETS[D.HEAVY]["payload"] or self.propellant_t > 240:
            raise ValueError("stage rating exceeded")


class Hold(Exception):
    """An infeasible campaign, counted in the search report."""


def lots(data, case, lines=1):
    """Enumerate lots without assuming that Earth sells the lunar inputs."""
    start, step, cap = data["warmup"]
    for product, recipe in sorted(data["recipes"].items()):
        if not set(recipe["inputs"]) <= {"refined_rare","silicon","water_ice"}:
            raise ValueError("unsupported recipe")
        made = 0
        choices = {}
        for tick in range(1, data["wait_limit"]+2-lines):
            made += case.production_rate * min(cap, start + (tick-1)*step)
            n = int(made + 1e-8)
            if not n or n in choices:
                continue
            output = n * recipe["output"]
            if output > min(case.return_t, data["rocket"]["payload"]) + 1e-8:
                break
            feed = {k: round(v*n, 6) for k,v in recipe["inputs"].items()}
            if feed["silicon"] > data["rocket"]["payload"]:
                break
            choices[n] = dict(product=product, batches=n, output_t=round(output,6),
                              inputs_t=feed, ticks=tick)
        if choices:
            # Search a small lot grid, always including the largest feasible load.
            for n in sorted({max(choices), *([10,20,30] if case.return_t > 5 else [5])}):
                if n in choices:
                    yield choices[n]


def surface(case, cargo):
    product = "thorium_isotopes" if cargo.get("thorium_isotopes") else "refined_rare"
    if product == "thorium_isotopes" and cargo.get("refined_rare"):
        raise Hold("mixed refining unsupported")
    recipe = mine.REC["enrich_thorium_fuel" if product == "thorium_isotopes" else "refine_rare_earths"]
    batches = math.ceil(cargo[product] / recipe["outputs"][product] - 1e-9)
    ore = batches * recipe["inputs"]["rare_earths"]
    ice = cargo["water_ice"]
    if ore > case.rare_reserve_t or ice > case.ice_reserve_t:
        raise Hold("deposit exhausted")
    if not case.extractors or not case.rare_grade or (ice and not case.ice_grade):
        raise Hold("missing extraction supply")
    if not case.processors or not case.drivers:
        raise Hold("missing processing or driver")
    # Shared diggers mine one commodity at a time. Refining and dispatch follow.
    rate = mine.MOD["extractor"]["extraction_rate_t"] * case.extractors * case.surface_duty
    dig = math.ceil(ore / (rate * case.rare_grade))
    regolith = batches * recipe["inputs"].get("regolith", 0)
    if regolith:
        # Assume 91% regolith, conservatively charge the same pooled reserve.
        if ore + regolith > case.rare_reserve_t:
            raise Hold("deposit exhausted")
        dig += math.ceil(regolith / (rate * .91))
    if ice:
        dig += math.ceil(ice / (rate * case.ice_grade))
    refine = math.ceil(batches / (mine.MOD["processor"]["process_rate"] * case.processors * case.surface_duty))
    rig = mine.rig("launcher", S=6, B=4, MD=1, R=1)
    _, kwh_t = mine.driver(rig, mine.make_site("ridge"))
    remaining = sum(cargo.values())
    shots = []
    for offset in range(dig+refine,case.horizon):
        flux = mine.ridge(case.start_tick + offset - 119785)
        energy = min(rig.batt, max(0, 120 * rig.S * flux - rig.base_kw) * mine.H * .92)
        load = min(remaining, case.drivers * min(25.0,energy/kwh_t))
        if load > 0:
            shots.append(dict(tick=case.start_tick+offset, tonnes=load, kwh=load*kwh_t))
            remaining -= load
        if remaining <= 1e-8:
            break
    if remaining > 1e-8:
        raise Hold("surface horizon")
    return dict(**(dict(regolith_t=regolith) if regolith else {}), raw_rare_t=ore, ice_t=ice, dig_ticks=dig, refine_ticks=refine,
                refining_batches=batches, retained_metals_t=batches*recipe["outputs"]["metals"],
                **{("retained_thorium_t" if regolith else "retained_refined_t"):
                   max(0, batches*recipe["outputs"][product]-cargo[product])},
                shots=shots, depot_tick=shots[-1]["tick"]+1)


@lru_cache(maxsize=4096)
def arc(tick):
    routes = []
    for hours in range(60,133,12):
        try:
            tr = astro.transfer(mine.CAT, "llo_depot", "leo_freeflyer", tick, hours)
        except astro.LambertError:
            continue
        routes.append((tr.dv_total,tr.arrive_tick,hours))
    return tuple(routes)


@lru_cache(maxsize=2048)
def windows(ready, width):
    # Drop departures dominated in both arrival time and fuel per dry tonne.
    routes = []
    for depart in range(ready, ready + width):
        for dv, arrival, hours in arc(depart):
            boiloff = D.HYDROLOX["lox"] + D.HYDROLOX["lh2"] * math.exp(D.LH2_BOILOFF*(depart-ready))
            factor = math.expm1(dv * D.DV_FACTOR / D.STAGE_VE) * 1.01
            routes.append((arrival, factor*boiloff, .3*boiloff, depart, hours, dv))
    frontier = []
    for row in sorted(routes):
        if not any(old[1] <= row[1] and old[2] <= row[2] for old in frontier):
            frontier.append(row)
    return frontier


def transfer(case, ready, mass, other_cost, revenue, tail):
    best = None
    reason = "no fueled transfer"
    for arrival, factor, extra, depart, hours, dv in windows(ready, case.window):
        elapsed = arrival + tail - case.start_tick
        if elapsed > case.horizon:
            reason = "settlement beyond horizon"
            continue
        fuel = (D.STAGE_DRY_T + mass) * factor + extra
        if fuel > case.propellant_t:
            continue
        cost = fuel * case.depot_fuel_usd_t + case.tug_usd
        bill = math.ceil(cost + other_cost)
        if bill > case.budget:
            reason = "campaign budget"
            continue
        if bill + case.reserved + bridge.limits()["cash_floor"] > case.cash:
            reason = "cash floor"
            continue
        net = revenue - other_cost - cost
        # Prefer positive margin per tick. For losses, minimize total loss.
        score = net / elapsed if net > 0 else net
        if best is None or score > best[0]:
            best = score, dict(depart=depart, arrival=arrival, hours=hours, dv_kms=dv,
                               propellant_t=fuel, cargo_t=mass, cost_usd=cost)
    if best is None:
        raise Hold(reason)
    return best[1]


def campaign(data, hub, case, jobs):
    if not jobs or len(jobs) > min(case.lines, case.returns):
        raise Hold("return vehicle or yard capacity")
    cargo = Counter()
    for job in jobs:
        if job["inputs_t"].get("thorium_isotopes"):
            cargo["thorium_isotopes"] += job["inputs_t"]["thorium_isotopes"]
        for name in ("refined_rare","water_ice"):
            cargo[name] += job["inputs_t"].get(name,0)
    if sum(cargo.values()) > case.tug_t + 1e-8:
        raise Hold("tug cargo")
    site = surface(case,cargo)
    rocket = data["rocket"]
    fuel = sum(market.purchase(data,hub,k,rocket[k]*1.0005+.05) for k in market.FUELS)
    # One Earth vehicle per line. Each brings silicon up and takes only its own output back.
    cost = 0
    supply = Counter()
    schedule = []
    # Keep arrival and departure maneuvers outside the shared microgravity interval.
    quiet_ticks = max(j["ticks"] for j in jobs)
    for i, job in enumerate(sorted(jobs,key=lambda j:j["ticks"],reverse=True)):
        start = i
        sale = start + len(jobs)-1 + quiet_ticks + case.transfer_ticks
        silicon = market.purchase(data,hub,"silicon",job["inputs_t"]["silicon"])
        bill = 420000 * hub["mfg"] + 1.08*(fuel + silicon)
        cost += bill
        supply[sale] += job["output_t"]
        schedule.append(dict(job,line=i+1,launch=start,sale=sale,vehicle_and_silicon_usd=bill))
    base = data["capacity"] + .65*data["supply"]
    for job in schedule:
        price = hub["prices"][job["product"]] * base / (base + .65*supply[job["sale"]])
        job["gross_usd"] = price * job["output_t"] * (1-case.haircut)
    gross = sum(j["gross_usd"] for j in schedule)
    expected = gross * case.tug_success * case.return_success
    surface_cost = case.surface_usd_tick * (site["depot_tick"] - case.start_tick)
    other = cost + case.setup_usd + surface_cost
    tug = transfer(case, site["depot_tick"], sum(cargo.values()), other, expected, max(supply))
    bill = other + tug["cost_usd"]
    for job in schedule:
        job["launch"] += tug["arrival"]
        job["sale"] += tug["arrival"]
        job["production_start"] = tug["arrival"] + len(jobs)-1 + case.transfer_ticks // 2
        job["production_end"] = job["production_start"] + job["ticks"]
        job["return_departure"] = job["sale"] - (case.transfer_ticks - case.transfer_ticks // 2)
    elapsed = tug["arrival"] + max(supply) - case.start_tick
    return dict(lunar_cargo_t=dict(cargo),surface=site,tug=tug,lines=schedule,
                elapsed_ticks=elapsed,surface_usd=surface_cost,setup_usd=case.setup_usd,
                total_cost_usd=bill,expected_sales_usd=expected,expected_net_usd=expected-bill,
                net_per_tick=(expected-bill)/elapsed,
                break_even_depot_fuel_usd_t=(expected-bill+tug["propellant_t"]*case.depot_fuel_usd_t)/tug["propellant_t"])


def objective(result):
    return result["net_per_tick"] if result["expected_net_usd"] > 0 else result["expected_net_usd"]


def search(data, case):
    case.validate()
    hub = next(h for h in data["hubs"] if h["node"] == "leo_freeflyer")
    holds = market.reserves(data,hub)["holds"]
    result = dict(offline=True,scenario=asdict(case),market_tick=data["ticks"]["catalog"],
                  holds=holds, rejected=Counter(),by_line_count=[],decision="hold")
    if holds:
        return result
    for n in range(1,case.lines+1):
        choices = list(lots(data,case,n))
        if not choices:
            result["rejected"]["no feasible production lot"] += 1
            continue
        best = None
        for jobs in itertools.combinations_with_replacement(choices,n):
            try:
                r = campaign(data,hub,case,jobs)
            except Hold as e:
                result["rejected"][str(e)] += 1
                continue
            if not best or objective(r) > objective(best):
                best = r
        if best:
            result["by_line_count"].append(best)
    ranked = sorted(result["by_line_count"], key=objective,reverse=True)
    if ranked:
        top = ranked[0]
        gate = bridge.reserve_decision(cash=case.cash,reserved=case.reserved,cost=math.ceil(top["total_cost_usd"]))
        result["reservation_rule"] = gate
        if gate["allow"] and top["expected_net_usd"] > 0:
            result["decision"] = "research only"
            result["best_line_count"] = len(top["lines"])
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__,formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    for key,value in asdict(Case()).items():
        p.add_argument("--"+key.replace("_","-"),type=type(value),default=value,help=key.replace("_"," "))
    p.add_argument("--survey",type=Path,help="use nearest archived lunar grades instead of grade flags")
    p.add_argument("--market",type=str,default=str(market.SAMPLE),help="local orbital-market input")
    args = vars(p.parse_args())
    data = market.read(Path(args.pop("market")))
    survey = args.pop("survey")
    if survey:
        evidence = market.read(survey)
        if evidence["site"] != "malapert_ridge":
            p.error("expected a Malapert survey")
        grades = mining.surveyed(evidence["cells"], astro.get_node(mine.CAT, evidence["site"]))
        if not grades or "rare_earths" not in grades:
            p.error("no nearby lunar rare-earth reading")
        args.update(rare_grade=grades["rare_earths"], ice_grade=grades.get("water_ice",0))
    r = search(data,Case(**args))
    if survey:
        r["grade_source"] = "nearby cell, not a site assay"
        r["survey_archive_tick"] = evidence["archive_latest_order_tick"]
    print(json.dumps(r,indent=2,allow_nan=False))


if __name__ == "__main__":
    main()
