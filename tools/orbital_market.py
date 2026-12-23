"""Read-only manufacturing and export scenarios. All inputs are local files."""
import argparse
import json
import math
from pathlib import Path

from company import designs as D

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "plan/orbital-input.json"
FUELS = ("lox", "lh2", "lch4")


def read(path):
    return json.loads(path.read_text())


def market_point(cat):
    return dict(tick=cat["tick"], sectors={
        k: dict(supply=v["tick_world_supply"], price=v["clearing_price_usd"])
        for k,v in cat["macro_economy"]["sectors"].items()})


def snapshot(directory, previous=None):
    """Project public snapshots onto the fields required for analysis."""
    cat, book, board = [read(directory / (k + ".json")) for k in ("catalog", "book", "board")]
    cfg = read(ROOT / "company/config.json")
    ticks = dict(catalog=cat["tick"], book=book["tick"], fleet=board["tick"])
    if max(ticks.values()) - min(ticks.values()) > 32:
        raise ValueError("snapshots more than 32 ticks apart")
    market = cat["economy"]["market"]
    physics = cat["processes"]["physics"]
    sector = cat["macro_economy"]["sectors"]["zero_g_manufacturing"]
    recipes = {}
    for r in cat["recipes"]:
        if r["required_module"] == "shipyard_core" and len(r["outputs"]) == 1:
            name, output = next(iter(r["outputs"].items()))
            recipes[name] = dict(inputs=r["inputs"], output=output)
    ports = {p["id"]: p for p in cat["earth_spaceports"]}
    hubs = []
    for spec in cfg["hubs"]:
        h = next(x for x in board["hubs"] if x["node"] == spec["node"])
        port = spec["port"]
        hubs.append(dict(node=h["node"], port=port, contact=h["contact"],
                         stations=len(h["stations"]), yard=any(x[1] == "yard" for x in h["stations"]),
                         parts=h["parts_t"], avionics=h["avionics_t"],
                         prices=cat["spot_prices_by_hub"][port], mfg=ports[port]["manufacturing_cost_mult"]))
    history = [market_point(cat)]
    if previous:
        old = market_point(read(previous))
        if old["tick"] >= cat["tick"]:
            raise ValueError("comparison catalog must predate the snapshot")
        history.insert(0, old)
    return dict(ticks=ticks, market=history, hubs=hubs, recipes=recipes, spread=market["bid_ask_spread"],
                elasticity=market["price_elasticity"], supply=sector["tick_world_supply"],
                capacity=sector["demand_capacity"], orders=len(book["orders"]),
                recent_trades=len(book["recent_trades"]), window=book["retention_window_ticks"],
                warmup=[physics[k] for k in ("recipe_warmup_start","recipe_warmup_step","recipe_mastery_cap")],
                parts_rate=cfg["parts_per_station_tick"], horizon=cfg["supply_horizon_ticks"],
                avionics_floor=max(20, cfg["avionics_target_t"]), return_limit=cfg["product"]["return_t"],
                wait_limit=cfg["product"]["max_wait_ticks"], budget=cfg["product"]["trial_cap_usd"],
                rocket=D.ROCKETS[D.RETURN], list_usd={k: D.STATIONS[k]["list_usd"] for k in (D.BANK,D.YARD)},
                designs={key: D.STATIONS[key]["bom"] for key in (D.BANK,D.YARD)})


def reserves(data, hub):
    parts = hub["parts"] - data["parts_rate"] * data["horizon"] * hub["stations"]
    avionics = hub["avionics"] - data["avionics_floor"]
    holds = []
    if parts < 0:
        holds.append("repair parts")
    if avionics < 0:
        holds.append("avionics")
    if not hub["yard"] or not hub["contact"]:
        holds.append("yard or contact")
    buffer = data["parts_rate"] * data["horizon"]

    def count(bom):
        return 0 if holds else math.floor(min(parts / (bom["structural_parts"] + buffer), avionics / bom["avionics"]))
    # Mutually exclusive mixes. Reserve for the upkeep of each added unit as well.
    mixes = []
    bank, yard = data["designs"][D.BANK], data["designs"][D.YARD]
    for yards in range(count(yard)+1):
        free_parts = parts - yards * (yard["structural_parts"]+buffer)
        free_av = avionics - yards * yard["avionics"]
        banks = 0 if holds else int(min(free_parts / (bank["structural_parts"]+buffer),
                                         free_av / bank["avionics"]))
        if banks + yards:
            bom = {k: banks*bank[k] + yards*yard[k] for k in bank}
            replacement = sum(purchase(data, hub, k, v) for k,v in bom.items())
            mixes.append(dict(yards=yards, banks=banks, parts_t=round(bom["structural_parts"],3),
                              avionics_t=round(bom["avionics"],3), earth_replacement_ex_lift_usd=round(replacement),
                              added_basis_usd=banks*data["list_usd"][D.BANK]+yards*data["list_usd"][D.YARD]))
    return dict(mixes=mixes, parts_surplus_t=round(parts, 3), avionics_surplus_t=round(avionics, 3),
                holds=holds, alternative_builds={k: count(b) for k,b in data["designs"].items()})


def purchase(data, hub, name, tonnes):
    # Per-port prices already include regional variation. Use the integrated ask curve.
    k = 0.00026 if name in FUELS else data["elasticity"]
    mid = hub["prices"][name]
    if not math.isfinite(mid) or mid <= 0:
        raise ValueError(f"missing positive price for {name}")
    return mid * (1 + data["spread"]/2) * (math.expm1(k * tonnes)/k if k else tonnes)


