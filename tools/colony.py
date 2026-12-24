"""Rank the growth options of all studies from one frozen start. Offline: it orders, spends and changes nothing.

    .venv/bin/python -m tools.colony_frame          freeze the caches first
    .venv/bin/python -m tools.colony                run the studies, write data/industry/colony.json
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib
import json
from pathlib import Path

from tools import colony_frame

STUDIES = ("colony_resources", "colony_daughters", "colony_density", "colony_upkeep")
CURRENT = "continue as now"


def study(job):
    name, directory = job
    try:
        return name, json.loads(json.dumps(importlib.import_module("tools."+name).study(colony_frame.load(directory)), allow_nan=False)), None
    except Exception as error:                                          # one failed study must not hide the others
        return name, [], f"{type(error).__name__}: {error}"[:200]


def verdict(o):
    """What may be said of one option. Only measured or inferred ground, and a gain in the worst case, is good enough."""
    guesses = [a["name"] for a in o["assumptions"] if a["status"] == "assumed"]
    if o["feasible"] is False:
        return "hold", "not feasible"+(": "+o["reasons"][0] if o["reasons"] else "")
    if o["delta"] is None:
        return "measure", "the value cannot be stated yet"
    if o["delta"]["high"] <= 0:
        return "hold", "no gain even in the best case"
    if o["feasible"] is None:
        return "measure", "feasibility unknown"
    if guesses:
        return "measure", "rests on "+", ".join(guesses)
    worst = min([o["delta"]["low"], *o["stresses"].values()])
    if worst <= 0:
        return "hold", f"loses {-worst:,.0f} USD in the worst case" if worst else "gains nothing in the worst case"
    return "recommend for review", f"gains {worst:,.0f} USD at least"


def compatible(chosen, o, stock):
    """No second claim on the same thing, and no more tonnes of a store than it holds."""
    if any(set(o["uses"]) & set(c["uses"]) for c in chosen):
        return False
    for node, need in o["consumes"].items():
        for c, q in need.items():
            have = stock.get(node, {}).get(c)
            taken = sum(x["consumes"].get(node, {}).get(c, 0.) for x in chosen)
            if have is None or taken+q > have+1e-6:
                return False
    return True


def stocks(frame):
    out = {h["node"]: h["available"] for h in frame["hubs"] or []}
    out[frame["site"]["node"]] = {c: q for c, q in frame["site"]["inventory"].items() if q is not None}
    return out


def rank(options, frame):
    seen = {o["id"] for o in options}
    if len(seen) != len(options):
        raise ValueError("two options share an id")
    rows = []
    for o in options:
        decision, why = verdict(o)
        base = o["delta"]["base"] if o["delta"] else None
        rows.append(dict(o, decision=decision, why=why, per_usd=round(base/o["spend_usd"], 2) if base is not None and o["spend_usd"] else None,
                         gap_left=None if None in (base, frame["gap_at_end"]) else round(frame["gap_at_end"]-base)))
    order = {"recommend for review": 0, "measure": 1, "hold": 2}
    rows.sort(key=lambda r: (order[r["decision"]], -(r["delta"]["base"] if r["delta"] else -1e18), r["id"]))
    chosen, stock = [], stocks(frame)
    for r in rows:                                                      # what could be done together, best first
        if r["decision"] == "recommend for review" and compatible(chosen, r, stock):
            chosen.append(r)
    return rows, dict(ids=[c["id"] for c in chosen], delta={k: sum(c["delta"][k] for c in chosen) for k in ("low", "base", "high")},
                      spend_usd=sum(c["spend_usd"] for c in chosen))


def report(directory, workers=2):
    frame = colony_frame.load(directory)
    jobs = [(s, directory) for s in STUDIES]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(study, jobs))
    else:
        done = [study(j) for j in jobs]
    rows, together = rank([o for _, options, _ in done for o in options], frame)
    base = dict(name=CURRENT, nev_now=round(frame["nev"]), nev_at_end=None if frame["own_rate"] is None else round(frame["nev"]+frame["own_rate"]*frame["remaining"]))
    return dict(version=1, tick=frame["tick"], end=frame["end"], remaining=frame["remaining"], aligned=frame["aligned"], baseline=base, rank=frame["rank"], gap=round(frame["gap"]),
                gap_at_end=frame["gap_at_end"] and round(frame["gap_at_end"]), rate_ticks=frame["rate_ticks"], options=rows, together=together,
                failed={n: e for n, _, e in done if e}, approved_usd=0, settings_changed=False)


def table(r):
    money = lambda x: "unknown" if x is None else f"{x/1e6:+,.2f}M"
    out = ["| Decision | Option | Strategy | NEV change, low / base / high | Spend | First output |", "|---|---|---|---|---:|---:|"]
    for o in r["options"]:
        d = o["delta"] or {}
        out.append(f"| {o['decision']} | {o['name']} | {o['strategy']} | {' / '.join(money(d.get(k)) for k in ('low', 'base', 'high'))} | {o['spend_usd']/1e6:.2f}M | {o['first_output'] or '—'} |")
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frame", type=Path, default=colony_frame.FRAME)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    result = report(args.frame, args.workers)
    (colony_frame.DATA/"colony.json").write_text(json.dumps(result, allow_nan=False))
    print(table(result))
    print({k: result[k] for k in ("tick", "remaining", "baseline", "gap", "gap_at_end", "together", "failed")})
