"""May this build be deployed? Runs every test of BUILD, then the failed ones again on LIVE, to tell what the build broke.

    python tools/gate.py BUILD LIVE [--tick N]

Exit 0 only when nothing fails and every open asteroid mission in the configuration repairs its machines and can still start safely.
Flight tests go first, so a build that cannot fly is known early. It deploys nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FIRST = ("tests/test_mission_", "tests/test_asteroid_flight.py", "tests/test_company.py")
PARTS, WORKERS = 7, 4


def pytest(tree, args):
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args], cwd=tree, capture_output=True, text=True)
    return p.returncode, p.stdout


def outcome(code, text):
    """(passed, failed test ids). A run that broke without naming a test counts as one failure."""
    ids = re.findall(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$", text, re.M)
    m = re.search(r"(\d+) passed", text)
    return int(m[1]) if m else 0, ids or ([] if code in (0, 5) else ["(run broke) " + (text.strip().splitlines() or ["no output"])[-1]])


def jobs(tree):
    files = sorted(str(p.relative_to(tree)) for p in Path(tree).glob("tests/test_*.py"))
    out = []
    for f in [f for f in files if f.startswith(FIRST)]:
        ids = [x for x in pytest(tree, ["--collect-only", f])[1].splitlines() if "::" in x]
        out += [ids[i::PARTS] for i in range(PARTS) if ids[i::PARTS]] or [[f]]
    return out + [[f] for f in files if not f.startswith(FIRST)]


def missions(tree, tick=None):
    """What the configuration itself gets wrong, by the lessons of the earlier mines."""
    sys.path.insert(0, str(tree))
    from company import pipeline
    cfg, queue, bad = json.loads((Path(tree) / "company/config.json").read_text()), {q["body"]: q for q in pipeline.candidates(Path(tree) / "company/queue.json")}, []
    for e in cfg.get("expeditions") or []:
        q = queue.get(e.get("dest"))
        if not q or (tick is not None and tick >= q["lands"]):
            continue
        if not (e.get("mine") or {}).get("preserve"):
            bad.append(f"{e['name']}: no repair rule (mine.preserve); wear took most of the last peak")
        if tick is not None and q["last"] - pipeline.MARGIN < tick < q["departs"]:
            bad.append(f"{e['name']}: past tick {q['last'] - pipeline.MARGIN}, too late to start safely; wait for another window")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("build", type=Path)
    ap.add_argument("live", type=Path)
    ap.add_argument("--tick", type=int)
    a = ap.parse_args(argv)
    build, live, start, good, failed = a.build.resolve(), a.live.resolve(), time.time(), 0, []
    wrong = missions(build, a.tick)
    for w in wrong:
        print("CONFIG", w, flush=True)
    with ThreadPoolExecutor(WORKERS) as pool:
        for code, text in pool.map(lambda j: pytest(build, j), jobs(build)):
            n, ids = outcome(code, text)
            good += n
            failed += ids
            for i in ids:
                print("FAILED", i, flush=True)
        again = {i: pool.submit(pytest, live, [i]) for i in failed if "::" in i and (live / i.split("::")[0]).exists()}
        broke = [i for i, f in again.items() if f.result()[0] == 0]
    for i in broke:
        print("BROKEN BY THIS BUILD (passes on live):", i)
    ok = not failed and not wrong and good > 0
    print(f"{'GO' if ok else 'NO GO'}: {good} passed, {len(failed)} failed, {len(broke)} of them pass on live, {len(wrong)} mission faults, {time.time() - start:.0f} s")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
