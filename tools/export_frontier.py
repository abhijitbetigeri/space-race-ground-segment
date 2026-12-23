"""Offline screening only. No orders, service configuration or paid reads."""
import argparse
from collections import Counter
from dataclasses import replace
import json
import math
from pathlib import Path
import sqlite3

from company import astro, capital
from tools import podium_trials, export_chain as chain, industry, mine, orbital_market as market, race_intel

ROOT = market.ROOT
DIRECT = ("refined_rare", "thorium_isotopes")
SAMPLE = ROOT / "plan/export-screen-input.json"


def capture(directory, history):
    data = market.snapshot(directory)
    cat, ranks = (market.read(directory / (k + ".json")) for k in ("catalog", "ranks"))
    data["ticks"]["standings"] = ranks["tick"]
    ticks = data["ticks"].values()
    if max(ticks) - min(ticks) > 32:
        raise ValueError("refresh all four snapshots together")
    data["sectors"] = cat["macro_economy"]["sectors"]
    rows = race_intel.observations(ranks)
    us = market.read(ROOT / "company/config.json")["company_id"]
    second = next(k for k, v in rows.items() if v["rank"] == 2)
    tick = ranks["tick"]
    epoch = ranks["epoch_start_tick"]
    race = dict(remaining=epoch + ranks["epoch_length_ticks"] - tick,
                rank=rows[us]["rank"], gap=rows[second]["nev"]-rows[us]["nev"])
    with sqlite3.connect(history.resolve().as_uri()+"?mode=ro", uri=True) as db:
        prior = db.execute("select tick,scores from standings where epoch_start=? and tick between ? and ? order by tick limit 1",
                           (epoch, tick-1000, tick-100)).fetchone()
        record = db.execute("select decision from decisions where tick=?", (data["ticks"]["fleet"],)).fetchone()
    if record:
        state = json.loads(record[0])
        pulse = state["watch"].get("pulse")
        if (pulse and not state["holds"] and state["ticks"]["market"] == data["ticks"]["catalog"]
                and state["ticks"]["standings"] == tick):
            data["operations"] = dict(
                gross={k:pulse[k] for k in ("compute","power")},
                repairs=[{k:h[k] for k in ("node","alerts","runway","due")} for h in state["watch"]["maintenance"]],
                mixes=[{k:h[k] for k in ("node","savings_per_tick","stress_per_tick","conservative_savings")}
                       for h in state["research"]["options"]])
    if prior:
        old = json.loads(prior[1])
        if us in old and second in old:
            span = tick-prior[0]
            race["span"] = span
            for name, key in (("ours", us), ("second", second)):
                race[name] = {k:(rows[key][k]-old[key][k])/span for k in ("nev","infra")}
    data["race"] = race
    cfg = market.read(ROOT / "company/config.json")
    spec, _ = podium_trials.lp.selected(cfg)
    table = market.read(ROOT / "plan/podium-manifest.json")
    data["replication"] = podium_trials.select_trials(table,spec or {},
        race["remaining"] - (max(ticks)-tick))
    # Retain only the operational holds, never publish private inventories.
    data["holds"] = {h["node"]:market.reserves(data,h)["holds"] for h in data["hubs"]}
    for h in data["hubs"]:
        for key in ("parts","avionics"):
            h.pop(key)
    return data


def jobs(data, case, product, n):
    if product in DIRECT:
        for mass in sorted({5, 10, 15, 20, 25, 35, 50, case.return_t, round(case.tug_t/n, 4)}):
            if 0 < mass <= min(case.return_t, data["rocket"]["payload"], case.tug_t/n):
                yield dict(product=product, output_t=mass, inputs_t={product:mass,"silicon":0}, ticks=0)
    else:
        for job in chain.lots(data, case, n):
            if job["product"] == product:
                yield job


