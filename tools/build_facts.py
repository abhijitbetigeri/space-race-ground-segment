"""What is known about digging and building off Earth, from receipts, stand runs and public standings. Read-only.

    python -m tools.build_facts --ledger COPY.db          every fact as JSON
    python -m tools.build_facts --probe                   the stand program that would settle the grade law

"measured" comes from our own receipts or the server's test stand, "bounded" from other companies' public totals.
"""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median

from tools import industry, mine

ROOT = Path(__file__).resolve().parents[1]
STAND = ROOT / "data/autonomy_runs.jsonl"
STANDINGS = ROOT / "data/industry/decisions.db"
YARD = {"fabricator": 1, "shipyard_core": 1}             # station_yard_v1
CAP = re.compile(r"at '(\w+)' insufficient for \+\d+ units \(\d+ used \+ \d+ requested > (\d+) builds/tick")
GREW = re.compile(r"expanded '(yd-[^']+)' .* at (\w+) from x\d+ -> x(\d+)")
CAME = re.compile(r"deployed kit \S+ as '(yd-[^']+)' \(\S+, x(\d+)\) at (\w+)")
LEFT = re.compile(r"(?:repacked|scrapped) '(yd-[^']+)'")
LAWS = {"1 per fabricator, 2 per shipyard core": lambda f, c: f + 2 * c,
        "1.5 x fabrication rate": lambda f, c: int(1.5 * (f + c)),
        "3 per shipyard core": lambda f, c: 3 * c,
        "3 per fabricator": lambda f, c: 3 * f,
        "1 per fabricator": lambda f, c: f,
        "1 + fabrication rate": lambda f, c: 1 + f + c,
        "always 3": lambda f, c: 3}


def _open(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True))


def receipts(db):
    rows = [(r.get("tick") or t, r.get("summary") or "") for t, text in db.execute("select tick,receipts from orders order by tick,rowid")
            for r in json.loads(text or "[]")]
    return sorted(rows, key=lambda r: r[0])


def caps(rows):
    """Every quoted build limit with the yards that stood there and elsewhere at that moment."""
    yards, out = {}, []
    for tick, text in rows:
        if m := CAME.search(text):
            yards[m[1]] = (m[3], int(m[2]))
        elif m := GREW.search(text):
            yards[m[1]] = (m[2], int(m[3]))
        elif m := LEFT.match(text):
            yards.pop(m[1], None)
        elif m := CAP.search(text):
            here = sum(n for node, n in yards.values() if node == m[1])
            out.append(dict(tick=tick, node=m[1], limit=int(m[2]), yards_here=here, yards_elsewhere=sum(n for _, n in yards.values()) - here))
    return out


def laws(seen, extra=(0, 0)):
    """The laws that fit every reading, and what each would answer with (fabricators, cores) more at the last one."""
    fits = {k: f for k, f in LAWS.items() if seen and all(f(s["yards_here"], s["yards_here"]) == s["limit"] for s in seen)}
    n = seen[-1]["yards_here"] if seen else 0
    return {k: f(n + extra[0], n + extra[1]) for k, f in fits.items()}


def _level(readings):
    """What is neither infrastructure nor stock, at the level most readings agree on. Visiting ships come and go above it."""
    v = [r["physical_off_earth_assets_value"] - r["infrastructure_value"] - r["inventory_value"] for _, r in readings]
    if not v:
        return None
    mid = median(v)
    return mid if 2 * sum(abs(x - mid) <= 0.01 * abs(mid) for x in v) > len(v) else None


def appraisal(before, after, units, list_usd):
    """Score of one new unit as a share of its list price, or None when the readings around it are not steady."""
    a, b = _level(before), _level(after)
    if a is None or b is None:
        return None
    return dict(units=units, gross_usd=round((b - a) / units), of_list=round((b - a) / units / list_usd, 3))


def scores(db, list_usd=148000):
    out = {}
    for name, units in (("probe:build-score:0:score", 10), ("probe:score-clean:0:score", 1), ("probe:score-clean:1:score", 5)):
        row = db.execute("select v from kv where k=?", (name,)).fetchone()
        if row:
            v = json.loads(row[0])
            out[name] = appraisal(v["before"], v["after"], units, list_usd)
    return out


def digging(trace):
    """The stand's drill: tonnes at a clean auger, the loss per millimetre of glaze, and the average with cleaning ticks."""
    pairs = [(a["auger_glaze_mm"], b["mined_t"]) for a, b in zip(trace, trace[1:]) if b["mined_t"] > 0.1 and b["drill_rpm"] > 0 and b["duty_cycle"] == 1.0]
    clean = max((x["mined_t"] for x in trace), default=0.0)
    if not clean:
        return None
    loss = [(clean / t - 1) / g for g, t in pairs if g > 0.15]
    turns = [i for i, x in enumerate(trace) if x["drill_rpm"] < 0]
    full = [trace[a + 1:b + 1] for a, b in zip(turns, turns[1:]) if all(x["mined_t"] > 0.1 for x in trace[a + 1:b])]
    ticks = [x["mined_t"] for part in full for x in part]
    return dict(clean_t=clean, of_catalog_rate=round(clean / mine.MOD["extractor"]["extraction_rate_t"], 4), loss_per_mm=round(sum(loss) / len(loss), 3) if loss else None,
                average_of_clean=round(sum(ticks) / len(ticks) / clean, 4) if ticks else None)


