"""Compare factory-to-bank switches with identical ore, wear, horizon and seed."""
import json
from tools import longevity_sim as sim


def trial(switch, wear=1., name="ast_s_0026"):
    ores, grades = sim.N.body(name)
    case = dict(spare=.04, switch_units=switch, preserve={"below": .94})
    out, srv, mem = sim.run(name, end=sim.START+2200, case=case, wear=wear,
                            ores={k:q/100 for k,q in ores.items()}, grades=grades, units=50)
    tonnes = sum(srv.cx.led["mined"].values())
    if abs(srv.cx.mass_error()) >= 1 or srv.over or not tonnes or mem.get("alarms"):
        raise ValueError(f"Invalid replay at switch {switch}")
    return dict(body=name, wear=wear, switch=switch, mined_t=round(tonnes, 2),
                gross_per_t=round(out[-1][1]/tonnes), end_usd=round(out[-1][1]),
                repairs=getattr(srv, "fixed", 0))


def select(rows, baseline=300):
    """Maximize worst-case ending value without sacrificing yield or ending value in any case."""
    groups = {}
    for r in rows:
        key = r["body"], r["wear"]
        group = groups.setdefault(r["switch"], {})
        if key in group:
            raise ValueError("duplicate trial")
        group[key] = r
    reference = groups[baseline]
    gains = {baseline: 0}
    for switch, group in groups.items():
        if group.keys() != reference.keys():
            raise ValueError("unmatched trial")
        if all(group[k]["gross_per_t"] >= r["gross_per_t"] for k,r in reference.items()):
            gains[switch] = min(group[k]["end_usd"]-r["end_usd"] for k,r in reference.items())
    winner = max(gains, key=gains.get)
    return dict(switch=winner, minimum_gain_usd=gains[winner])


if __name__ == "__main__":
    rows = [trial(switch, wear) for wear in (1., .5, 1.5) for switch in (300, 150, 450)]
    print(json.dumps(dict(rows=rows, selection=select(rows)), allow_nan=False, indent=2))