def screen(data, case, product):
    case.validate()
    if product not in (*DIRECT, *data["recipes"]):
        raise ValueError("unsupported lunar product")
    hub = next(h for h in data["hubs"] if h["node"] == "leo_freeflyer")
    sector = data["sectors"]["rare_metals" if product in DIRECT else "zero_g_manufacturing"]
    quotes = dict(data, capacity=sector["demand_capacity"], supply=sector["tick_world_supply"])
    candidates, rejected = [], Counter()
    for n in range(1, min(case.lines, case.returns)+1):
        for job in jobs(data, case, product, n):
            try:
                result = chain.campaign(quotes, hub, case, [job]*n)
            except chain.Hold as e:
                rejected[str(e)] += 1
                continue
            cost = result["total_cost_usd"]
            net = result["expected_net_usd"]
            elapsed = result["elapsed_ticks"]
            candidates.append(dict(returns=n, tonnes=n*job["output_t"], ticks=elapsed,
                lines=[{k:j[k] for k in ("line","product","output_t","sale")} for j in result["lines"]],
                cargo=result["lunar_cargo_t"], ore=result["surface"]["raw_rare_t"],
                regolith=result["surface"].get("regolith_t",0), tug_fuel=result["tug"]["propellant_t"],
                departure=result["tug"]["depart"], final_sale=case.start_tick+elapsed,
                cost=math.ceil(cost), sales=round(result["expected_sales_usd"]), net=round(net),
                net_per_tick=round(net/elapsed,2), no_sale_loss=math.ceil(cost)))
    best = max(candidates, key=lambda r:(r["net_per_tick"] if r["net"]>0 else r["net"], -r["cost"]), default=None)
    cycles = []
    for lot in candidates:
        if lot["net"] + case.setup_usd <= 0:
            continue
        repeats = []
        job = next(j for j in jobs(data,case,product,lot["returns"])
                   if math.isclose(j["output_t"]*lot["returns"],lot["tonnes"]))
        # Repeat the same lot sequentially. Reprice each transfer, deplete the same deposits.
        current = case
        deadline = data["ticks"]["standings"] + data["race"]["remaining"]
        while current.start_tick < deadline:
            try:
                run = chain.campaign(quotes,hub,current,[job]*lot["returns"])
            except chain.Hold:
                break
            settle = current.start_tick + run["elapsed_ticks"]
            if settle > deadline or run["expected_net_usd"] + current.setup_usd <= 0:
                break
            repeats.append(dict(sale=settle, net=round(run["expected_net_usd"])))
            site = run["surface"]
            current = replace(current,start_tick=settle+1,setup_usd=0,
                cash=math.floor(current.cash+run["expected_net_usd"]),
                rare_reserve_t=current.rare_reserve_t-site["raw_rare_t"]-site.get("regolith_t",0),
                ice_reserve_t=current.ice_reserve_t-site["ice_t"])
        total = sum(r["net"] for r in repeats)
        if total > 0:
            cycles.append((total, lot, repeats))
    total, lot, repeats = max(cycles, key=lambda c:c[0], default=(0,None,[]))
    return dict(repeated_sales=repeats, repeated_net=total, repeated_first_lot=lot,
                product=product, price=hub["prices"][product], tested=len(candidates),
                rejected=dict(rejected), best=best,
                cheapest_positive=min((r["cost"] for r in candidates if r["net"]>0), default=None))


def belt(start, end, dest, grade, metal_price):
    """Optimistic screen with a separate fueled return stage already at the site."""
    stage = astro.STAGES["lh2_ntp"]
    seed = industry.blueprint("solar")
    recipe = mine.REC["carbonyl_pgm_refining"]
    batches = math.ceil(5/recipe["outputs"]["pgms"])
    rate = 12*mine.MOD["extractor"]["extraction_rate_t"]*.65
    dig = sum(math.ceil(batches*q/(rate*g)) for q,g in (
        (recipe["inputs"]["rare_earths"],grade), (recipe["inputs"]["regolith"],.91)))
    work = dig + math.ceil(batches/(2*.65*mine.MOD["processor"]["process_rate"]))
    routes = []
    outbound = 0
    payloads = []
    def legs(a,b,t,load):
        for hours in range(4500,21001,750):
            try:
                leg = astro.transfer(mine.CAT,a,b,t,hours)
            except astro.LambertError:
                continue
            p = astro.payload(leg.dv_total+.2,stage)
            if a == "leo_freeflyer" and leg.arrive_tick < end:
                payloads.append(p.payload_t)
            if p.payload_t >= load and p.burn_hours <= hours and leg.arrive_tick < end:
                yield leg,p
    for launch in range(start,end-1050,50):
        for out,p in legs("leo_freeflyer",dest,launch,seed.mass+3):
            outbound += 1
            for wait in (0,100,200):
                for back,_ in legs(dest,"leo_freeflyer",out.arrive_tick+work+wait,5):
                    if back.arrive_tick+16 > end:
                        continue
                    scenario = industry.Scenario(start=start,depart=launch,dest=dest,horizon=end-start)
                    cost = sum(industry.quote(scenario,seed,out,p).values())
                    routes.append(dict(launch=launch,arrival=out.arrive_tick,sale=back.arrive_tick+16,
                                       outbound_cost=math.ceil(cost)))
    return dict(site=dest, grade=grade, seed_and_support_t=seed.mass+3,
                max_outbound_t=max(0,max(payloads,default=0)), production_ticks=work, outbound=outbound, routes=len(routes),
                earliest=min(routes,key=lambda r:r["sale"],default=None), gross_5t=5*metal_price,
                verified_pgm_deposit=False, credited_revenue=0)


