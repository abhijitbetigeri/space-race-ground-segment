"""Does the parts reserve look far enough ahead? The same mine with three forecasts of its wear, offline.

    python -m tools.horizon_trials [BODY] [--start 160805] [--scale 0.01] [--switch 300] [--ticks N] [--jobs N]

Until 24 December the planner forecast wear to the end of the epoch only, at 8e-6 per tick on a cool body. The machines keep their value
past it, and the goal is tick 171,360. `wear` is what happens in the simulation as a multiple of company/longevity.wear.
Forecasts:  epoch = as it was;  campaign = to tick 171,360;  measured = campaign, times the wear that really happens;
a number = campaign, times that number, whatever really happens.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor

from company import longevity as L
from tools import longevity_sim as sim

END = L.CAMPAIGN_END
REPLAY = {"spare": 0.04, "refit": {"groups": {}}, "preserve": {"below": 0.94}}


def forecast(kind, start, light, wear):
    """(until, loss) as the planner would be told at a tick after `start`."""
    memo = {}

    def loss(a, b):
        for t in range(b - 1, a - 1, -1):
            if t not in memo:
                memo[t] = memo.get(t + 1, 0.0) + L.wear(L.surroundings(light(t - start)))
        return memo[a] - memo.get(b, 0.0) if a < b else 0.0
    loss(start, END)                                         # filled once from the end, so that every later question is a subtraction
    if kind == "epoch":
        return lambda i: (min(END, L.epoch_end(start + i)) - start, 0.4 * loss(start + i, min(END, L.epoch_end(start + i))))
    rate = {"campaign": 1.0, "measured": wear}.get(kind) or float(kind)
    return lambda i: (END - start, loss(start + i, END) * rate)


def trial(body, start, scale, switch, kind, wear, ticks=None):
    ores, grades = sim.N.body(body)
    see, plan = forecast(kind, start, sim.N.path(body, start), wear), sim.P.plan

    def told(site, view, memory=None):
        until, loss = see(view["tick"])
        return plan(site, dict(view, until=until, loss_ahead=loss), memory)
    sim.P.plan = told
    try:
        out, srv, mem = sim.run(body, start=start, end=start + ticks if ticks else END, case=dict(REPLAY, switch_units=switch), wear=wear,
                                ores={k: q * scale for k, q in ores.items()}, grades=grades, units=50)
    finally:
        sim.P.plan = plan
    v = [x for _, x in out]
    return dict(body=body, start=start, switch=switch, wear=wear, forecast=kind, end_usd=round(v[-1]), peak_usd=round(max(v)), peak_tick=start + v.index(max(v)),
                machines=out[-1][0], repairs=getattr(srv, "fixed", 0), refused=len(srv.refusals), short=srv.over,
                repaired_t=round(srv.cx.led["repaired"].get("structural_parts", 0)), parts_left_t=round(srv.cx.inv.get("structural_parts", 0)),
                epoch_usd=round(v[min(len(v), L.epoch_end(start) - start) - 1]), mass_error=round(srv.cx.mass_error(), 3))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("body", nargs="?", default="ast_m_0119")
    ap.add_argument("--start", type=int, default=160_805)
    ap.add_argument("--scale", type=float, default=0.01)
    ap.add_argument("--switch", type=int, nargs="*", default=[300])
    ap.add_argument("--wear", type=float, nargs="*", default=[0.4, 1.0, 1.5])
    ap.add_argument("--forecast", nargs="*", default=["epoch", "campaign", "measured"])
    ap.add_argument("--ticks", type=int)
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args(argv)
    cases = [(a.body, a.start, a.scale, s, k, w, a.ticks) for s in a.switch for w in a.wear for k in a.forecast]
    with ProcessPoolExecutor(a.jobs, max_tasks_per_child=1) as pool:
        for f in [pool.submit(trial, *c) for c in cases]:
            print(json.dumps(f.result()), flush=True)


if __name__ == "__main__":
    main()
