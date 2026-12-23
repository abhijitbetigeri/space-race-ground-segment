"""Reproduce the offline full lunar lighting-cycle stress test."""
from concurrent.futures import ProcessPoolExecutor
import json

from tools.lunar_production import trial
from tools.priority_watch import SILICON_LOAD, ROBUST_LOAD


def experiment(args):
    cargo,phase,share=args
    row=trial(cargo,"medium",True,True,phase,yield_fraction=share)
    if row["mass_error"]>1e-6 or abs(row["energy_error"])>1e-5:
        raise ValueError("conservation error")
    return row["copies"],row["milestones"].get("copy")


if __name__=="__main__":
    manifests=[dict(structural_parts=6.,avionics=5.1,silicon=4.),SILICON_LOAD,ROBUST_LOAD]
    results=[]
    with ProcessPoolExecutor(max_workers=4) as pool:
        for cargo in manifests:
            for share in (1,.9,.85,.75):
                rows=list(pool.map(experiment,[(cargo,i,share) for i in range(82)],chunksize=4))
                copies=[n for n,t in rows]
                first=[t for n,t in rows if t is not None]
                results.append(dict(cargo=cargo,salvage=share,success=len(first),starts=len(rows),
                                    min_sets=min(copies),max_sets=max(copies),
                                    average_sets=round(sum(copies)/len(rows),2),
                                    latest_first=max(first,default=None)))
    print(json.dumps(results,indent=2))
