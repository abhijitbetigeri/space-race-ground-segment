"""Read-only triage of the free stream, orbital upkeep and lunar options."""
from functools import lru_cache
import math
from math import ceil

from company import designs, fuel
from tools import ice_review, lunar_production as production, lunar_review

SILICON_LOAD = dict(structural_parts=3.4, avionics=3.8, silicon=0.8)
ROBUST_LOAD = dict(structural_parts=3.4, avionics=3.8, silicon=2.0)


def stream(client, company, mission, hubs):
    """Only two unbilled stream reads. Never request company state or telemetry."""
    head = client.stream_page(0, 1)
    if head["company_id"] != company:
        raise ValueError("wrong company")
    page = client.stream_page(max(0,head["latest_seq"]-48), 48)
    if page["company_id"]!=company or page.get("stream_epoch")!=head.get("stream_epoch"):
        raise ValueError("stream changed")
    pulses = {x["tick"]:x["data"] for x in page["packets"] if x["kind"]=="telemetry_pulse"}
    if not pulses:
        raise ValueError("no telemetry pulses")
    first, last = min(pulses), max(pulses)
    span = last-first

    def rate(field):
        start, end = pulses[first].get(field), pulses[last].get(field)
        if span and start is not None and end is not None and end>=start:
            return (end-start)/span

    rocket=mission.get("rocket")
    def ship_at(t):
        if rocket:
            return next((x for x in pulses[t]["assemblies"] if x["assembly_id"]==rocket), None)

    ship=ship_at(last)
    health=[(t,ship_at(t).get("health")) for t in sorted(pulses) if ship_at(t)]
    health=[(t,h) for t,h in health if h is not None]
    change=None
    if len(health)>1 and health[-1][0]==last:
        change=health[-1][1]-health[0][1]
    fleet=pulses[last]["assemblies"]
    telemetry={}
    for hub in hubs:
        node=hub["node"]
        here=[a for a in fleet if a.get("node_id")==node and not a.get("in_transit")
              and designs.kind_of(a.get("label")) in (designs.HUB_COMPUTE,designs.HUB_POWER)]
        bad=[a for a in here if a.get("has_fault") or
             (a.get("power_ratio") is not None and a["power_ratio"]<.99)]
        telemetry[node]=dict(seen=len(here), impaired=len(bad),
                             examples=[a["label"] for a in bad[:3]])
    neighbors=[x for x in fleet if ship and x["assembly_id"]!=rocket and not x.get("in_transit")
               and x.get("node_id")==ship.get("node_id") and designs.is_rocket(x.get("label"))]
    return dict(tick=last,span=span,ice_assay=ice_review.assay(page["packets"]),company=company,rocket=rocket,health_change=change,
                compute=rate("orbital_compute_revenue_usd"),power=rate("beamed_power_revenue_usd"),
                ship={k:ship.get(k) for k in ("fuel_t","health","bus_temp_k","node_id","in_transit","has_fault")} if ship else None,
                telemetry=telemetry,other_rockets=len(neighbors),
                other_fuel=sum(x["fuel_t"] for x in neighbors) if all(x.get("fuel_t") is not None for x in neighbors) else None)


def upkeep(board,cfg,pulse):
    rows=[]
    for hub in board["hubs"]:
        n=len(hub["stations"])
        due=[a for a in hub["stations"] if a[2] is not None and a[2]<cfg["repair_below"]]
        severe=sum(a[2]<.66 for a in due)
        use=n*cfg["parts_per_station_tick"]
        remaining=hub["parts_t"]-1.1*len(due)
        runway=math.floor(max(0,remaining)/use) if use else None
        gap=remaining-cfg["supply_horizon_ticks"]*use
        info=(pulse or {}).get("telemetry",{}).get(hub["node"])
        alerts=[]
        if not hub["contact"]:
            alerts.append("No contact")
        if n and not any(a[1]=="yard" and (a[2] or 0)>.05 for a in hub["stations"]):
            alerts.append("Yard unavailable")
        if info and info["impaired"]:
            alerts.append("Check power and faults")
        if gap<0:
            alerts.append("Protect repair stock")
        if hub["avionics_t"]<.32*severe:
            alerts.append("Insufficient repair avionics")
        rows.append(dict(node=hub["node"],due=len(due),severe=severe,runway=runway,
                         gap=round(gap,3),alerts=alerts,pulse=info))
    return sorted(rows,key=lambda x:x["gap"])


@lru_cache(maxsize=16)
def productivity(manifest):
    """Stress day and night starts with and without a salvage shortfall."""
    result={}
    for share in (1,.9,.75):
        trials=[production.trial(dict(manifest),"medium",True,True,phase,yield_fraction=share)
                for phase in (0,54)]
        result[str(share)]=[t["copies"] for t in trials]
    return result


