"""Offline trajectory and replication comparison. No launches."""
import argparse
import json
from company import astro
from tools import industry, mine


def paths(dest, start, end):
    for tick in range(start,min(start+1001,end),50):
        for hours in range(240 if dest.startswith("nea_") else 4500,21001,480):
            try:
                leg = astro.transfer(mine.CAT,"leo_freeflyer",dest,tick,hours)
            except astro.LambertError:
                continue
            p = astro.payload(leg.dv_total+.2,astro.STAGES["lh2_ntp"])
            if leg.arrive_tick < end and p.burn_hours <= hours and p.payload_t >= 3:
                yield leg.arrive_tick,tick,hours,p.payload_t


def choose(routes, mass, staged):
    for arrival, depart, hours, cap in sorted(routes):
        if cap < mass+(0 if staged else 3):
            continue
        if not staged:
            return depart,hours,None
        for t,d,h,payload in sorted(routes):
            if payload >= 3 and t <= arrival and abs(d-depart)>=14:
                return depart,hours,(d,h)
    return None


def portfolio(rows,start,end):
    """Nonoverlapping launch slots. Fixed opportunity cost per shared construction slot."""
    selected=[]
    for row in sorted((r for r in rows if r.get("delta") and not r["staged"]),
                      key=lambda r:-r["delta"]["materials"]):
        if row["delta"]["materials"]<=0 or any(
                r["site"]==row["site"] or abs(r["depart"]-row["depart"])<50 for r in selected):
            continue
        selected.append(row)
    trials=[]
    for n in range(1,len(selected)+1):
        for mode in ("independent","shared","stress"):
            total={k:0 for k in ("materials","zero","import_cost")}
            costs=0
            sites=[]
            for i,row in enumerate(selected[:n]):
                shared=mode!="independent"
                stress=mode=="stress"
                s=industry.Scenario(start=start,depart=row["depart"],hours=row["hours"],
                    dest=row["site"],arrays=row["arrays"],horizon=end-start,
                    rare_grade=.004 if stress else .02,reserves_t=50000 if stress else 500000,
                    production_exponent=.8 if stress else 1.,stride=n if shared else 1,
                    slot=i if shared else 0,reserved=costs)
                run=industry.simulate(s)
                if run["blocked"]:
                    break
                if abs(run["mass_error_t"])>1e-5 or abs(run["energy_error_kwh"])>.01:
                    raise ValueError("conservation error")
                costs+=run["commitment_usd"]
                sites.append(dict(site=row["site"],depart=s.depart,units=run["units"],stop=run["stop"]))
                for key in total:
                    total[key]+=run["nev_delta_usd"][key]
            if len(sites)==n:
                trials.append(dict(mode=mode,sites=sites,cost=costs,delta={k:round(v) for k,v in total.items()}))
    return trials


def search(start,end):
    if end <= start:
        raise ValueError("epoch elapsed")
    out=[]
    for dest in sorted(n["id"] for n in mine.CAT["nodes"] if n["id"].startswith(("belt_","nea_"))):
        routes=list(paths(dest,start,end))
        for arrays in (1,2,4,8):
            mass=industry.blueprint("solar",arrays).mass
            for staged in (False,True):
                choice=choose(routes,mass,staged)
                row=dict(site=dest,arrays=arrays,staged=staged,seed_t=mass,
                         max_payload=max((r[3] for r in routes),default=0))
                out.append(row)
                if not choice:
                    row["stop"]="no matching transfer"
                    continue
                depart,hours,support=choice
                scenario=industry.Scenario(start=start,depart=depart,hours=hours,dest=dest,
                    arrays=arrays,horizon=end-start,reserves_t=500000)
                r=industry.simulate(scenario,support_delivery=support)
                row.update(depart=depart,hours=hours,support=support,arrival=r["transfer"]["arrive_tick"],
                           cost=r["commitment_usd"],units=r["units"],first=r["first_copy_tick"],
                           stop=r.get("stop") or r["blocked"],delta=r.get("nev_delta_usd"))
                if abs(r.get("mass_error_t",0))>1e-5 or abs(r.get("energy_error_kwh",0))>.01:
                    raise ValueError("conservation error")
    return dict(start=start,end=end,approved_usd=0,cases=out,portfolio=portfolio(out,start,end))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start",type=int,required=True)
    parser.add_argument("--end",type=int,required=True)
    args=parser.parse_args()
    print(json.dumps(search(args.start,args.end),indent=2,allow_nan=False))
