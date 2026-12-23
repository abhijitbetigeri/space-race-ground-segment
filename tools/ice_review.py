"""Read-only Malapert delivery and existing assembly expansion scenarios."""
import argparse
import json
import math
from pathlib import Path

from company import designs as D, fuel, mine as planner
from tools import export_chain, mine, orbital_p0, solar

SITE = "malapert_ridge"
LOT = 27.0


def nearest(cells):
    """Great-circle distance from the catalog coordinates of Malapert."""
    rows = []
    for key, cell in cells.items():
        if not key.startswith("moon:"):
            continue
        ice = cell.get("g", {}).get("water_ice")
        if ice is None or not math.isfinite(ice):
            continue
        _, lat, lon = key.split(":")
        a, b = math.radians(-86), math.radians(float(lat))
        cosine = math.sin(a)*math.sin(b)+math.cos(a)*math.cos(b)*math.cos(math.radians(float(lon)-2.9))
        distance = math.degrees(math.acos(max(-1, min(1, cosine))))
        if distance <= 15:
            rows.append((distance, key, ice, cell.get("sigma")))
    if rows:
        distance, key, value, sigma = min(rows)
        return dict(cell=key, distance_deg=round(distance, 3), raw_ice=value, sigma=sigma)


def assay(packets):
    valid = []
    for p in packets:
        if p.get("kind") != "assay_discovery":
            continue
        data = p["data"]
        raw = (data.get("revealed_deposits") or {}).get("water_ice")
        if (data.get("node_id") == SITE and data.get("direct_survey") is True
                and isinstance(raw, (int,float)) and math.isfinite(raw) and raw >= 0):
            valid.append(dict(tick=p["tick"], raw_ice=raw))
    return max(valid, key=lambda r:r["tick"], default=None)


def delivery(tick, yield_factor, ceiling, loss=0):
    """One dedicated 27 t shipment using two solar drivers and an LLO tug."""
    if not 0 < yield_factor <= 1 or not 0 <= loss < 1 or not math.isfinite(ceiling):
        raise ValueError("invalid scenario")
    case = export_chain.Case(start_tick=tick)
    rate = case.extractors * mine.MOD["extractor"]["extraction_rate_t"] * case.surface_duty * yield_factor
    dig = math.ceil(LOT/rate)
    launcher = mine.rig("launcher", S=6, B=4, MD=1, R=1)
    _, energy = mine.driver(launcher, mine.make_site("ridge"))
    left = LOT
    for offset in range(dig, case.horizon):
        flux = mine.ridge(tick+offset-119785)
        charge = min(launcher.batt, max(0, 120*launcher.S*flux-launcher.base_kw)*mine.H*.92)
        left -= min(left, case.drivers*min(25, charge/energy))
        if left < 1e-8:
            break
    if left >= 1e-8:
        return dict(factor=yield_factor, hold="insufficient launch energy")
    ready = tick+offset+1
    routes = []
    for arrival, factor, extra, depart, hours, dv in export_chain.windows(ready, case.window):
        tonnes = (D.STAGE_DRY_T+LOT)*factor+extra
        if tonnes > min(case.propellant_t, fuel.TANK) or arrival-tick > case.horizon:
            continue
        surface = (ready-tick)*case.surface_usd_tick
        net_t = LOT*(1-loss)
        budget = net_t*ceiling
        bill = surface+case.tug_usd+tonnes*case.depot_fuel_usd_t
        # Counterfactual spare payload at the same departure. Base tug and dry-mass
        # burn are already funded. Extra fuel is charged only on the new payload.
        marginal = LOT*factor
        routes.append(dict(shared_per_t=round((surface+marginal*case.depot_fuel_usd_t)/net_t),
                           shared_fuel_ceiling=round((budget-surface)/marginal,2),
                           factor=yield_factor, dig_ticks=dig, ready=ready, depart=depart,
                           arrival=arrival, dv=round(dv, 4), fuel_t=round(tonnes, 3),
                           delivered_t=net_t, surface_cost=surface, total=round(bill),
                           per_t=round(bill/net_t), margin=round(budget-bill),
                           fuel_limit_free_tug=round((budget-surface)/tonnes, 2)))
    return min(routes, key=lambda r:(r["total"],r["arrival"]), default=dict(
        factor=yield_factor, hold="no transfer within tank and time limits"))


