"""Matched offline policy replay on the existing 1% hot-orbit test case."""
import json
from tools import longevity_sim as sim


def replay(wear=1.0):
    name = "ast_s_0026"
    ores, grades = sim.N.body(name)
    scaled = {k: q/100 for k, q in ores.items()}
    for policy, extra in (("parts_4pct", {}), ("forecast_parts", {"preserve": {"below": .94}}),
                          ("forecast_both", {"preserve": {"below": .94, "paired": True}})):
        case = dict(spare=.04, switch_units=300, **extra)
        out, srv, memory = sim.run(name, end=sim.START+2200, case=case, wear=wear,
                                   ores=scaled, grades=grades, units=50)
        tonnes = sum(srv.cx.led["mined"].values())
        if abs(srv.cx.mass_error()) >= 1:
            raise ValueError("unbalanced replay")
        yield dict(policy=policy, wear=wear, end_hardware_usd=round(out[-1][1]),
                   peak_hardware_usd=round(max(v for _, v in out)), machines=out[-1][0],
                   mined_t=round(tonnes, 2), gross_per_t=round(out[-1][1]/tonnes) if tonnes else None,
                   repairs=getattr(srv, "fixed", 0), inventory_shortfalls=srv.over,
                   alarms=memory.get("alarms", []))


if __name__ == "__main__":
    for multiplier in (1, .5, 1.5):
        for row in replay(multiplier):
            print(json.dumps(row, allow_nan=False), flush=True)
