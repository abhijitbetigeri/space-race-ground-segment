"""Two-cycle offline cold-start tests for industrial assembly sizes."""
import json
from tests import test_mine_planner as twin

M = twin.M
ROLES = {"ore":"mn_miner_v3", "smelt":"mn_refinery_v3", "parts":"mn_factory_v3", "bank":"mn_bank_v3"}


def simulate(task, units, heat, place):
    bp = twin.BPS[ROLES[task]]
    site = M.make_site(place, {"regolith":.87,"rare_earths":.23})
    normal = site.light
    site.light = lambda t: .75*normal(t)
    cx = M.Complex(site,{},[(bp,task,units)],idle_heat=heat,start_tick=14)
    a = cx.asms[0]
    a.batt = 0.
    low, high, charge = a.temp,a.temp,1.
    for i in range(164):
        cx.step()
        low = min(low,a.temp)
        high = max(high,a.temp)
        if i>=82:
            charge = min(charge,a.batt/bp.batt)
    return dict(task=task,units=units,idle_heat=heat,place=place,minimum_k=round(low,2),
                maximum_k=round(high,2),minimum_charge=round(charge,4),
                passes=low>=238 and high<345 and charge>=.10 and a.health>.05)


def sweep():
    return [simulate(role,size,heat,place) for role in ROLES for size in (50,100,150,200)
            for heat in (0.,.25,.5,.75,1.) for place in ("ridge","kamo")]


if __name__=="__main__":
    print(json.dumps(sweep(),indent=2))
