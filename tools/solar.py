"""Read-only solar farm, storage, electrolysis and industry scenarios."""
import argparse
import json
import math
from pathlib import Path

from company import astro, capital, designs as D
from tools import mine
from tools.orbital_market import purchase

ROOT = Path(__file__).resolve().parents[1]
HOURS = 8.64
# Continuous-orbit average illumination and transmission coupling.
ORBITS = {"leo_freeflyer": (.66,.62), "leo_return": (.66,.62),
          "sso_polar": (.88,.88), "meo_ring": (.86,.88), "geo_ring": (.96,1.)}
HARDWARE = ("frame_orbital","solar_array","solar_power_transmitter","radiator","battery_bank",
            "power_beamer","processor","propellant_tank","fabricator","shipyard_core","extractor")
FIELDS = ("mass_t","import_cost","power_gen_kw","power_draw_kw","heat_gen_kw","heat_reject_kw",
          "storage_kwh","propellant_capacity_t","cargo_capacity_t","slot_capacity","beam_capacity_kw",
          "process_rate","extraction_rate_t",*mine.BOM_KEYS.values())


def read(path):
    return json.loads(path.read_text())


def capture(directory):
    cat, pulse, ranks, mega, bids, board = [read(directory/(n+".json")) for n in
        ("catalog","fleet-pulse","ranks","megastructures","rfps","board")]
    ts = [d["tick"] for d in (cat,pulse,ranks,mega,bids,board)]
    if max(ts)-min(ts)>32 or abs(pulse["tick"]-cat["tick"])>3:
        raise ValueError("misaligned feeds")
    cfg=read(ROOT/"company/config.json")
    if pulse.get("company")!=cfg["company_id"] or not pulse.get("span") or pulse.get("power") is None:
        raise ValueError("unverified electricity income")
    nodes={n["id"]:n for n in cat["nodes"]}
    sites={}
    for name in ORBITS:
        n=nodes[name]
        h=next((h for h in board["hubs"] if h["node"]==name),None)
        dv=0 if h else astro.unphased_estimate(cat,"leo_freeflyer",name)
        sites[name]=dict(flux=n["solar_flux"],sink=n["ambient_temp_k"],dv=dv,
                         debris_kg=n["orbital_debris_t"]*1000,risk=n["collision_risk_pct"]*10,
                         room=h["limit"]-len(h["stations"]) if h else None)
    modules={m["kind"]:{k:m[k] for k in FIELDS} for m in cat["modules"] if m["kind"] in HARDWARE}
    recipes={r["id"]:r for r in cat["recipes"] if r["id"] in ("electrolyze_ice","fabricate_parts","fabricate_avionics")}
    market=cat["economy"]["market"]
    ports={p["id"]:p for p in cat["earth_spaceports"]}
    passes={}
    for hub in cfg["hubs"]:
        port=hub["port"]
        prices=cat["spot_prices_by_hub"][port]
        fuel_cost=sum(purchase(dict(spread=market["bid_ask_spread"]),dict(prices=prices),k,D.ROCKETS[D.HEAVY][k])
                      for k in ("lox","lh2","lch4"))
        mult=ports[port]["manufacturing_cost_mult"]
        passes[hub["node"]]=dict(lift=420000*mult+1.08*fuel_cost,mfg=mult)
    target=next(p for p in mega["plans"] if p["kind"]=="sol_corona_dyson_swarm")
    stock={}
    for h in read(directory/"orbital-inputs.json"):
        if abs(h["tick"]-cat["tick"])>3 or h["reserve_short"]:
            continue
        # Reduced material budgets. No identities, full inventories or individual orders.
        stock[h["node"]]={k:min(1000,math.floor(v)) for k,v in h["available"].items()}
    return dict(tick=max(ts),market_tick=cat["tick"],remaining=ranks["epoch_start_tick"]+
                ranks["epoch_length_ticks"]-max(ts),sites=sites,ports=passes,modules=modules,
                sector=cat["macro_economy"]["sectors"]["beamed_energy"],gross=pulse["power"],
                recipes=recipes,physics=cat["processes"]["physics"],prices=cat["spot_prices_earth"],
                limits=read(ROOT/"rules/limits.json"),upkeep=cfg["upkeep_usd_per_station_tick"],
                buffer=cfg["parts_per_station_tick"]*(cfg["supply_horizon_ticks"]+40),
                swarm=target["required_bom_t"],utility_listings=len(bids["public_utilities"]),
                station_stock=stock)


