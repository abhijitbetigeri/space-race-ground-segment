"""Reproducible offline comparisons of lunar expansion versus a fixed starter."""
import json
from tools import lunar_production as lp
from tools.priority_watch import ROBUST_LOAD


def compare(grade, reserves, cadence, ticks=6000, cargo=ROBUST_LOAD):
    base, grow = [lp.trial(cargo, grade, True, expand, ticks=ticks, yield_fraction=.75,
                           reserves=reserves, cadence=cadence) for expand in (False, True)]
    for run in (base, grow):
        if (run["mass_error"] > 1e-5 or abs(run["energy_error"]) > .001
                or sum(run["mined"].values()) > reserves + 1e-5):
            raise ValueError("conservation check failed")
    return dict(grade=grade, reserves=reserves, cadence=cadence, ticks=ticks,
                mined=round(sum(grow["mined"].values()),2), sets=grow["copies"],
                first=grow["milestones"].get("copy"),
                delta={k:round(grow["values"][k]-v) for k,v in base["values"].items()})


def manifest_trials(cargo):
    return dict(cargo=cargo, cases=[
        compare(grade, 500000, cadence, ticks, cargo)
        for ticks in (500, 1000, 2000, 3000, 4000, 4500)
        for grade in ("low", "medium") for cadence in (1, 2, 4)
    ])


def select_trials(table, spec, remaining):
    if spec.get("cargo") != table["cargo"] or spec.get("kits") != ["mn_factory_s_v1"]:
        return []
    # Keep 200 ticks for transfer and setup, then round down to a simulated horizon.
    horizon = max((c["ticks"] for c in table["cases"] if c["ticks"] <= remaining - 200), default=0)
    return [c for c in table["cases"] if c["ticks"] == horizon]


if __name__=="__main__":
    cases=[compare("medium",r,c) for r in (500000,1000000) for c in (1,2,4)]
    cases.extend(compare("low",500000,c) for c in (2,4))
    print(json.dumps(cases, indent=2))
