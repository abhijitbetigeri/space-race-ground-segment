"""Offline analysis of public standings. Never assign unobserved revenue to miners."""
import argparse
import json
import math
from contextlib import closing
from pathlib import Path
import sqlite3
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
METRICS = ("nev", "physical", "infra", "belt")


def capture(directory):
    """Keep only the current pair, keyed by identity across all rank changes."""
    ranks = json.loads((directory/"ranks.json").read_text())
    us = json.loads((ROOT/"company/config.json").read_text())["company_id"]
    start = ranks["epoch_start_tick"]
    path = (directory/"decisions.db").resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(path, uri=True)) as db:
        rows = db.execute("""select tick,scores from standings
            where epoch_start=? and tick between ? and ? order by tick""",
            (start, max(start,ranks["tick"]-1000),ranks["tick"])).fetchall()
    if not rows or rows[-1][0] != ranks["tick"]:
        raise ValueError("wait for standings refresh")
    latest = json.loads(rows[-1][1])
    targets = [k for k,v in latest.items() if v["rank"] == 2 and k != us]
    if len(targets)!=1 or latest[us]["rank"] <= 2:
        raise ValueError("no unique second place to pursue")
    target = targets[0]
    samples = []
    for tick, raw in rows:
        scores = json.loads(raw)
        if us in scores and target in scores:
            samples.append([tick, *[[scores[k].get(m) for m in METRICS] for k in (us,target)]])
    return dict(rank=latest[us]["rank"], target=latest[target]["name"],
                end=start+ranks["epoch_length_ticks"], metrics=list(METRICS), samples=samples)


def rates(samples, index):
    span = samples[-1][0]-samples[0][0]
    result = {}
    for pos, metric in enumerate(METRICS):
        values = [row[index][pos] for row in samples]
        valid = all(v is not None for v in values)
        if valid and metric in ("infra","belt") and any(b<a for a,b in zip(values,values[1:])):
            valid = False
        result[metric+"_rate"] = (values[-1]-values[0])/span if valid else None
    physical, nev = result["physical_rate"], result["nev_rate"]
    result["physical_share"] = physical/nev if nev > 0 and physical is not None else None
    result["other_nev_rate"] = nev-physical if physical is not None else None
    intervals = [(b[index][0]-a[index][0])/(b[0]-a[0]) for a,b in zip(samples,samples[1:])]
    result.update(median_interval_rate=median(intervals), positive_intervals=sum(x>0 for x in intervals))
    return result


def review(data):
    rows = data["samples"]
    if data["metrics"]!=list(METRICS) or len(rows)<2:
        raise ValueError("incomplete observations")
    for tick, ours, rival in rows:
        for scores in (ours,rival):
            if (len(scores)!=len(METRICS) or scores[0] is None
                    or any(v is not None and not math.isfinite(v) for v in scores)):
                raise ValueError("invalid score")
    if any(b[0]<=a[0] for a,b in zip(rows,rows[1:])):
        raise ValueError("unordered observations")
    tick, ours, rival = rows[-1]
    gap = rival[0]-ours[0]
    remaining = data["end"]-tick
    if gap<0 or remaining<=0:
        raise ValueError("expired chase")
    windows = {}
    def add(name, period):
        if len(period)<2:
            return
        span = period[-1][0]-period[0][0]
        ours, rival = rates(period,1), rates(period,2)
        required = rival["nev_rate"]+gap/remaining
        longest = max(b[0]-a[0] for a,b in zip(period,period[1:]))
        windows[name] = dict(span=span, start=period[0][0], end=period[-1][0],
                             intervals=len(period)-1, max_gap=longest,
                             coverage="sparse" if span<180 or len(period)<7 or longest>60 else "sampled",
                             ours=ours, rival=rival, required=required, extra=max(0,required-ours["nev_rate"]))
    recent = [row for row in rows if row[0]>=tick-250]
    add("recent",recent)
    if "recent" not in windows:
        raise ValueError("missing recent comparison")
    boundary = recent[0][0]
    add("prior",[row for row in rows if boundary-250<=row[0]<=boundary])
    add("baseline",rows)
    return dict(tick=tick, rank=data["rank"], target=data["target"], gap=gap,
                remaining=remaining, windows=windows)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--input", type=Path, default=ROOT/"plan/competitor-input.json")
    args = parser.parse_args()
    result = capture(args.capture) if args.capture else review(json.loads(args.input.read_text()))
    print(json.dumps(result, indent=None if args.capture else 2, allow_nan=False))
