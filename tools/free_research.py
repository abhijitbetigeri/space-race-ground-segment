"""Cash-neutral analysis using cached public data and an immutable ledger backup."""
import json
import math
from pathlib import Path

from company import designs as D
from tools import mine

ROOT=Path(__file__).resolve().parents[1]


def cargo_trial(prices, fixed, recipe, use, capacity):
    """Minimize replacement cost per usable tonne from one recurring supply flight.

    Saturate the lift. At each production level only carry raw inputs still
    missing after stage recovery. No carried-over stock or free logistics.
    """
    if not (capacity>=0 and fixed>0 and use>0):
        raise ValueError("invalid supply conditions")
    room=D.ROCKETS[D.HEAVY]["payload"]-.2
    scrap=mine.SCRAP
    inputs=recipe["inputs"]
    output=recipe["outputs"]["structural_parts"]
    if set(inputs)!={"metals","silicon"} or min(*inputs.values(),output)<=0:
        raise ValueError("unexpected parts recipe")
    if any(not math.isfinite(prices[c]) or prices[c]<=0 for c in (*inputs,"structural_parts")):
        raise ValueError("invalid price")

    def option(metal, silicon, recovery=1., efficiency=1.):
        direct=max(0.,round(room-metal-silicon,3))
        carried=dict(metals=metal,silicon=silicon,structural_parts=direct)
        batches=min((carried[c]+recovery*scrap.get(c,0))/v for c,v in inputs.items())
        # At steady use U, delivery coverage is (direct + scrap + made) / U.
        # Enforce made <= capacity * coverage, including on the baseline.
        raw=output*batches*efficiency
        cap=capacity*efficiency
        produced=raw if cap>=use else min(raw,cap*(direct+recovery*scrap["structural_parts"])/(use-cap))
        total=direct+recovery*scrap["structural_parts"]+produced
        cost=fixed+sum(q*prices[c] for c,q in carried.items())
        return dict(cargo=carried,parts=total,cost=cost,per_tonne=cost/total,
                    fabrication_per_tick=produced*use/total,coverage=total/use)

    baseline=option(0,round(36*inputs["silicon"]/inputs["metals"],2))
    def stress(row):
        c=row["cargo"]
        return option(c["metals"],c["silicon"],.75,.5)["per_tonne"]

    best=safe=baseline
    benchmark=stress(baseline)
    for i in range(1+int((room+scrap["metals"])/inputs["metals"]*100)):
        batch=i/100
        metal=math.ceil(max(0,batch*inputs["metals"]-scrap["metals"])*100-1e-8)/100
        silicon=math.ceil(batch*inputs["silicon"]*100-1e-8)/100
        if metal+silicon>room+1e-8:
            break
        case=option(metal,silicon)
        if case["per_tonne"]<best["per_tonne"]:
            best=case
        if case["per_tonne"]<safe["per_tonne"] and stress(case)<=benchmark:
            safe=case
    return dict(baseline=baseline,best=best,conservative=safe,
                stress_per_tick=use*(benchmark-stress(best)),
                conservative_savings=use*(baseline["per_tonne"]-safe["per_tonne"]),
                savings_per_tick=use*(baseline["per_tonne"]-best["per_tonne"]))


def yards(client,cfg,observations=None):
    """Read only fee-free theater totals, never state or telemetry."""
    result={}
    for h in cfg["hubs"]:
        node=h["node"]
        if node not in ("leo_freeflyer","leo_return"):
            continue
        page=client._request("GET","/v1/company/theater/"+node,
                             params=dict(cursor=0,limit=250),retry=False)
        if page["company_id"]!=cfg["company_id"] or page.get("has_more"):
            continue
        if observations is not None and node in page.get("inventories",{}):
            from tools.orbital_p0 import hub_snapshot
            observations.append(hub_snapshot(node,page["tick"],page["assemblies"].values(),
                                             page["inventories"][node],cfg))
        count=0
        for a in page["assemblies"].values():
            policy=a.get("policy") or {}
            if (a.get("node_id")==node and not a.get("in_transit")
                    and D.kind_of(a.get("label"))==D.YARD and (a.get("health") or 0)>.05
                    and policy.get("enabled") and policy.get("recipe")=="fabricate_parts"):
                count+=a.get("unit_count",1)*min(1.,max(0.,policy.get("duty_cycle",0)))
        result[node]=dict(tick=page["tick"],units=count)
    return result


def scope(board, cat, cfg, audit, observations=None):
    """Estimates are hypotheses. No batch, transaction or approval is created."""
    out=dict(authorized_usd=0,dispatch=False,approval_required=True,options=[])
    if audit and "end" in audit and abs(audit["end"]-board["tick"])>32:
        return dict(out,reason="Resupply receipts out of alignment")
    if not audit or not audit["matched"]:
        return dict(out,reason="Waiting for matched supply receipts")
    fixed=sum(audit["breakdown"].get(c,0) for c in ("rocket","lox","lh2","lch4"))/audit["matched"]
    recipe=next((r for r in cat.get("recipes",[]) if r["id"]=="fabricate_parts"),None)
    if not recipe or not fixed:
        return dict(out,reason="Insufficient recipe or cost data")
    for hub in board["hubs"]:
        spec=next(h for h in cfg["hubs"] if h["node"]==hub["node"])
        use=len(hub["stations"])*cfg["parts_per_station_tick"]
        if not use or not any(a[1]=="yard" and (a[2] or 0)>.05 for a in hub["stations"]):
            continue
        prices=cat["spot_prices_by_hub"][spec["port"]]
        yard=(observations or {}).get(hub["node"])
        if not yard or max(board["tick"],cat["tick"],yard["tick"])-min(board["tick"],cat["tick"],yard["tick"])>32:
            continue
        capacity=yard["units"]*recipe["outputs"]["structural_parts"]*cat["processes"]["physics"]["recipe_mastery_cap"]
        if not capacity:
            continue
        base=cargo_trial(prices,fixed,recipe,use,capacity)
        out["options"].append(dict(node=hub["node"],capacity=capacity,observed=yard["tick"],**base))
    out["reason"]="No paid action proposed. Verify fabrication throughput and execution prices first."
    return out


def cached(directory):
    """No controller, HTTP client, remote operations, or writable service ledger."""
    from tools import industry_watch as watch
    cfg=watch.read(ROOT/"company/config.json")
    board,cat,ranks=[watch.read(directory/(name+".json")) for name in ("board","catalog","ranks")]
    _,mission,_=watch.ledger()
    audit=mission.get("supply_audit")
    source=directory/"yard-counts.json"
    result=scope(board,cat,cfg,audit,watch.read(source) if source.exists() else None)
    if max(board["tick"],cat["tick"],ranks["tick"])-min(board["tick"],cat["tick"],ranks["tick"])>32:
        result.update(options=[],reason="Snapshots out of alignment")
    result.update(ticks=[board["tick"],cat["tick"],ranks["tick"]],audit=audit)
    ours=next(r for r in ranks["leaderboard"] if r["score"]["company_id"]==cfg["company_id"])
    result["rank"]=ours["rank"]
    return result
