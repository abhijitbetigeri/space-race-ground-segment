"""Offline landing envelope tests. No API calls or paid qualification."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path

from company import designs, fuel
from tools import descent

ROOT = Path(__file__).resolve().parents[1]


def sample(args):
    payload, share, seed = args
    step = descent.twin.load_script(str(ROOT/"flight_sw/descent_v1.py"), strict=True)
    case = replace(descent.shaken(seed), dry_t=designs.STAGE_DRY_T, payload_t=payload,
                   fuel_t=(payload+designs.STAGE_DRY_T)*share)
    result = descent.fly(step,case)
    return result["ok"],result["touchdown"],result["fuel_left_t"]


def sweep(n=64):
    rows=[]
    with ProcessPoolExecutor(4) as pool:
        for payload in (24.9,30.8):
            for share in (fuel.LANDING_SHARE, .53, .55):
                cases=list(pool.map(sample,[(payload,share,seed) for seed in range(n)],chunksize=4))
                rows.append(dict(payload=payload,share=share,attempts=n,success=sum(x[0] for x in cases),
                                 worst_speed=max(x[1] for x in cases),min_remaining_t=min(x[2] for x in cases),
                                 failed_seeds=[i for i,x in enumerate(cases) if not x[0]]))
    return rows


if __name__=="__main__":
    print(json.dumps(sweep(),indent=2))
