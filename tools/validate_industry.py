"""Offline evidence and sensitivity checks. Never starts a service or reads credentials."""
import argparse
import json
import math
import sqlite3
from pathlib import Path

from tools.industry import Scenario, simulate


def assay_summary(path, dest):
    """Keep historical assays separate from assumed model inputs."""
    uri = path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        total, first, last = db.execute("SELECT count(*),min(tick),max(tick) FROM assays").fetchone()
        rows = db.execute(
            "SELECT tick,deposits_json FROM assays WHERE node_id=? AND direct_survey=1 ORDER BY tick",
            (dest,)).fetchall()
        cells = db.execute("SELECT count(*) FROM geoscan_cells WHERE body_id=?", (dest,)).fetchone()[0]
    samples = {}
    for tick, raw in rows:
        grades = json.loads(raw or "{}") or {}
        for name in ("rare_earths", "regolith"):
            grade = grades.get(name)
            if type(grade) in (float, int) and 0 <= grade <= 1:
                samples[name] = dict(tick=tick, grade=grade)
    return dict(assay_count=total, ticks=[first, last], destination=dest, direct_rows=len(rows),
                matching_cells=cells, latest_direct_by_ore=samples)


def grid():
    for grade in (0.004, 0.02, 0.08):
        for exponent in (0.0, 0.5, 1.0):
            for cap in (1, 3, 10000):
                scenario = Scenario(rare_grade=grade, production_exponent=exponent, builds_per_tick=cap)
                r = simulate(scenario)
                if r["blocked"]:
                    raise RuntimeError(r["blocked"])
                units = r["units"]
                # Deliberately ignore inventory credit for a conservative break-even threshold.
                gap = r["modeled_cost_usd"] - r["quote_usd"]["seed"] * 1.10
                threshold = math.ceil(gap / (units - 1)) if units > 1 else None
                yield dict(grade=grade, exponent=exponent, builds_per_tick=cap, units=units,
                           first_copy=r["first_copy_tick"], stop=r["stop"],
                           nev_delta_usd={k: round(v) for k, v in r["nev_delta_usd"].items()},
                           required_credit_per_copy_usd_ex_inventory=threshold)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="optional read-only ground segment archive")
    args = parser.parse_args()
    report = {"scenario": "Vesta offline sensitivity only", "cases": list(grid())}
    if args.db:
        report["historical_evidence"] = assay_summary(args.db, Scenario().dest)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