def options(data, hub, name, limit, rate, transit, success, haircut):
    recipe = data["recipes"][name]
    rocket = data["rocket"]
    fixed = 420000 * hub["mfg"]
    fuel = sum(purchase(data, hub, k, rocket[k]*1.0005 + 0.05) for k in FUELS)
    start, step, cap = data["warmup"]
    made = 0
    batches = 0
    for tick in range(1, data["wait_limit"] + 1):
        made += rate * min(cap, start + (tick-1)*step)
        while batches + 1 <= made + 1e-9:
            batches += 1
            inputs = {k: q*batches + 0.02 for k,q in recipe["inputs"].items()}
            output = batches * recipe["output"]
            if sum(inputs.values()) > rocket["payload"] or output > min(limit, rocket["payload"]) + 1e-9:
                return
            feed = sum(purchase(data, hub, k, q) for k,q in inputs.items())
            cost = fixed + (fuel + feed) * 1.08
            if cost > data["budget"]:
                return
            # Current price already reflects world supply. Add only this shipment's impact.
            base = data["capacity"] + 0.65 * data["supply"]
            price = hub["prices"][name] * base / (base + 0.65 * output)
            gross = price * output * (1 - haircut)
            income = success * gross - cost
            uncertain = sorted(set(inputs) & {"refined_rare", "water_ice", "rare_earths", "regolith"})
            other = sum(purchase(data, hub, k, q) for k,q in inputs.items() if k not in uncertain)
            ceiling = min(data["budget"], success*gross) - fixed - 1.08*(fuel + other)
            yield dict(product=name, batches=batches, inputs_t={k:round(q, 5) for k,q in inputs.items()},
                       output_t=round(output, 3), unverified_inputs=uncertain,
                       max_delivered_bundle_usd=math.floor(ceiling),
                       max_bundle_usd_t=math.floor(ceiling/sum(inputs[k] for k in uncertain)) if uncertain else None,
                       production_ticks=tick, cycle_ticks=transit+tick, rocket_usd=round(fixed),
                       fuel_usd=round(fuel*1.08), feed_usd=round(feed*1.08), cost_usd=round(cost),
                       sale_usd=round(gross), expected_net_usd=round(income),
                       expected_per_tick=round(income / (transit+tick)),
                       break_even_success=round(cost/gross, 4),
                       break_even_price=round(cost/(output*success), 2))


def analyze(data, rate=1.0, transit=16, success=0.9, haircut=0.1):
    if not (0 < rate <= 100 and type(transit) is int and transit >= 0
            and 0 < success <= 1 and 0 <= haircut < 1 and data["capacity"] > 0):
        raise ValueError("invalid scenario inputs")
    result = dict(ticks=data["ticks"], assumptions=dict(rate=rate, transit=transit, success=success,
                  haircut=haircut), orders=data["orders"], recent_trades=data["recent_trades"],
                  window=data["window"], supply=data["supply"], capacity=data["capacity"],
                  scenarios=[], reserves={}, execution="offline only")
    if len(data["market"]) == 2:
        old, now = data["market"]
        result["market_changes"] = {
            k: dict(supply_delta=round(v["supply"] - old["sectors"][k]["supply"], 4),
                    price_pct=round(100*(v["price"]/old["sectors"][k]["price"] - 1), 3))
            for k,v in now["sectors"].items() if k in old["sectors"] and old["sectors"][k]["price"] > 0}
        result["comparison_tick"] = old["tick"]
    for h in data["hubs"]:
        safety = reserves(data, h)
        result["reserves"][h["node"]] = safety
        for mode, limit in [("configured", data["return_limit"]), ("payload", data["rocket"]["payload"])]:
            for name in data["recipes"]:
                rows = list(options(data,h,name,limit,rate,transit,success,haircut))
                if not rows:
                    result["scenarios"].append(dict(node=h["node"],mode=mode,product=name,
                                                    status="no feasible batch"))
                    continue
                best = max(rows, key=lambda r: r["expected_per_tick"])
                positive = next((r["batches"] for r in rows if r["expected_net_usd"] > 0), None)
                status = "reserve hold" if safety["holds"] else (
                    "negative or flat" if best["expected_net_usd"] <= 0 else "research candidate")
                result["scenarios"].append(dict(node=h["node"],mode=mode,status=status,
                                                first_profitable_batches=positive, **best))
    result["scenarios"].sort(key=lambda r: (r["status"]=="research candidate",
                                           r.get("expected_per_tick", -math.inf)), reverse=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, help="local catalog.json, book.json and board.json")
    parser.add_argument("--previous", type=Path, help="earlier public catalog for comparison")
    parser.add_argument("--snapshot", action="store_true", help="print minimized input instead of rankings")
    parser.add_argument("--rate", type=float, default=1.0)
    parser.add_argument("--transit", type=int, default=16)
    parser.add_argument("--success", type=float, default=.9)
    parser.add_argument("--haircut", type=float, default=.1)
    a = parser.parse_args()
    if a.previous and not a.directory:
        parser.error("--previous requires --directory")
    data = snapshot(a.directory, a.previous) if a.directory else read(SAMPLE)
    result = data if a.snapshot else analyze(data, a.rate, a.transit, a.success, a.haircut)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