def utilization(data):
    """Gross revenue response to changed delivered output, no new station credit."""
    ops = data.get("operations", {})
    results = {}
    for key,sector in (("compute","orbital_compute"),("power","beamed_energy")):
        m = data["sectors"][sector]
        gross = ops.get("gross",{}).get(key)
        price = m["clearing_price_usd"]
        if not gross or price <= 0 or abs(price-capital.price(m)) > .01:
            continue
        delivered = gross/price
        if delivered > m["tick_world_supply"]:
            continue
        changes = {}
        for pct in (-10,-5,0,5,10):
            delta = delivered*pct/100
            changes[str(pct)] = round((delivered+delta)*capital.price(m,delta)-gross)
        results[key] = changes
    return dict(**ops, gross_change_by_percent=results)


def analyze(data):
    if max(data["ticks"].values())-min(data["ticks"].values()) > 32:
        raise ValueError("inconsistent snapshots")
    race = dict(data["race"])
    remaining = race["remaining"]
    start = max(data["ticks"].values())+200
    end = data["ticks"]["standings"]+remaining
    if end <= start:
        raise ValueError("insufficient time after setup")
    if race["rank"] == 3 and "ours" in race:
        race["required_increment"] = math.ceil(race["gap"]/remaining+race["second"]["nev"]-race["ours"]["nev"])
    base = chain.Case(start_tick=start, horizon=min(800,end-start),return_t=data["return_limit"])
    trials = {}
    for name,case in (
        ("configured",base), ("larger",replace(base,return_t=25)),
        ("nearby",replace(base,return_t=25,rare_grade=.23,ice_grade=.18)),
        ("stress",replace(base,return_t=25,rare_grade=.004,production_rate=.5,return_success=.6,haircut=.25)),
        ("setup",replace(base,return_t=25,setup_usd=5000000,budget=12000000,cash=15000000))):
        trials[name] = [screen(data,case,p) for p in (*DIRECT, *sorted(data["recipes"]))]
    price = next(h["prices"]["pgms"] for h in data["hubs"] if h["node"]=="leo_freeflyer")
    routes = [belt(start,end,d,g,price) for d in ("belt_psyche","belt_vesta","belt_ceres","belt_pallas") for g in (.02,.08)]
    if "required_increment" in race:
        for row in data.get("replication",[]):
            if row["grade"] == "medium" and row["cadence"] == 1:
                race["after_replication_per_tick"] = math.ceil(race["required_increment"]-
                    row["delta"]["bom"]/remaining)
    return dict(operations=utilization(data),replication=data.get("replication",[]),
                decision="offline only", approved_usd=0, ticks=data["ticks"], race=race,
                holds=data["holds"], orders=data["orders"], recent_trades=data["recent_trades"],
                orbital_sale_credit=0, lunar=trials, asteroid=routes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=SAMPLE)
    parser.add_argument("--capture",type=Path)
    parser.add_argument("--history",type=Path,default=ROOT/"data/industry/decisions.db")
    args = parser.parse_args()
    report = capture(args.capture,args.history) if args.capture else analyze(market.read(args.input))
    print(json.dumps(report,indent=2,allow_nan=False))