def hardware(d,**counts):
    mods=d["modules"]
    if any(type(n) is not int or n<0 for n in counts.values()) or sum(counts.values())>mods["frame_orbital"]["slot_capacity"]:
        raise ValueError("invalid module slots")
    counts["frame_orbital"]=1
    return {k:round(sum(mods[m][k]*n for m,n in counts.items()),8) for k in FIELDS}


def incremental(market, own, extra):
    if not 0<=own<=market["tick_world_supply"] or extra<0:
        raise ValueError("invalid generation")
    return (own+extra)*capital.price(market,extra)-own*capital.price(market)


def transport(d,node,tonnes):
    site=d["sites"][node]
    port=d["ports"].get(node,d["ports"]["leo_freeflyer"])
    if not 0<tonnes<=D.ROCKETS[D.HEAVY]["payload"]:
        return None
    # Reference carrier in LEO, transfer propellant brought by dedicated tankers.
    fuel=(D.STAGE_DRY_T+tonnes)*math.expm1(site["dv"]*D.DV_FACTOR/D.STAGE_VE)*1.01
    if fuel>240:
        return None
    lifts=math.ceil(fuel/54)
    return dict(propellant=round(fuel,3),tankers=lifts,lift_cost=round((lifts+1)*port["lift"]+
                fuel*sum(d["prices"][k]*q for k,q in D.HYDROLOX.items())))


def farm(d,node):
    site=d["sites"][node]
    m=d["sector"]
    own=d["gross"]/capital.price(m)
    light,coupling=ORBITS[node]
    mod=d["modules"]["solar_power_transmitter"]
    limits=d["limits"]
    flags=[]
    if site["room"] is None:
        flags.append("No confirmed receiving yard")
    elif site["room"]<=0:
        flags.append("No free station slots")
    if site["debris_kg"]>=limits["debris_gate_kg"] or site["risk"]>=limits["risk_gate_permille"]:
        flags.append("Debris or collision limit")
    if site["dv"]:
        flags.append("Unqualified transfer and depot")
    options=[]
    for transmitters in range(1,8):
        for radiators in range(1,9-transmitters):
            rig=hardware(d,solar_power_transmitter=transmitters,radiator=radiators)
            temp=mine.bus_temp(rig["heat_gen_kw"],rig["heat_reject_kw"],site["sink"])
            if not 238<=temp<340:
                continue
            output=(mod["power_gen_kw"]*transmitters*light*site["flux"]-rig["power_draw_kw"])*HOURS*coupling/1000
            if output<=0:
                continue
            for units in range(1,1+math.floor(D.ROCKETS[D.HEAVY]["payload"]/rig["mass_t"])):
                t=transport(d,node,units*rig["mass_t"])
                if not t:
                    continue
                port=d["ports"].get(node,d["ports"]["leo_freeflyer"])
                setup=math.ceil(t["lift_cost"]+units*rig["import_cost"]*port["mfg"])
                extra=output*units
                # Competition stress is compared to holding the existing fleet in that same market.
                stress=dict(m,demand_capacity=.8*m["demand_capacity"])
                rate=incremental(m,own,extra)-units*d["upkeep"]
                low=incremental(stress,own,.75*extra)-units*d["upkeep"]
                wait=14*(1+t["tankers"])
                horizon=max(0,d["remaining"]-wait)
                options.append(dict(transmitters=transmitters,radiators=radiators,units=units,
                    mass=round(units*rig["mass_t"],3),temperature=round(temp,1),mwh=round(extra,3),
                    capex=setup,rate=round(rate,2),stress_rate=round(low,2),wait=wait,**t,
                    payback=wait+math.ceil(setup/rate) if rate>0 else None,
                    net=round(horizon*rate-setup),stress_net=round(horizon*low-setup)))
    if not options:
        flags.append("No design fits transport and thermal limits")
    best=max(options,key=lambda r:r["net"],default=None)
    if best and site["room"] is not None and 0<site["room"]<best["units"]:
        flags.append("Insufficient station slots")
    if best and best["stress_net"]<=0:
        flags.append("Negative stress case")
    return dict(node=node,designs=len(options),dv=round(site["dv"],3),blocks=flags,best=best,
                per_transmitter_mwh=round(mod["power_gen_kw"]*HOURS*light*coupling*site["flux"]/1000,3))