def stand(path):
    out = []
    for line in Path(path).read_text().splitlines():
        row = json.loads(line)
        d = digging(row["result"].get("trace") or [])
        if d:
            out.append(dict(d, scenario=row["scenario"], program=row["task"]))
    return out


def richest():
    """The most list value a stationary unit can hold: twelve of the dearest module that needs no scarce input to fit."""
    return mine.MOD["frame_static"]["import_cost"] + mine.MOD["frame_static"]["slot_capacity"] * max(
        m["import_cost"] for k, m in mine.MOD.items() if not k.startswith("frame_"))


def rival(rows, name, lo, hi):
    """Value gained per tonne dug, and the fewest units per tick that can explain the fastest interval. Net of wear and losses."""
    seen = [(t, v["physical"], v["belt"]) for t, s in rows if lo <= t <= hi for v in s.values() if v["name"] == name and v.get("physical") is not None]
    if len(seen) < 2 or seen[-1][2] - seen[0][2] <= 0:
        return None
    pace = max((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(seen, seen[1:]) if b[0] - a[0] >= 20)
    return dict(name=name, ticks=[seen[0][0], seen[-1][0]], dug_t=round(seen[-1][2] - seen[0][2]), usd_per_t=round((seen[-1][1] - seen[0][1]) / (seen[-1][2] - seen[0][2])),
                fastest_usd_per_tick=round(pace), units_per_tick_at_least=round(pace / (mine.INFRA * richest()), 1),
                units_per_tick_if_seed=round(pace / (mine.INFRA * industry.blueprint("solar").cost), 1))


WINDOWS = (("RocketX", 127800, 128280), ("RocketX", 128680, 129240), ("RocketX", 134090, 134400), ("swarmy", 129700, 131300), ("swarmy", 135300, 136309), ("MagicalS", 123700, 125200))


def model_yield(arrays=8, share=mine.INFRA):
    """What the offline asteroid model books per tonne dug, at list price and at material price."""
    bp = industry.blueprint("solar", arrays)
    ore = sum(industry.requirements(bp.bom, {})[0].values())
    return dict(list=round(share * bp.cost / ore), materials=round(share * industry.worth(bp.bom) / ore))


# Digs each ore in turn with a clean drill, and keeps what the ground is said to hold and the most that came up.
PROBE = '''
def step_site(telem, mem):
    ores = ["regolith", "rare_earths", "water_ice"]
    grade = ["grade_0", "grade_1", "grade_2"]
    most = ["most_0", "most_1", "most_2"]
    n = mem.get("n", 0)
    if n > 0 and n % 2 == 0:
        last = (n // 2 - 1) % 3
        got = telem.get("inv_" + ores[last], 0.0) - mem.get("had", 0.0)
        mem[grade[last]] = telem.get("dep_" + ores[last], -1.0)
        mem[most[last]] = max(got, mem.get(most[last], 0.0))
    ore = ores[n // 2 % 3]
    mem["n"] = n + 1
    mem["had"] = telem.get("inv_" + ore, 0.0)
    cmd = {"enabled": True, "duty_cycle": 1.0, "extract_target": ore, "drill_rpm": 60.0, "coolant_loop": 3, "bakeout_kw": 0.0}
    if n % 2 == 0:
        cmd["drill_rpm"] = -40.0
        cmd["bakeout_kw"] = 20.0
        if telem.get("storage_used_t", 0.0) > 0.7 * telem.get("storage_cap_t", 1000.0):
            cmd["vent"] = {"regolith": 1000.0, "rare_earths": 1000.0, "water_ice": 1000.0}
    return cmd
'''


def grade_law(mem, rate=2.4):
    """Which law of tonnes against grade fits the probe's final memory, with its points (grade, share of the catalog rate)."""
    points = [(mem[f"grade_{i}"], mem[f"most_{i}"] / rate) for i in range(3) if mem.get(f"grade_{i}", -1.0) > 0.0]
    if len({round(g, 3) for g, _ in points}) < 2:
        return dict(points=points, law="open")
    ratio = [s / g for g, s in points]
    if max(ratio) < 1.05 * min(ratio):
        return dict(points=points, law="linear", factor=round(sum(ratio) / len(ratio), 3))
    return dict(points=points, law="not linear")


def report(ledger, stand_log=STAND, standings=STANDINGS):
    with _open(ledger) as db:
        seen, worth = caps(receipts(db)), scores(db)
    with _open(standings) as db:
        rows = [(t, json.loads(s)) for t, s in db.execute("select tick,scores from standings order by tick")]
    return dict(measured=dict(build_limits=seen, laws_left=laws(seen), if_two_more_fabricators=laws(seen, (2, 0)), unit_score_in_orbit=worth, stand_digging=stand(stand_log)),
                bounded=[r for w in WINDOWS if (r := rival(rows, *w))], model_usd_per_t=model_yield())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", type=Path)
    ap.add_argument("--stand", type=Path, default=STAND)
    ap.add_argument("--standings", type=Path, default=STANDINGS)
    ap.add_argument("--probe", action="store_true")
    a = ap.parse_args()
    if a.probe:
        print(PROBE.strip())
    elif not a.ledger:
        ap.error("--ledger is needed")
    else:
        print(json.dumps(report(a.ledger, a.stand, a.standings), indent=1))
