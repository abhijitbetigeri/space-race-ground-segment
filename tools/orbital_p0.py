"""Offline orbital appraisal, expansion and market comparisons. No execution path."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from company import designs as D
from tools import mine

ROOT = Path(__file__).resolve().parents[1]
KINDS = (D.BANK, D.YARD, D.HUB_POWER, D.HUB_COMPUTE)
# Share of list price a new unit scores in orbit. Salvage factor 0.8 for a bank, seen on 1, 5 and 10 units (ticks 121408, 121426, 120853).
# Times 1.10 for a working station, seen on a static factory (tick 137001); the other three station kinds are taken to follow it.
CREDIT = {D.BANK:.80, D.YARD:.88, D.HUB_POWER:.88, D.HUB_COMPUTE:.88}
TRIAL = 40
LIMIT = 500


def hub_snapshot(node, tick, rows, stock, cfg):
    """Reduce the free theater page to aggregate spare inputs and expandable assets."""
    assets = {}
    units = due = severe = 0
    for row in rows:
        if row.get("in_transit") or row.get("node_id",node)!=node:
            continue
        kind = D.kind_of(row.get("label"))
        n = row.get("unit_count",1)
        health = row.get("health")
        if type(n) is not int or n<1 or health is None or not 0<=health<=1:
            raise ValueError("unverified fleet")
        units += n
        due += n*(health<cfg["repair_below"])
        severe += n*(health<.66)
        policy = row.get("policy") or {}
        if (kind not in KINDS or health<cfg["repair_below"] or row.get("active_fault")
                or not policy.get("enabled") or (row.get("last_power_ratio") or 0)<.99):
            continue
        a = assets.setdefault(kind, dict(units=0,room=0))
        a["units"] += n
        a["room"] += max(0,LIMIT-n)
    burn = cfg["parts_per_station_tick"]
    reserve = dict(structural_parts=units*burn*(cfg["supply_horizon_ticks"]+TRIAL)+1.1*due,
                   avionics=max(20,cfg["avionics_target_t"])+.32*severe,
                   silicon=cfg.get("silicon_target_t",0))
    keep=Counter()
    for spec in cfg.get("expeditions",[]):
        if spec["name"] not in cfg.get("abandoned",[]) and spec["from"]==node:
            for k,q in spec.get("keep",{}).items():
                keep[k]=max(keep[k],q)
            for k,q in spec.get("cargo",{}).items():
                reserve[k] = reserve.get(k,0)+q
    for k,q in keep.items():
        reserve[k]=max(reserve.get(k,0),q)
    if any(not math.isfinite(v) or v<0 for v in stock.values()):
        raise ValueError("bad inventory")
    available = {k:math.floor(max(0,v-reserve.get(k,0))*100)/100 for k,v in stock.items()
                 if k in {*mine.BOM_KEYS,"metals","silicon"}}
    return dict(node=node,tick=tick,assets=assets,available=available,
                buffer=burn*(cfg["supply_horizon_ticks"]+TRIAL),
                reserve_short=any(stock.get(k,0)<reserve[k] for k in ("structural_parts","avionics")))


def material_value(items,prices):
    return sum(q*prices[k] for k,q in items.items())


def appraise(cat):
    modules = {m["kind"]:m for m in cat["modules"]}
    company = cat["economy"]["company"]
    if company["local_fab_cash_overhead"] != 0:
        raise ValueError("remeasure fabrication fees")
    market = cat["economy"]["market"]
    prices = {k:v*company["inventory_liquidation_factor"]*
              (market["orbital_earth_return_discount"] if k in mine.DISCOUNTED else 1)
              for k,v in market["base_prices"].items()}
    designs = {}
    for kind in KINDS:
        spec=D.STATIONS[kind]
        parts=[modules[k] for k in [spec.get("frame","frame_orbital"),*spec["modules"]]]
        bom={k:round(sum(p[field] for p in parts),6) for k,field in mine.BOM_KEYS.items()}
        bom={k:v for k,v in bom.items() if v}
        basis=sum(p["import_cost"] for p in parts)
        consumed=material_value(bom,prices)
        worth=CREDIT[kind]*basis
        designs[kind]=dict(bom=bom,basis=basis,credit=CREDIT[kind],stock_credit_lost=round(consumed,2),
                           break_even_basis_fraction=round(consumed/worth,5),
                           net_full=round(worth-consumed,2),net_zero=-round(consumed,2),
                           net_per_input_t=round((worth-consumed)/sum(bom.values()),2))
    return designs,prices


def share(design):
    """An input saved before the credit was measured carries none and replays at the 1.10 it was made with."""
    return design.get("credit",1.10)


def expand(hub, designs, factor=1., throughput=3, upkeep=0):
    """Bounded integer search over existing solar banks and yards, never new assemblies."""
    if not 0<=factor<=1 or type(throughput) is not int or throughput<1:
        raise ValueError("invalid sensitivity")
    stock=hub["available"]
    assets=hub["assets"]
    gain={k:share(v)*factor*v["basis"]-v["stock_credit_lost"]-TRIAL*upkeep for k,v in designs.items()}
    def maximum(kind, have):
        req=designs[kind]["bom"]
        return min(assets.get(kind,{}).get("room",0),
                   *(math.floor((have.get(k,0)+1e-8)/(q+(hub["buffer"] if k=="structural_parts" else 0)))
                     for k,q in req.items()))
    caps={k:maximum(k,stock) for k in designs}
    yards=assets.get(D.YARD,{}).get("units",0)
    best=dict(net=0,banks=0,yards=0,elapsed=0,schedule=[],consumed={},extra_reserve=0)
    if not yards or hub["reserve_short"]:
        return dict(best,material_caps=caps,blocked=True)
    for added in range(caps[D.YARD]+1):
        have=Counter(stock)
        for k,q in designs[D.YARD]["bom"].items():
            have[k]-=added*q
        have["structural_parts"]-=added*hub["buffer"]
        schedule=[]
        left=added
        for tick in range(1,TRIAL+1):
            capacity=(yards+added-left)*throughput
            new=min(left,capacity)
            left-=new
            schedule.append(dict(tick=tick,yards=new,banks=0,capacity=capacity))
            if not left:
                break
        if left:
            break
        bank_capacity=capacity-new+(TRIAL-tick)*(yards+added)*throughput
        banks=min(maximum(D.BANK,have),bank_capacity) if gain[D.BANK]>0 else 0
        net=round(added*gain[D.YARD]+banks*gain[D.BANK],2)
        if net<=best["net"]:
            continue
        remain=banks
        while remain:
            last=schedule[-1]
            n=min(remain,last["capacity"]-last["yards"])
            last["banks"]=n
            remain-=n
            if remain:
                schedule.append(dict(tick=len(schedule)+1,yards=0,banks=0,capacity=(yards+added)*throughput))
        consumed=Counter()
        for kind,n in ((D.BANK,banks),(D.YARD,added)):
            for k,q in designs[kind]["bom"].items():
                consumed[k]+=q*n
        best=dict(net=net,banks=banks,yards=added,elapsed=len(schedule),schedule=schedule,
                  consumed={k:round(v,4) for k,v in consumed.items()},
                  extra_reserve=round((banks+added)*hub["buffer"],4))
    return dict(best,material_caps=caps,blocked=False)


def sensitivity(plan, designs, upkeep):
    """Revalue the identical build plan, including a full trial of marginal upkeep."""
    added = {D.YARD:plan["yards"], D.BANK:plan["banks"]}
    cost = sum(n*designs[k]["stock_credit_lost"] for k,n in added.items())
    trial_cost = sum(added.values())*upkeep*TRIAL
    worth = sum(n*share(designs[k])*designs[k]["basis"] for k,n in added.items())
    return dict(trial_upkeep=trial_cost,
                after_upkeep={str(percent):round(worth*percent/100-cost-trial_cost,2)
                              for percent in (0,50,100)},
                break_even_fraction=round((cost+trial_cost)/worth,5) if worth else None)


def matched_appraisal(record):
    """Isolated difference versus a control, cash already included in observed NEV."""
    if record.get("isolated") is not True or record.get("confirmed") is not True:
        return None
    if not all(type(record.get(k)) in (int,float) and math.isfinite(record[k])
               for k in ("before","after","control_before","control_after","start","end")):
        return None
    if not record.get("receipt") or record["end"]<=record["start"]:
        return None
    if type(record.get("units")) is not int or record["units"]<=0:
        return None
    delta = (record["after"]-record["before"])-(record["control_after"]-record["control_before"])
    if not math.isfinite(delta):
        return None
    return dict(net=delta, per_unit=delta/record["units"])



def fill(orders,side,commodity,tonnes):
    levels=sorted((r for r in orders if r["side"]==side and r["commodity"]==commodity),
                  key=lambda r:r["limit_price"],reverse=side=="buy")
    total=0
    for r in levels:
        take=min(tonnes,r["remaining_qty"])
        total+=take*r["limit_price"]
        tonnes-=take
        if tonnes<=1e-8:
            break
    return total, max(0,tonnes)


def quote(inputs,outputs,local,orders,prices,fee,batches):
    cost=0
    missing={}
    cash=0
    for k,q in inputs.items():
        # Treat local inventory as an alternative ask at its forgone stock credit.
        q*=batches
        cheap=[o for o in orders if o["limit_price"]*(1+fee)<prices[k]]
        _,left=fill(cheap,"sell",k,q)
        used=min(left,local.get(k,0))
        paid,unfilled=fill(orders,"sell",k,q-used)
        cash+=paid*(1+fee)
        cost+=used*prices[k]+paid*(1+fee)
        if unfilled>1e-8:
            missing[k]=round(unfilled,6)
    revenue=0
    unsold={}
    for k,q in outputs.items():
        gross,left=fill(orders,"buy",k,q*batches)
        revenue+=gross*(1-fee)
        if left>1e-8:
            unsold[k]=round(left,6)
    return dict(batches=batches,missing=missing,unsold=unsold,
                cash_required=None if missing else round(cash,2),
                input_cost=None if missing else round(cost,2),
                quoted_margin=None if missing or unsold else round(revenue-cost,2))


def routes(hub,book,recipes,prices,tick,company):
    ids=[o["id"] for o in book["orders"] if "id" in o]
    if len(ids)!=len(set(ids)):
        raise ValueError("duplicate order")
    orders=[o for o in book["orders"] if o["node_id"]==hub["node"] and o["company_id"]!=company
            and o["created_tick"]<=tick<o["expires_tick"] and o["remaining_qty"]>0]
    if any(not math.isfinite(o[k]) or o[k]<=0 for o in orders for k in ("remaining_qty","limit_price")):
        raise ValueError("invalid quote")
    fee=book["clearing_fee_bps"]/10000
    study=[]
    for recipe in recipes:
        if recipe["required_module"]!="fabricator":
            continue
        inputs,outputs=recipe["inputs"],recipe["outputs"]
        if not inputs or not outputs or any(not math.isfinite(q) or q<=0 for q in (*inputs.values(),*outputs.values())):
            raise ValueError("invalid recipe")
        local=hub["available"]
        batches=min(math.floor((local.get(k,0)+1e-8)/q) for k,q in inputs.items())
        one=quote(inputs,outputs,local,orders,prices,fee,1)
        best=None
        yards=hub["assets"].get(D.YARD,{}).get("units",0)
        if not hub["reserve_short"]:
            for size in range(1,min(yards,500)+1):
                trial=quote(inputs,outputs,local,orders,prices,fee,size)
                if trial["quoted_margin"] is None:
                    break
                if trial["quoted_margin"]>0 and (not best or trial["quoted_margin"]>best["quoted_margin"]):
                    best=trial
        study.append(dict(recipe=recipe["id"],local_batches=batches,**one,best=best,
                          stock_delta=round(material_value(outputs,prices)-material_value(inputs,prices),2)))
    asks=[o for o in orders if o["side"]=="sell" and o["commodity"]=="metals"]
    tonnes=sum(o["remaining_qty"] for o in asks)
    return dict(asks_t=tonnes,metal_cost_with_fee=round(fill(asks,"sell","metals",tonnes)[0]*(1+fee),2),
                bids=sum(o["side"]=="buy" for o in orders),recipes=study)


def analyze(cat,book,hubs,company,upkeep=260):
    ticks=[cat["tick"],book["tick"],*[h["tick"] for h in hubs]]
    if not hubs or max(ticks)-min(ticks)>2 or len({h["node"] for h in hubs})!=len(hubs):
        raise ValueError("refresh synchronized hub observations")
    if not 0<=book["clearing_fee_bps"]<=10000 or not math.isfinite(upkeep) or upkeep<0:
        raise ValueError("invalid fee or upkeep")
    designs,prices=appraise(cat)
    rows=[]
    for h in hubs:
        if any(not math.isfinite(q) or q<0 for q in h["available"].values()):
            raise ValueError("invalid available stock")
        full=expand(h,designs)
        rows.append(dict(node=h["node"],full=full,full_plan_stress=sensitivity(full,designs,upkeep),
                         half=expand(h,designs,.5,upkeep=upkeep),
                         zero=expand(h,designs,0),slow=expand(h,designs,throughput=1),
                         market=routes(h,book,cat["recipes"],prices,max(ticks),company)))
    ranked=sorted(designs,key=lambda k:-designs[k]["net_per_input_t"])
    return dict(tick=max(ticks),decision="hold",approved_usd=0,designs=designs,
                ranked_per_tonne=ranked,hubs=rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=ROOT/"plan/orbital-p0-input.json")
    parser.add_argument("--appraisal",type=Path,help="Optional isolated before/after measurement")
    args=parser.parse_args()
    report=analyze(**json.loads(args.input.read_text()))
    if args.appraisal:
        report["measured"]=matched_appraisal(json.loads(args.appraisal.read_text()))
    print(json.dumps(report,indent=2,allow_nan=False))
