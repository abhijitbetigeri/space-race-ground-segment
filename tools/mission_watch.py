"""Free theater observations. No controller imports, orders or billed telemetry."""
import json
from company import expedition, fuel


MACHINE = ("node_id","label","blueprint_id","unit_count","health","battery_kwh","last_power_ratio",
           "last_output_note","policy","active_fault")


def calls_for_bids(feed, now):
    if not 0 <= now-feed["tick"] <= 32:
        return dict(status="stale", offers=[])
    offers = [dict(id=r["id"], deadline=r["bid_deadline_tick"], ceiling=r["payout"],
                   bond_at_ceiling=r["payout"]*.1)
              for r in feed["rfps"] if r["accepting_bids"] is True and r["bid_deadline_tick"] > now]
    return dict(status="unverified delivery", offers=offers, credited=0,
                next_tick=feed.get("next_scheduled_rfp_tick"))


def sample(client, company, mission, spec):
    site = mission.get("site")
    node = site or spec["from"]
    if node not in ("leo_freeflyer","malapert_ridge") or not mission.get("rocket"):
        return None
    page = client._request("GET","/v1/company/theater/"+node,
                           params=dict(cursor=0,limit=250),retry=False)
    if page["company_id"] != company or page["has_more"] or node not in page["inventories"]:
        return None
    inv = page["inventories"][node]
    row = dict(tick=page["tick"], node=node, rocket=mission["rocket"])
    if site:
        units = sum(a.get("unit_count",1) for a in page["assemblies"].values()
                    if a.get("node_id")==site and not a.get("in_transit") and (a.get("health") or 0)>.05)
        local=[a for a in page["assemblies"].values() if a.get("node_id")==site and not a.get("in_transit")]
        wrecks=sum(a.get("unit_count",1) for a in local if a.get("health") is not None and a["health"]<=.05)
        factories=sum(a.get("unit_count",1) for a in local if (a.get("health") or 0)>.05
                      and (a.get("label") or "").startswith(("mn-parts-","mn-avionics-")))
        failed=[a for a in local if a.get("health") is not None and a["health"]<=.05
                and (a.get("label") or "").startswith(("mn-parts-","mn-avionics-"))]
        if len(failed)==1:
            row["factory_battery_kwh"]=failed[0].get("battery_kwh")
        # Each machine by itself, from the same free page, for world_state. The totals below stay as they were.
        row["machines"]={k:{f:a.get(f) for f in MACHINE} for k,a in page["assemblies"].items()
                         if a.get("node_id")==site and not a.get("in_transit")}
        row["inventory"]=dict(inv)
        if page.get("payload_kits") is not None:
            row["packed_kits"]=len(page["payload_kits"])
        faults=[]
        for a in local:
            fault=a.get("active_fault") or {}
            if fault.get("anomaly_code")=="thermal_bus":
                sensors=fault.get("sensors") or {}
                faults.append(dict(since=fault.get("since_tick"),temp=sensors.get("bus_temp_k"),
                                   heater=sensors.get("heater_kw_cmd"),power_ratio=a.get("last_power_ratio")))
        return dict(row, units=units, wrecks=wrecks, factories=factories, thermal=faults, stock={k:inv.get(k,0) for k in
                    ("regolith","rare_earths","refined_rare","metals","structural_parts","avionics","water_ice")
                    if k!="water_ice" or k in inv})
    a = page["assemblies"].get(mission["rocket"])
    if not a or a.get("node_id") != node or a.get("in_transit"):
        return None
    hw = a.get("hardware") or {}
    pressures = hw.get("cryo_ullage_kpa") or []
    return dict(row,payload_t=expedition.ExpeditionPlanner._payload(spec),
                aboard={k:a["fuel_"+k+"_t"] for k in fuel.CAP},
                depot={k:inv.get(k,0) for k in fuel.CAP},
                missing={k:round(q-inv.get(k,0),3) for k,q in spec.get("cargo",{}).items() if inv.get(k,0)<q},
                fault=(a.get("active_fault") or {}).get("anomaly_code"), health=a.get("health"),
                pressure=pressures[:2], temp=hw.get("bus_temp_k"), cooler=hw.get("cryocooler_kw_cmd"))


def interval(old, new):
    if not old or not new or any(old.get(k)!=new.get(k) for k in ("node","rocket")):
        return None
    dt = new["tick"]-old["tick"]
    if not 0 < dt <= 64:
        return None
    if "stock" in new and "stock" in old:
        return dict(ticks=dt, unit_change=new["units"]-old["units"],
                    net_stock_t_per_tick={k:(q-old["stock"][k])/dt for k,q in new["stock"].items() if k in old["stock"]})
    if "aboard" not in old or "aboard" not in new:
        return None
    loss={k:(old["aboard"][k]-new["aboard"][k])/dt for k in fuel.CAP}
    if min(loss.values())<0 or any(len(r["pressure"])<2 or min(r["pressure"])<=285 for r in (old,new)):
        return None
    if not new.get("temp") or new.get("cooler") is None:
        return None
    extra=0
    for k,boil,latent in (("lox",90.2,59.2),("lh2",20.3,123.9)):
        cop=min(1.2,max(.005,.28*boil/max(15,new["temp"]-boil)))
        extra+=loss[k]*latent/(8.64*cop)
    return dict(ticks=dt, observed_loss_t_per_tick=loss, cooling_kw_if_all_vented=extra+new["cooler"])


