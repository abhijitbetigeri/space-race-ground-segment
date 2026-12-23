"""Offline Malapert starter and expansion trials. No simulation API or dispatcher."""
import argparse
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path

from company import mine as planner
from tools import mine as sim

ROOT = Path(__file__).resolve().parents[1]
TASKS = ("ore","smelt","parts")
RIGS = {t:planner.blueprint_for(t,"s") for t in TASKS}
MATERIALS = ("structural_parts","avionics")
HORIZON = 410


def selected(cfg):
    """Never reuse a previous ship's receipts for a replacement expedition."""
    for key,phase in (("expeditions","Active plan"),("expeditions_on_hold","On hold")):
        for spec in cfg.get(key,[]):
            if (spec.get("mine") is not None and spec.get("body")=="moon"
                    and spec["name"] not in cfg.get("abandoned",[])):
                return spec,phase
    return None,"No lunar plan"


def bill(tasks):
    return {c:round(sum(planner.BLUEPRINTS[RIGS[t]]["bom"][c] for t in tasks),4)
            for c in MATERIALS}


def trial(cargo, grade, salvage, expand, phase=0, ticks=HORIZON, rotate=False, yield_fraction=1,
          reserves=math.inf, cadence=1):
    if not 0<=yield_fraction<=1:
        raise ValueError("invalid salvage fraction")
    if type(cadence) is not int or cadence<1 or not reserves>=0:
        raise ValueError("invalid cadence or reserve")
    site = sim.make_site("ridge",grade,reserves=reserves)
    rigs = {t:sim.Blueprint(k,**Counter(planner.BLUEPRINTS[k]["modules"])) for t,k in RIGS.items()}
    cx = sim.Complex(site,rigs,start_tick=phase)
    cx.land([(rigs["parts"],"parts",1)],cargo,scrap=False)
    milestones = {}
    starter = ["ore","smelt"]
    pending = []
    copies = 0
    reserve = bill(TASKS)
    peak = 0
    for elapsed in range(1,ticks+1):
        if elapsed==16 and salvage:
            if yield_fraction==1:
                cx.wrecks = 1
            else:
                share=min(yield_fraction,max(0,cx.cap()-cx.used())/sum(sim.SCRAP.values()))
                for material,tons in sim.SCRAP.items():
                    cx.add(material,tons*share,"in")
        # Compare the default ore role with switching the existing miner to rare
        # extraction while the refinery has a regolith buffer.
        if rotate and not starter:
            miner = next(a for a in cx.asms if a.task in ("ore","rare"))
            if cx.inv.get("regolith",0) >= 15 and cx.inv.get("rare_earths",0) < 4:
                miner.task = "rare"
            elif cx.inv.get("regolith",0) <= 4 or cx.inv.get("rare_earths",0) >= 6:
                miner.task = "ore"
        cx.step()
        peak=max(peak,max(a.temp for a in cx.asms))
        for output in ("structural_parts","avionics"):
            if cx.led["made"].get(output,0)>0:
                milestones.setdefault(output,elapsed)
        if cx.tick % cadence:
            continue
        if starter:
            task = starter[0]
            if cx.affordable(rigs[task]) and cx.build_cap()>0:
                cx.build(rigs[task],task,1)
                milestones[task]=elapsed
                starter.pop(0)
            continue
        if not expand:
            continue
        if not pending and all(cx.inv.get(c,0)>=q and
                cx.led["made"].get(c,0)-cx.led["repaired"].get(c,0)>=(copies+1)*q
                for c,q in reserve.items()):
            pending=list(TASKS)
        if pending and cx.build_cap()>0 and cx.affordable(rigs[pending[0]]):
            task=pending.pop(0)
            current=next(a.task for a in cx.asms if a.bp is rigs[task])
            cx.build(rigs[task],current,1)
            if not pending:
                copies+=1
                milestones.setdefault("copy",elapsed)
    values={}
    for basis in ("zero","bom","import"):
        cx.basis=basis
        values[basis]=cx.value()
    return dict(copies=copies, units=sum(a.units for a in cx.asms), milestones=milestones,
                values=values, mined=cx.led["mined"], made=cx.led["made"], built=cx.led["built"],
                inventory=cx.inv, repairs=cx.led["repaired"], peak_k=peak,
                mass_error=cx.mass_error(), energy_error=cx.energy_error(),
                recovered=cx.led["in"].get("structural_parts",0)-cargo.get("structural_parts",0))


def paired(cargo, grade, salvage, phase=0, rotate=False):
    base, growth=[trial(cargo,grade,salvage,x,phase,rotate=rotate) for x in (False,True)]
    delta={k:round(v-base["values"][k],2) for k,v in growth["values"].items()}
    return dict(grade=grade,salvage=salvage,phase=phase,rotate=rotate,ticks=HORIZON,
                delta=delta,base=base,growth=growth)


