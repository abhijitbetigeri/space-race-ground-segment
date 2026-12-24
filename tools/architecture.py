"""Build the private decision report: state, constraint, calibration and paired policies. Offline and read only.

    .venv/bin/python -m tools.architecture          writes data/industry/architecture.json

Run it by hand or from a scheduler, never from the telemetry loop. The dashboard only reads the file it leaves.
"""
import argparse
import json
from pathlib import Path

from tools import architecture_view as view, build_audit, mine_calibration, production_diagnosis, replication_policy as policy

ROOT = Path(__file__).resolve().parents[1]


def critical(snapshot, calibration):
    """What must be known before any policy may be recommended."""
    credit = calibration["credit"]
    return [("the calibrated model beats an unchanged-rate forecast", calibration["verdict"] == "validated"),
            ("reserves of the next site", False),                      # no survey or drill has measured one
            ("score of a surface machine, isolated from the fleet", credit.get("isolated") is True),
            ("builds per tick beyond the few seen", any("throughput cap" in r["reason"] for r in snapshot["refusals"]))]


def report(directory, ledger, node="malapert_ridge", workers=policy.WORKERS):
    _, seen = view.snapshots(directory, ledger, node)
    now, diagnosis = seen[-1], production_diagnosis.diagnose(seen)
    calibration = mine_calibration.calibrate(mine_calibration.capture(directory, ledger))
    cfg = json.loads((ROOT/"company/config.json").read_text())
    ranks = json.loads((directory/"ranks.json").read_text())
    remaining = max(0, ranks["epoch_start_tick"]+ranks["epoch_length_ticks"]-now["now"])
    mine = next((m for m in reversed(now["missions"]) if m["units"]["active"]), None)
    base = policy.baseline(cfg, mine and mine["mission"])
    credit = calibration["credit"]
    cache_path = directory/"replication-trials.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    listed = policy.cases(calibration["ground"], now["now"]-mine["landed"] if mine else None, remaining, .5*credit["value"])
    rows = policy.compare(listed, base, credit["value"], cache, workers)
    view.save(cache_path, json.dumps(cache))
    needed = critical(now, calibration)
    choice = policy.decide(rows, base, needed)
    return dict(version=view.VERSION, node=node, input=now["input"], code=policy.code(), tick=now["now"], evidence_tick=now["tick"], remaining=remaining, baseline=base,
                **choice, assumptions=[dict(name=n, verified=v) for n, v in needed], diagnosis=diagnosis,
                calibration={k: calibration[k] for k in ("input", "verdict", "split", "errors", "baseline_errors", "credit", "unresolved", "ground", "assumed", "measured")},
                rows=rows, next_measurement=diagnosis["next_measurement"], settings_changed=False, approved_usd=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT/"data/industry")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--workers", type=int, default=policy.WORKERS)
    args = parser.parse_args()
    result = report(args.data, args.ledger or build_audit.latest(), workers=args.workers)
    view.save(args.data/view.FILE, json.dumps(result, allow_nan=False))
    print(result["decision"], "·", result["reason"])
