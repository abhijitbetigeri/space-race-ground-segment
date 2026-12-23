"""Read-only, single next investment comparison. Never dispatches."""
from collections import Counter
from math import ceil, isfinite

from . import designs as D


def price(sector, extra=0):
    """Empirical saturation fit, checked against the observed clearing price."""
    ratio=max(0,sector["tick_world_supply"]+extra)/sector["demand_capacity"]
    return sector["base_price_usd"]/(1+.65*ratio+1.85*max(0,ratio-.85)**2)


def choose(rows, cash, committed, floor, holds):
    if not all(isfinite(x) and x >= 0 for x in (cash, committed, floor)):
        raise ValueError("invalid reserves")
    budget = max(0, cash - committed - floor)
    ranked = []
    for row in rows:
        cost, ticks, delta, low = (row[k] for k in ("cost", "ticks", "delta", "low"))
        if not all(map(isfinite, (cost, ticks, delta, low))) or ticks <= 0 or cost < 0:
            raise ValueError("invalid investment")
        reasons = list(holds) + row["blocks"]
        if ceil(cost) > budget:
            reasons.append("Above available cash")
        if min(delta, low) <= 0:
            reasons.append("Nonpositive downside")
        ranked.append(dict(row, blocks=reasons, rate=delta/ticks, downside=low/ticks))
    ranked.sort(key=lambda r: r["rate"], reverse=True)
    pick = next((r for r in ranked if not r["blocks"]), None)
    return dict(budget=budget, ranked=ranked, pick=pick["name"] if pick else "Hold cash")


def compare(board, catalog, cfg, limits, asteroid, exports, holds):
    rows, hubs = [], []
    scenario = asteroid["scenario"]
    values = asteroid["nev_delta_usd"]
    rows.append(dict(name="Vesta replication", group="Mining", cost=asteroid["commitment_usd"],
                     ticks=scenario["horizon"], delta=values["materials"], low=values["zero"],
                     blocks=["Unmeasured deposit and appraisal", "Replan transfer before use"],
                     basis="Saved materials appraisal vs zero appraisal"))
    for key in ("five_tonnes", "nearby", "startup"):
        p = max(exports[key]["plans"], key=lambda x: x["net_usd"]/x["ticks"])
        stress = next(x for x in exports["stress"]["plans"] if x["lines"] == p["lines"])
        blocks = ["Unverified feedstock, returns and settlement"]
        if cfg["product"]["return_t"] < exports[key]["scenario"]["return_t"]:
            blocks.append("Above return limit")
        if p["cost_usd"] > cfg["product"]["trial_cap_usd"]:
            blocks.append("Above trial budget")
        # Stress is a separate scenario. Compare rates over its own duration.
        rows.append(dict(name={"nearby":"Installed lines", "startup":"New lines",
                               "five_tonnes":"5 t returns"}[key], group="Exports",
                         cost=p["cost_usd"], ticks=p["ticks"], delta=p["net_usd"],
                         low=min(p["net_usd"], stress["net_usd"]*p["ticks"]/stress["ticks"]),
                         blocks=blocks, basis=f'{p["lines"]} line(s) · cash proxy vs same line count under stress'))
    ports = {p["id"]: p for p in catalog["earth_spaceports"]}
    sectors = catalog["macro_economy"]["sectors"]
    counts = Counter(s[1] for h in board["hubs"] for s in h["stations"])
    for h in board["hubs"]:
        node = h["node"]
        port = ports[next(x["port"] for x in cfg["hubs"] if x["node"] == node)]
        n = len(h["stations"])
        reserve = cfg["parts_per_station_tick"] * cfg["supply_horizon_ticks"]
        gaps = dict(parts=h["parts_t"]-n*reserve, avionics=h["avionics_t"]-max(20,cfg["avionics_target_t"]))
        blocks = []
        if h["risk_pct"]*10 >= limits["risk_gate_permille"] or h["debris_t"]*1000 >= limits["debris_gate_kg"]:
            blocks.append("Collision or debris gate")
        if not h["contact"]:
            blocks.append("No contact")
        if n >= h["limit"]:
            blocks.append("Station limit")
        if gaps["avionics"] < 0 or gaps["parts"] < reserve:
            blocks.append("Restock reserves first")
        hubs.append(dict(node=node, active=n, stowed=h["stowed"], risk=h["risk_pct"],
                         debris=h["debris_t"], gaps=gaps, blocks=blocks))
        for kind, bp, sector, unit in (("compute",D.HUB_COMPUTE,"orbital_compute","pflop"),
                                       ("power",D.HUB_POWER,"beamed_energy","mwh")):
            station = D.STATIONS[bp]
            market = sectors[sector]
            extra = station[unit]
            old = min(counts[kind]*extra, market["tick_world_supply"])
            calibration=[]
            if abs(price(market)-market.get("clearing_price_usd",0))>.01:
                calibration.append("Market price fit unverified")
            gain = (old+extra)*price(market, extra) - old*price(market)
            cost = ((420000+station["list_usd"])*port["manufacturing_cost_mult"]
                    + D.fuel_cost(D.HEAVY, port["propellant_cost_mult"]))
            ticks = cfg["max_payback_ticks"]
            base = cost + ticks*cfg["upkeep_usd_per_station_tick"]
            rows.append(dict(name=node.replace("leo_", "").title()+" "+kind, group="Orbital",
                             ticks=ticks, cost=cost, delta=gain*ticks-base,
                             low=(0 if kind=="compute" else .7*gain*ticks)-base,
                             basis="One dedicated lift · full yield vs "+("saturated link" if kind=="compute" else "70% yield"),
                             blocks=blocks+calibration))
    gates = list(holds)
    if board["held"] or board["unresolved"] or board["orders"]["open"]:
        gates.append("Controller hold or unresolved orders")
    return dict(hubs=hubs, **choose(rows, board["cash"], board["promised"], limits["cash_floor"], gates))