def scale(d,best):
    """Stagger a sequence of identical lifts and reprice the whole fleet at each step."""
    if not best:
        return []
    curves=[]
    for factor,yield_factor in ((1,1),(.8,.75)):
        m=dict(d["sector"],demand_capacity=factor*d["sector"]["demand_capacity"])
        own=d["gross"]/capital.price(d["sector"])
        rows=[]
        earned=0
        previous=0
        for n in range(1,min(30,d["remaining"]//best["wait"])+1):
            earned+=previous*best["wait"]
            rate=incremental(m,own,n*best["mwh"]*yield_factor)-n*best["units"]*d["upkeep"]
            cost=n*best["capex"]
            rows.append(dict(lifts=n,cost=cost,rate=round(rate),
                             net=round(earned+rate*(d["remaining"]-n*best["wait"])-cost)))
            previous=rate
        curves.append(rows)
    return [dict(row,stress_net=low["net"]) for row,low in zip(*curves)]


def allocate(generated, battery, capacity, loads, efficiency):
    """Dispatch in kWh. Preserve 20% battery for critical loads, sell solar surplus only."""
    if not math.isfinite(capacity) or not 0<efficiency<=1 or not 0<=battery<=capacity or not math.isfinite(generated) or generated<0:
        raise ValueError("invalid power state")
    start=battery
    remaining=generated
    used={}
    loss=0
    for name in ("bus","cooling","production","service"):
        if name=="production":
            topup=min(remaining,max(0,.2*capacity-battery)/efficiency)
            battery+=topup*efficiency
            loss+=topup*(1-efficiency)
            remaining-=topup
        request=loads.get(name,0)
        if not math.isfinite(request) or request<0:
            raise ValueError("invalid load")
        direct=min(request,remaining)
        remaining-=direct
        reserve=0 if name in ("bus","cooling") else .2*capacity
        draw=0 if name=="service" else min(max(0,battery-reserve),request-direct)
        battery-=draw
        used[name]=draw+direct
    charge=min(remaining,(capacity-battery)/efficiency)
    battery+=charge*efficiency
    curtailed=remaining-charge
    loss+=charge*(1-efficiency)
    error=generated+start-battery-sum(used.values())-curtailed-loss
    return dict(used=used,battery=battery,curtailed=curtailed,loss=loss,error=error)


def network(available_kwh, requests, ask, capacity_kw, efficiency):
    """Single tick, co-located service. Requests specify delivered kWh and $/kWh."""
    if not 0<efficiency<=1 or any(not math.isfinite(v) or v<0 for v in
            (available_kwh,ask,capacity_kw,*(v for pair in requests.values() for v in pair))):
        raise ValueError("invalid service request")
    remaining=min(available_kwh,capacity_kw*HOURS)*efficiency
    sales={}
    for buyer,(quantity,limit) in sorted(requests.items(),key=lambda row:-row[1][1]):
        if limit>=ask and remaining>0:
            sales[buyer]=min(quantity,remaining)
            remaining-=sales[buyer]
    delivered=sum(sales.values())
    return dict(sales=sales,sent=delivered/efficiency,gross=delivered*ask)


def extraction(d,grade,tonnes=27):
    """Ideal continuous mining, before night, losses, transport or depletion."""
    if not 0<grade<=1 or tonnes<=0:
        raise ValueError("invalid grade or tonnage")
    mod=d["modules"]["extractor"]
    rate=12*mod["extraction_rate_t"]*grade
    return dict(grade=grade,ice_per_tick=rate,ticks=math.ceil(tonnes/rate),
                draw_kw=12*mod["power_draw_kw"],heat_kw=12*mod["heat_gen_kw"],
                mass=12*mod["mass_t"],energy_kwh=12*mod["power_draw_kw"]*HOURS*tonnes/rate)


def cooling_kw(temp,vent):
    # Infer incremental electrical demand from measured or assumed uncooled losses.
    extra=0
    for k,boil,latent in (("lox",90.2,59.2),("lh2",20.3,123.9)):
        cop=min(1.2,max(.005,.28*boil/max(15,temp-boil)))
        extra+=vent[k]*latent/(HOURS*cop)
    return extra


def depot(d,arrays=2,radiators=2,ice=27.,sun=1.,tariff=0.,ticks=40,load_kw=0.,cooler=60.):
    """A co-located orbital processor, cryotanks, battery and optional wireless service."""
    if not all(math.isfinite(v) and v>=0 for v in (ice,sun,tariff,load_kw,cooler)) or ticks<1 or cooler>120:
        raise ValueError("invalid depot scenario")
    rig=hardware(d,solar_array=arrays,processor=1,battery_bank=1,radiator=radiators,
                 propellant_tank=1,power_beamer=1)
    if ice>rig["cargo_capacity_t"]:
        raise ValueError("water exceeds storage")
    ph=d["physics"]
    recipe=d["recipes"]["electrolyze_ice"]
    proc=d["modules"]["processor"]
    site=d["sites"]["leo_freeflyer"]
    eff=ph["power_beam_efficiency"]
    offer=min(load_kw,rig["beam_capacity_kw"]*eff) if tariff>0 else 0
    base=rig["power_draw_kw"]-proc["power_draw_kw"]
    draw=proc["power_draw_kw"]*recipe["energy_multiplier"]
    temp=305.
    battery=0.
    water=ice
    fuel={"lh2":0.,"lox":0.}
    vented=delivered=energy_error=peak=surplus=0.
    streak=0
    max_cooling=0.
    for _ in range(ticks):
        # Proportional vent stress at the observed upper-stage loss scale.
        lost={"lox":fuel["lox"]*.0005,"lh2":fuel["lh2"]*.0032}
        demand=cooling_kw(temp,lost)
        max_cooling=max(demand,max_cooling)
        rate=proc["process_rate"]*min(ph["recipe_mastery_cap"],ph["recipe_warmup_start"]+streak*ph["recipe_warmup_step"])
        batches=min(rate,water/recipe["inputs"]["water_ice"],
                    (rig["propellant_capacity_t"]-sum(fuel.values()))/sum(recipe["outputs"].values()))
        duty=max(0,batches/rate)
        loads=dict(bus=base*HOURS,cooling=min(cooler,demand)*HOURS,production=draw*duty*HOURS,
                   service=offer*HOURS/eff)
        solar=rig["power_gen_kw"]*site["flux"]*ORBITS["leo_freeflyer"][0]*sun
        result=allocate(solar*HOURS,battery,rig["storage_kwh"],loads,ph["battery_roundtrip_efficiency"])
        energy_error+=abs(result["error"])
        battery=result["battery"]
        used=result["used"]
        if used["bus"]+1e-8<loads["bus"]:
            return dict(feasible=False,reason="bus brownout")
        duty=used["production"]/(draw*HOURS)
        heat=rig["heat_gen_kw"]-proc["heat_gen_kw"]+proc["heat_gen_kw"]*recipe["heat_multiplier"]*duty
        heat+=1.15*used["cooling"]/HOURS
        temp=mine.bus_temp(heat,rig["heat_reject_kw"],site["sink"])
        peak=max(peak,temp)
        if not 238<=temp<340:
            return dict(feasible=False,reason="thermal limit")
        fraction=max(0,1-used["cooling"]/(demand*HOURS)) if demand else 0
        for k,q in lost.items():
            fuel[k]+=recipe["outputs"][k]*rate*duty-q*fraction
            vented+=q*fraction
        streak=streak+1 if duty>0 else 0
        water=max(0,water-recipe["inputs"]["water_ice"]*rate*duty)
        delivered+=used["service"]*eff
        surplus+=result["curtailed"]
    if abs(ice-water-sum(fuel.values())-vented)>1e-6 or energy_error>1e-6:
        raise ValueError("depot conservation failure")
    usable=min(fuel[k]/D.HYDROLOX[k] for k in fuel)
    lift=d["ports"]["leo_freeflyer"]["lift"]
    avoided=usable*(lift/54+sum(d["prices"][k]*v for k,v in D.HYDROLOX.items()))
    fixed=rig["import_cost"]*d["ports"]["leo_freeflyer"]["mfg"]+lift
    upkeep=ticks*d["upkeep"]
    margin=avoided-upkeep
    return dict(feasible=True,arrays=arrays,radiators=radiators,capital=round(fixed),mass=rig["mass_t"],
                initial_ice=ice,water_left=water,fuel=fuel,usable=usable,vented=vented,
                peak_k=round(peak,2),cooling_peak_kw=round(max_cooling,2),battery=battery,
                curtailed_kwh=surplus,service_kwh=delivered,service_gross=round(delivered*tariff,2),
                avoided_delivery=round(avoided),max_delivered_ice_price=round(margin/ice,2) if ice else None,
                ten_batch_ice_limit=round((margin-fixed/10)/ice,2) if ice else None,
                free_ice_payback_batches=math.ceil(fixed/margin) if margin>0 else None,
                earth_ice_margin=round(margin-ice*(lift/54+d["prices"]["water_ice"])),
                energy_error=energy_error)


def replicate(d,stock,ticks=40,node="leo_freeflyer"):
    """One solar yard, local supplies only, children start operating the next tick."""
    rig=hardware(d,shipyard_core=1,fabricator=1,solar_array=2,radiator=1)
    bill={k:rig[v] for k,v in mine.BOM_KEYS.items() if rig[v]}
    if any(not math.isfinite(q) or q<0 for q in stock.values()):
        raise ValueError("negative inventory")
    costs=dict(bill)
    costs["structural_parts"]+=d["buffer"]
    remaining=stock.copy()
    events=[]
    units=1
    power=rig["power_gen_kw"]*.66*d["sites"][node]["flux"]
    temp=mine.bus_temp(rig["heat_gen_kw"],rig["heat_reject_kw"],d["sites"][node]["sink"])
    if power<rig["power_draw_kw"] or not 238<=temp<340:
        return dict(blocked="thermal or electrical deficit")
    for tick in range(1,ticks+1):
        count=min(3*units,500-units,*(math.floor((remaining.get(k,0)+1e-9)/q) for k,q in costs.items()))
        if not count:
            break
        for k,q in costs.items():
            remaining[k]=max(0,remaining[k]-q*count)
        events.append(dict(tick=tick,added=count))
        units+=count
    return dict(bom=bill,reserved_parts=(units-1)*d["buffer"],trial_upkeep=(units-1)*ticks*d["upkeep"],units=units,events=events,remaining=remaining,draw_kw=units*rig["power_draw_kw"],
                generation_kw=units*power,missing_next={k:q-remaining.get(k,0) for k,q in costs.items()
                                                        if remaining.get(k,0)<q})


def swarm(d,rate):
    if not math.isfinite(rate) or rate<=0:
        raise ValueError("positive construction rate required")
    tonnes=sum(d["swarm"].values())
    value=sum(d["prices"][k]*q for k,q in d["swarm"].items())
    threshold=math.ceil(.33*tonnes/rate)
    complete=math.ceil(tonnes/rate)
    m=d["sector"]
    own=d["gross"]/capital.price(m)
    full=1e6*.55*HOURS/1000
    # Optimistic revenue proxy with instant curtailment on a 1 MWh grid.
    best=max([0]+[incremental(m,own,i) for i in range(1,int(full)+1)])
    return dict(tonnes=tonnes,rate=rate,materials_proxy=round(value),threshold=threshold,
                completion=complete,full_mwh=full,full_increment=round(incremental(m,own,full)),
                ideal_revenue_proxy=round(max(0,d["remaining"]-threshold)*best))


def study(d):
    m=d["sector"]
    if d["remaining"]<=0 or abs(capital.price(m)-m["clearing_price_usd"])>.01:
        raise ValueError("expired epoch or uncalibrated market")
    farms=[farm(d,n) for n in ORBITS]
    for f in farms:
        curve=scale(d,f["best"])
        f["portfolio"]=max(curve,key=lambda x:x["net"],default=None)
        f["robust"]=max((x for x in curve if x["stress_net"]>0),key=lambda x:x["stress_net"],default=None)
    depots=[depot(d,a,r) for a in range(1,4) for r in range(1,5-a)]
    viable=[x for x in depots if x["feasible"]]
    choice=max(viable,key=lambda x:(round(x["usable"],6),-x["capital"]),default=None)
    cases={}
    if choice:
        for name,args in (("dim",dict(sun=.6)),("uncooled",dict(cooler=0)),
                          ("service_example",dict(tariff=.1,load_kw=100)),("no_water",dict(ice=0))):
            cases[name]=depot(d,choice["arrays"],choice["radiators"],**args)
    example=network(1000,{"mining":(600,.12),"depot":(400,.15),"idle":(100,.04)},.1,
                    d["modules"]["power_beamer"]["beam_capacity_kw"],d["physics"]["power_beam_efficiency"])
    return dict(tick=d["tick"],remaining=d["remaining"],approved_usd=0,dispatch=False,
                farms=farms,depots=depots,preferred_depot=choice,cases=cases,
                replication={n:replicate(d,s,node=n) for n,s in d["station_stock"].items()},
                mining=[extraction(d,g) for g in (.05,.18,.65)],
                commercial=dict(example=example,listings=d["utility_listings"],confirmed_demand_kw=0,credited_income=0),
                swarm=[swarm(d,r) for r in (25,100)])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",type=Path)
    parser.add_argument("--input",type=Path,default=ROOT/"plan/solar-input.json")
    args=parser.parse_args()
    out=capture(args.capture) if args.capture else study(read(args.input))
    print(json.dumps(out,indent=2,allow_nan=False))
