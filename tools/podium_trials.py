"""Reproducible offline comparisons of lunar expansion versus a fixed starter."""
import json
from tools import lunar_production as lp
from tools.priority_watch import ROBUST_LOAD


def compare(grade, reserves, cadence, ticks=6000):
    base, grow = [lp.trial(ROBUST_LOAD, grade, True, expand, ticks=ticks, yield_fraction=.75,
                           reserves=reserves, cadence=cadence) for expand in (False, True)]
    for run in (base, grow):
        if (run["mass_error"] > 1e-5 or abs(run["energy_error"]) > .001
                or sum(run["mined"].values()) > reserves + 1e-5):
            raise ValueError("conservation check failed")
    return dict(grade=grade, reserves=reserves, cadence=cadence, ticks=ticks,
                mined=round(sum(grow["mined"].values()),2), sets=grow["copies"],
                first=grow["milestones"].get("copy"),
                delta={k:round(grow["values"][k]-v) for k,v in base["values"].items()})


if __name__=="__main__":
    cases=[compare("medium",r,c) for r in (500000,1000000) for c in (1,2,4)]
    cases.extend(compare("low",500000,c) for c in (2,4))
    print(json.dumps(cases, indent=2))