def recovery(obs, node):
    """Screen a replacement seed at the current light level. Never authorize a build."""
    rig = mine.rig("starter", F=2, S=2, R=1, B=1)
    flux = node.get("solar_flux")
    duration = node.get("ticks_to_lighting_change")
    need = planner.BLUEPRINTS["mn_factory_s_v1"]["bom"]
    stock = obs["stock"]
    gaps = {k:round(max(0,q-stock.get(k,0)),3) for k,q in need.items()}
    daylight = bool(flux is not None and duration is not None and duration >= 20
                    and 120*rig.S*flux > rig.base_kw+20)
    return dict(wrecks=obs.get("wrecks"), factories=obs.get("factories"), thermal=obs.get("thermal",[]),
                parts_gap=gaps, flux=flux, light_change=duration, startup_light=daylight,
                heater_ticks=round(rig.batt/((rig.base_kw+20)*mine.H),2),
                local_build_blocked=not obs.get("factories") or any(gaps.values()) or not daylight)


def capture(directory, mission, cfg):
    d = solar.capture(directory)
    cat = solar.read(directory/"catalog.json")
    hubs = solar.read(directory/"orbital-inputs.json")
    if ({h["node"] for h in hubs} != {h["node"] for h in cfg["hubs"]} or
            len(hubs)!=len(cfg["hubs"]) or any(abs(h["tick"]-cat["tick"])>2 for h in hubs)):
        raise ValueError("refresh hub samples")
    profile = solar.depot(d, arrays=1, radiators=1)
    if not profile["feasible"]:
        raise ValueError("depot infeasible")
    site = {}
    obs_path = directory/"mission-observation.json"
    if obs_path.exists():
        obs = solar.read(obs_path)
        if (obs["node"]==SITE and obs.get("rocket") and obs["rocket"]==mission.get("rocket")
                and 0<=d["tick"]-obs["tick"]<=32):
            node = next(n for n in cat["nodes"] if n["id"]==SITE)
            site = dict(recovery=recovery(obs,node),tick=obs["tick"], units=obs["units"], ice=obs["stock"].get("water_ice"),
                        net_ice_rate=(obs.get("interval") or {}).get("net_stock_t_per_tick",{}).get("water_ice"))
    archive = directory/"ice-assay.json"
    direct = solar.read(archive) if archive.exists() else None
    if direct and not solar.read(directory/"ranks.json")["epoch_start_tick"] <= direct["tick"] <= d["tick"]:
        direct = None
    return dict(tick=d["tick"], remaining=d["remaining"], ceiling=profile["ten_batch_ice_limit"],
                upkeep=d["upkeep"], survey=mission.get("nearby_ice"), site=site,
                direct=direct, designs=orbital_p0.appraise(cat)[0],
                hubs=[dict(h, available={k:min(1000,v) for k,v in h["available"].items()
                                         if k in ("structural_parts","avionics","refined_rare","zero_g_semiconductors")})
                      for h in hubs])


def review(data):
    if data["remaining"] <= 0:
        raise ValueError("expired epoch")
    designs = data["designs"]
    upkeep = data["upkeep"]
    rows = []
    for h in data["hubs"]:
        if any(not math.isfinite(q) or q<0 for q in h["available"].values()):
            raise ValueError("invalid stock")
        plan = orbital_p0.expand(h, designs, factor=.5, upkeep=upkeep)
        stress = orbital_p0.sensitivity(plan, designs, upkeep)["after_upkeep"]
        rows.append(dict(node=h["node"], plan=plan, sensitivity=stress, new_stations=0))
    trials = [delivery(data["tick"], y, data["ceiling"], loss)
              for y,loss in ((.05,0),(.18,0),(1,0),(.18,.1))]
    for trial in trials:
        if trial.get("arrival",0) >= data["tick"]+data["remaining"]:
            trial["hold"]="outside epoch"
    return dict(tick=data["tick"], decision="hold", approved_usd=0, survey=data["survey"],
                site=data["site"], direct=data["direct"], measured_yield=None,
                ceiling=data["ceiling"], routes=trials, existing=rows)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",type=Path)
    parser.add_argument("--input",type=Path,default=solar.ROOT/"plan/ice-input.json")
    args = parser.parse_args()
    if args.capture:
        from tools.industry_watch import ledger
        output = capture(args.capture, ledger()[1], solar.read(solar.ROOT/"company/config.json"))
    else:
        output = review(solar.read(args.input))
    print(json.dumps(output,indent=2,allow_nan=False))
