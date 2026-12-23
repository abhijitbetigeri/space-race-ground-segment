"""Parallel offline evidence checks for the local watcher and scheduled reviewers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path

from tools import build_audit, capacity_review, recovery_audit

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def capacity(raw):
    # An unchanged forecast needs repricing against fresh standings, not a new simulation.
    return capacity_review.review(json.loads(raw))


def collect(directory, ledger=None):
    try:
        ledger = (ledger or build_audit.latest()).resolve()
    except FileNotFoundError:
        ledger = None

    def check(job):
        try:
            data = job()
            if data["approved_usd"]!=0 or data["decision"]!="hold":
                raise ValueError("unexpected decision")
            json.dumps(data,allow_nan=False)
            return data
        except Exception as exc:
            # Isolate a failed audit without leaking paths, SQL or raw receipts.
            return {"error":type(exc).__name__}

    jobs = {
        "recovery":lambda:recovery_audit.review(directory,ledger),
        "construction":lambda:build_audit.audit(ledger),
        "capacity":lambda:capacity((directory/"belt-forecast.json").read_bytes()),
    }
    if ledger is None:
        def missing():
            raise FileNotFoundError("missing ledger")
        jobs["recovery"] = jobs["construction"] = missing
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(jobs,pool.map(check,jobs.values())))


def summarize(reports, state):
    tick = state["ticks"]["standings"]
    chase = state["research"].get("chase")
    issues = list(state.get("holds",[]))
    for name, report in reports.items():
        if "error" in report:
            issues.append(name+" unavailable")
    recovery, builds, campaign = (reports[k] for k in ("recovery","construction","capacity"))
    issues.extend("Check "+key+" freshness" for key in recovery.get("stale",[]))
    for key in ("recovery","construction"):
        when = reports[key].get("tick")
        if when is None or abs(tick-when)>32:
            issues.append(key+" time mismatch")
    if not chase or chase["tick"]!=tick:
        issues.append("No matched second-place comparison")
    else:
        if campaign.get("end")!=tick+chase["remaining"] or not campaign.get("tick",tick)<=tick<campaign.get("first",0):
            issues.append("Refresh trajectory search")
    result = dict(tick=tick,decision="hold",approved_usd=0,issues=issues,
                  site=recovery.get("site"), beam=recovery.get("beam_scenario"),
                  asteroid=builds.get("asteroid"), ledger_tick=builds.get("tick"),
                  workers=[k for k,v in reports.items() if "error" not in v])
    if not chase or chase["tick"]!=tick or "Refresh trajectory search" in issues:
        return result
    trials = {t["strategy"]:t for t in campaign["trials"]
              if t["speed"]==8 and not t["stress"] and not t["shared"]}
    base = trials["original"]
    fit = trials["adaptive"]
    if (base["cost"]!=fit["cost"] or [s["site"] for s in base["sites"]]!=[s["site"] for s in fit["sites"]]
            or base["materials"]!=chase["scenarios"]["independent_x8"]["delta"]):
        issues.append("Mismatched flight comparisons")
        return result
    result["batch"] = dict(count=len(fit["sites"]),first=campaign["first"],cost=fit["cost"],
                           materials=fit["materials"],zero=fit["zero"],
                           uplift=fit["materials"]-base["materials"],
                           shortfall={key:r["gap"]-fit["materials"] for key,r in chase["rates"].items()})
    return result


def run(directory, state, ledger=None):
    reports = collect(directory,ledger)
    return dict(summary=summarize(reports,state), reports=reports)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,default=ROOT/"data/industry")
    parser.add_argument("--ledger",type=Path)
    args=parser.parse_args()
    html=(args.directory/"index.html").read_text()
    state=json.JSONDecoder().raw_decode(html.split("const s=",1)[1])[0]
    print(json.dumps(run(args.directory,state,args.ledger),indent=2,allow_nan=False))