def record(directory, client, company, mission, spec, save):
    new=sample(client,company,mission,spec)
    if not new:
        return
    path=directory/"mission-observation.json"
    old=json.loads(path.read_text()) if path.exists() else None
    if old and old["tick"]>=new["tick"]:
        return
    new["interval"]=interval(old,new)
    save(path,json.dumps(new,allow_nan=False))


def diagnose(obs, mission, now):
    if not obs or obs["rocket"] != mission.get("rocket") or not 0<=now-obs["tick"]<=32:
        return []
    if "stock" in obs:
        if not mission.get("site") or mission["site"]!=obs["node"]:
            return []
        rows=["Site units observed "+str(obs["units"])]
        if obs.get("interval"):
            i=obs["interval"]
            rows.append(f'Unit change {i["unit_change"]:+} in {i["ticks"]} ticks')
            rows.extend(f"{k} {v:+.4f} t/tick net stock" for k,v in i["net_stock_t_per_tick"].items() if v)
        return rows
    if mission.get("site") or mission.get("sent"):
        return []
    rows=[]
    if obs.get("interval") and "cooling_kw_if_all_vented" in obs["interval"]:
        i=obs["interval"]
        rows.append(f'Observed LH₂ decline {i["observed_loss_t_per_tick"]["lh2"]:.3f} t/tick · vent-only estimate {i["cooling_kw_if_all_vented"]:.1f} kW')
    if obs["fault"]:
        rows.append("Fault "+obs["fault"])
    if obs["pressure"] and max(obs["pressure"])>285:
        rows.append(f'Vent threshold exceeded · {max(obs["pressure"]):.0f} kPa · {obs["cooler"]} kW')
    if obs["missing"]:
        rows.append("Cargo missing · "+", ".join(f"{q} t {k}" for k,q in obs["missing"].items()))
    return rows


def repair_audit(db, end):
    """Compare equal receipt intervals around the change in supply policy."""
    import re
    from tools.podium import supply_audit
    start=db.execute("""select min(tick) from commitments where state='closed'
        and reason like 'Supply flight to %: propellant to dodge debris%' and tick<=?""",(end,)).fetchone()[0]
    if start is None or end-start<30:
        return None
    span=min(250,end-start)
    def period(last):
        supply=supply_audit(db,last,span)
        count=unpriced=0
        parts=0.
        for (raw,) in db.execute("""select receipts from orders where tick between ? and ?
                and state in ('done','failed') and actions like '%repair_assembly%'""",(last-span-20,last)):
            for r in json.loads(raw or "[]"):
                summary=r.get("summary") or ""
                if not r.get("ok") or not last-span < (r.get("tick") or 0) <= last or "repair restored" not in summary:
                    continue
                count+=1
                match=re.search(r"([0-9.]+)t parts",summary)
                if match:
                    parts+=float(match[1])
                else:
                    unpriced+=1
        return dict(end=last, repairs=count, parts_t=round(parts,2), missing=unpriced,
                    matched=supply["matched"],excluded=supply["excluded"],
                    supply_usd_tick=round(supply["recorded"]/span) if supply["matched"] else None)
    return dict(first_order=start,span=span,before=period(start-1),after=period(end))


def last_lift(obs, choice):
    """Stress a late top-up using recent net tank declines and zero future depot credit."""
    from company import depot, designs
    from math import ceil
    rates=(obs.get("interval") or {}).get("observed_loss_t_per_tick")
    wait=choice["tick"]-obs["tick"]
    if not rates or wait<fuel.TANKER_LEAD+fuel.MIN_LEAD:
        return None
    dry=sum(obs["missing"].values())
    cases=[]
    for scale in (1,1.25):
        short={}
        for k in fuel.CAP:
            remaining=max(0,obs["aboard"][k]-rates[k]*scale*wait)
            need=choice["required"]*designs.HYDROLOX[k]
            if need>remaining:
                short[k]=need-remaining
        mass=dry+sum(q*(depot.LOX_MARGIN if k=="lox" else depot.LH2_MARGIN)+depot.SPARE
                     for k,q in short.items())
        cases.append(dict(scale=scale,tonnes=round(mass,3),lifts=ceil(mass/fuel.TANKER_LOAD)))
    return dict(departure=choice["tick"],latest_nominal_dispatch=choice["tick"]-fuel.MIN_LEAD-fuel.TANKER_LEAD,
                cases=cases)