@lru_cache(maxsize=8)
def forecast(manifest):
    cargo=json.loads(manifest)
    starter=bill(TASKS[:2])
    return dict(starter=starter,copy=bill(TASKS),cargo=cargo,
                missing={c:round(max(0,q-cargo.get(c,0)),4) for c,q in starter.items()},
                cases=[paired(cargo,"medium",False)]+
                      [paired(cargo,g,True,phase,rotate) for rotate in (False,True)
                       for g in ("low","medium","high") for phase in (0,54)])


def builds(db, mission):
    """Trace only matched local builds for this mission and surface node."""
    site = mission.get("site")
    if not site:
        return []
    matched = {}
    events = []
    query = """select key,actions,receipts from orders
               where planner='mine' and state='done' and tick>=? order by tick,rowid"""
    for key,actions,receipts in db.execute(query,(mission.get("down",mission.get("since",0)),)):
        if not key.startswith(f"mine-{site}-"):
            continue
        batch,results=json.loads(actions),json.loads(receipts or "[]")
        if len(batch)!=len(results):
            continue
        for idx,(a,r) in enumerate(zip(batch,results)):
            if r.get("ok") is not True or type(r.get("tick")) is not int:
                continue
            if a["kind"]=="deploy_kit" and a.get("label") in mission.get("kits",[]):
                if r.get("created_id"):
                    matched[r["created_id"]]=RIGS["parts"]
                continue
            if a.get("use_local_fabrication") is not True:
                continue
            if a["kind"]=="build_assembly" and a.get("node_id")==site:
                bp=a["blueprint_id"]
                count=1
                if r.get("created_id"):
                    matched[r["created_id"]]=bp
            elif a["kind"]=="expand_facility":
                bp=matched.get(a.get("assembly_id"))
                count=a["add_units"]
            else:
                continue
            if bp in planner.BLUEPRINTS and type(count) is int and count>0:
                events.append(dict(tick=r["tick"],receipt=f"{key}/{idx}",bp=bp,units=count))
    return events


def appraisal(record, mission, now):
    """Site-only valuation change for an isolated, verified expansion interval."""
    result=dict(status="Awaiting isolated appraisals",net=None,per_tick=None)
    if not mission.get("site"):
        return dict(result,status="Awaiting landing")
    if not record:
        return result
    if (record.get("site")!=mission["site"] or record.get("isolated") is not True
            or record.get("complete") is not True):
        return dict(result,status="Unverified cost or attribution")
    try:
        start,end=record["start"],record["end"]
        if not (type(start) is int and type(end) is int and mission.get("down",0)<=start<end<=now):
            raise ValueError
        events=[e for e in mission["builds"] if start<e["tick"]<=end]
        ids=record["receipts"]
        if not events or sorted(ids)!=sorted(e["receipt"] for e in events):
            return dict(result,status="Receipt mismatch")
        units=sum(e["units"] for e in events)
        if record["units_added"]!=units:
            return dict(result,status="Unit count mismatch")
        def amount(obj,key):
            x=obj[key]
            if type(x) not in (int,float) or not math.isfinite(x) or x<0:
                raise ValueError
            return x
        def total(side):
            return amount(side,"assets")+amount(side,"inventory")+amount(side,"sales")-amount(side,"expenses")
        net=total(record["after"])-total(record["before"])-total(record["control_after"])+total(record["control_before"])
        if not math.isfinite(net):
            raise ValueError
        return dict(status="Matched expansion",net=net,per_tick=net/(end-start),per_unit=net/units)
    except (KeyError,TypeError,ValueError,OverflowError):
        return dict(result,status="Invalid appraisal interval")


def report(spec, mission, record, now):
    events=mission.get("builds",[])
    counts=Counter()
    for e in events:
        counts[e["bp"]]+=e["units"]
    actual=appraisal(record,mission,now)
    result=dict(actual=actual,counts=dict(counts),units=sum(counts.values()),
                sets=min(counts[k] for k in RIGS.values()))
    if spec.get("kits")!=[RIGS["parts"]] or spec["dest"]!="malapert_ridge":
        return result
    model=forecast(json.dumps(spec["cargo"],sort_keys=True))
    cases=[]
    for row in model["cases"]:
        growth=row["growth"]
        cases.append(dict(grade=sim.GRADES[row["grade"]]["rare_earths"],phase=row["phase"],
                          rotate=row["rotate"],salvage=row["salvage"],copies=growth["copies"],
                          first=growth["milestones"].get("copy"),delta=row["delta"]))
    return dict(result,cases=cases,ticks=HORIZON,missing=model["missing"],copy=model["copy"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,help="JSON cargo in tonnes for the small factory kit")
    args=parser.parse_args()
    cfg=json.loads((ROOT/"company/config.json").read_text())
    spec,_=selected(cfg)
    if not spec and not args.manifest:
        parser.error("no lunar plan available, specify --manifest")
    cargo=json.loads(args.manifest.read_text()) if args.manifest else spec["cargo"]
    if any(k not in sim.PRICE or not math.isfinite(v) or v<0 for k,v in cargo.items()):
        parser.error("invalid cargo")
    print(json.dumps(forecast(json.dumps(cargo,sort_keys=True)),indent=2,allow_nan=False))