def staging_check(need, cargo, spec):
    """Sensitivity at the configured delta-v with an empty depot and no ship LH2."""
    oxygen=max(0,1.04*need*designs.HYDROLOX["lox"]-30)
    room=fuel.TANKER_LOAD*spec["max_stores"]
    # The last flight orders at a nominal 17 ticks to departure. Include the
    # local depot margins and protect the configured dry-stock floors.
    lead=fuel.MIN_LEAD+fuel.TANKER_LEAD
    hydrogen=need*designs.HYDROLOX["lh2"]*math.exp(designs.LH2_BOILOFF*lead)
    hydrogen=ceil((hydrogen*1.15+3)*1000)/1000
    dry=sum(v+spec.get("keep",{}).get(k,0) for k,v in cargo.items())
    total=hydrogen+dry
    return dict(oxygen=round(oxygen,3),headroom=round(room-oxygen,3),
                stores=ceil(max(0,oxygen-1)/fuel.TANKER_LOAD),
                tolerance=round(room+1-oxygen,3),hydrogen=hydrogen,
                supply_lifts=ceil(total/fuel.TANKER_LOAD),
                dry_credit=round(max(0,total-fuel.TANKER_LOAD),3))


def compare_loads(cat,spec,mission,now,pulse,review):
    if (not review.get("first") or spec.get("kits")!=["mn_factory_s_v1"]
            or spec["dest"]!="malapert_ridge" or not spec.get("land")):
        return []
    ship=(pulse or {}).get("ship")
    if ship and (ship.get("in_transit") or ship.get("node_id")!=spec["from"]):
        return []
    available=ship.get("fuel_t") if ship else None
    if available is not None and not 0<=available<=sum(fuel.CAP.values()):
        available=None
    rows=[]
    for name,cargo in (("Configured",spec["cargo"]),
                       ("2 t silicon",ROBUST_LOAD),
                       ("0.8 t silicon",SILICON_LOAD),
                       ("Minimum buffer",dict(structural_parts=3.4,avionics=3.8))):
        candidate=dict(spec,cargo=cargo)
        # Keep the mission's fuel observation separate from alternate payloads.
        plan=lunar_review.scan(cat,candidate,now)
        best=next(iter(plan["choices"]),None)
        lower=plan["minimum_burn"]
        # This optimistic lower bound ignores all waiting losses and fuel mixture.
        # No depot stock or other spacecraft is assumed available.
        gap=max(0,lower-available) if available is not None and lower is not None else None
        copies=productivity(tuple(sorted(cargo.items())))
        # Sensitivity using the oxygen-first planner parameters. Stock is unknown.
        staging=None
        if spec.get("max_dv_km_s") and spec.get("max_stores") is not None:
            need=fuel.departure_fuel(plan["payload"],True,spec["max_dv_km_s"])
            staging=staging_check(need,cargo,spec)
        rows.append(dict(name=name,cargo=cargo,staging=staging,payload=round(plan["payload"],3),count=plan["count"],
                         departure=best["tick"] if best else None,minimum=lower,ship_gap=gap,
                         start_fuel=sum(best["target"].values()) if best else None,copies=copies))
    return rows


def priorities(cat,board,cfg,spec,mission,now,pulse,review,holds):
    valid=bool(pulse and pulse["company"]==cfg["company_id"] and pulse["rocket"]==mission.get("rocket")
               and 0<=now-pulse["tick"]<=32)
    if not valid:
        pulse=None
    maintenance=upkeep(board,cfg,pulse)
    choices=compare_loads(cat,spec,mission,now,pulse,review)
    reasons=[]
    if not valid:
        reasons.append("Fresh fleet pulse unavailable")
    if holds:
        reasons.append("Refresh conflicting sources")
    for h in maintenance:
        if h["alerts"]:
            reasons.append(h["node"]+" · "+", ".join(h["alerts"]))
    ship=(pulse or {}).get("ship")
    if ship and (ship.get("has_fault") or (ship.get("health") is not None and ship["health"]<cfg["repair_below"])):
        reasons.append("Review ship wear before transfer")
    if choices and choices[0]["staging"] and choices[0]["staging"]["headroom"]<0:
        reasons.append("Configured oxygen target exceeds lift capacity before tolerance")
    if choices and all(r["ship_gap"] is not None and r["ship_gap"]>0 for r in choices):
        reasons.append("Ship fuel alone cannot cover any tested load")
    if choices and mission.get("tankers",0)>=spec.get("max_tankers",0):
        reasons.append("Tanker allowance exhausted")
    return dict(pulse=pulse,maintenance=maintenance,loads=choices,reasons=reasons)
