"""Compare a flight program on the test stand with the local twin. Each stand run costs $2,000 of game money.

    python tools/stand.py reentry BLUEPRINT SCRIPT --cases cases.json --max-runs 6

Runs are appended to data/stand_runs.jsonl, with everything the stand returned. The tool stops at --max-runs
and never repeats a case that is already in the file.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ground_segment.client import SpaceRaceClient  # noqa: E402

LOG = ROOT / "data" / "stand_runs.jsonl"
PHASE = {"reentry": "atmospheric_reentry", "ascent": "ascent", "descent": "powered_descent"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=PHASE)
    ap.add_argument("blueprint")
    ap.add_argument("script")
    ap.add_argument("--cases", required=True, help="JSON list of extra request fields")
    ap.add_argument("--max-runs", type=int, default=6)
    a = ap.parse_args()
    src = Path(a.script).read_text()
    past = {json.loads(line)["key"] for line in LOG.open()} if LOG.exists() else set()
    api, runs = SpaceRaceClient(), 0
    for case in json.loads(a.cases):
        body = {"blueprint_id": a.blueprint, "phase": PHASE[a.phase], "script": src, **case}
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
        if key in past:
            print("already run:", case)
            continue
        if runs >= a.max_runs:
            print("run limit reached")
            break
        runs += 1
        res = api.flight_stand(body)
        with LOG.open("a") as f:
            f.write(json.dumps({"key": key, "blueprint": a.blueprint, "phase": a.phase, "script": Path(a.script).name, "case": case, "result": res}) + "\n")
        print(json.dumps({"case": case, **{k: (v if not isinstance(v, (list, dict)) else f"<{len(v)}>") for k, v in res.items()}})[:900])


if __name__ == "__main__":
    main()
