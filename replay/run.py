"""Run the replay and write replay/out/report.json and report.md.

    python -m replay.run [--out DIR]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from replay import engine, report

DEFAULT_OUT = Path(__file__).resolve().parent / "out"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(DEFAULT_OUT),
                        help="directory for report.json and report.md")
    args = parser.parse_args(argv)
    try:
        result = engine.run_replay()
    except (engine.DependencyMissing, engine.RuleEngineError) as exc:
        print("replay cannot run: %s" % exc, file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print("replay cannot run: %s" % exc, file=sys.stderr)
        return 2
    json_path, md_path = report.write_reports(result, args.out)
    cf = result["counterfactual"]
    print("wrote %s" % json_path)
    print("wrote %s" % md_path)
    print("%d decisions, %d rule evaluations; net estimate %s to %s" % (
        result["meta"]["coverage"]["decisions"], result["meta"]["rule_evaluations"],
        report.usd(cf["net_low_usd"]), report.usd(cf["net_high_usd"])))
    if not result["retire"]["evaluated"]:
        print("retire rule skipped: %s" % result["retire"]["note"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
