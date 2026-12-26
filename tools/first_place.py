"""Offline alternatives to a single lunar starter. No simulation client."""
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
import json
from tests import test_mine_planner as twin

M, P = twin.M, twin.P
CARGO = dict(structural_parts=3., avionics=5., silicon=3.)
LOADS = {
    "standard": CARGO,
    "avionics": dict(structural_parts=0., avionics=8., silicon=3.),
    "balanced": dict(structural_parts=1., avionics=6., silicon=4.),
    "two ships": CARGO,
}


def trial(name, phase=8, rare=.23, reserves=500000, flux=1., stock=1., hull=1., ticks=500,
          fixed=False, cycle=1, switch=20000):
    site = M.make_site("ridge", {"regolith":.87, "rare_earths":rare}, reserves=reserves)
    site.light = lambda t: M.ridge(t)*flux
    count = 2 if name=="two ships" else 1
    manifest = [dict(kits=[dict(P.SEED_KIT,label=f"mn-parts-s-{n+2}")],cargo=LOADS[name])
                for n in range(count)]
    srv = twin.Server(site,ships=count,every=82,manifest=manifest)
    cx = srv.cx
    if fixed:
        cx.build_cap = lambda: (3 if cx.fabs() else 0)-cx.used_builds
    cx.tick = cx.landed = phase
    for k,v in twin.STOCK.items():
        cx.add(k,v*stock,"in")
    initial = cx.value()
    mem, milestones = {}, {}
    where = dict(node="site",grades=site.grades,dark_ticks=28,switch_units=switch)
    with patch.object(M,"SCRAP",{k:q*hull for k,q in twin.SALVAGE.items()}):
        for i in range(ticks):
            srv.arrive(i)
            if i%cycle==0:
                batches,mem = P.plan(where,srv.view(),mem)
                for acts,_ in batches:
                    srv.apply(acts)
            cx.step()
            if i+1 in (150,250,400,500,550,600,ticks):
                live = [a for a in cx.asms if a.health>.05]
                milestones[str(i+1)] = dict(units=sum(a.units for a in live),assemblies=len(cx.asms),
                    lost=sum(a.units for a in cx.asms if a.health<=.05),
                    mined=round(sum(cx.led["mined"].values()),2),value=round(cx.value()-initial),
                    asset=round(cx.infra()))
    if srv.duplicates or len(cx.asms)>1843:
        raise ValueError("assembly identity or space limit")
    if abs(cx.mass_error())>1e-5 or sum(cx.led["mined"].values())>reserves+1e-5:
        raise ValueError("resource balance failed")
    return dict(load=name,phase=phase,rare=rare,reserves=reserves,flux=flux,stock=stock,hull=hull,
                cycle=cycle,fixed=fixed,switch=switch,ships=count,milestones=milestones)


def run(args):
    return trial(**args)


def sweep():
    cases = [dict(name=n,**kw) for kw in ({},{"phase":5},{"phase":14},{"stock":0.},
             {"hull":.01},{"flux":.75},{"rare":.02},{"cycle":2},{"fixed":True},
             {"reserves":50000},{"reserves":3000000}) for n in LOADS]
    cases.extend(dict(name=n,ticks=650,reserves=3000000,switch=threshold)
                 for threshold in (1000,5000,20000,100000) for n in ("standard","avionics"))
    cases.extend(dict(name="avionics",ticks=650,reserves=3000000,**opts)
                 for opts in ({"rare":.02},{"cycle":2},{"fixed":True},{"stock":0.},{"flux":.75}))
    cases.extend(dict(name="standard",ticks=650,reserves=3000000,switch=100000,**opts)
                 for opts in ({"rare":.02},{"rare":.08},{"rare":.16},{"cycle":2},{"fixed":True},
                              {"phase":5},{"phase":14},{"stock":0.},{"flux":.75}))
    cases.extend(dict(name="standard",ticks=650,reserves=r,switch=100000)
                 for r in (50000,500000,1000000,2000000))
    with ProcessPoolExecutor(max_workers=4) as pool:
        return list(pool.map(run,cases))


if __name__=="__main__":
    print(json.dumps(sweep(),indent=2,allow_nan=False))
