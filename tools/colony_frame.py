"""One frozen starting point and one result format for the growth studies. Offline: it only copies local caches.

    .venv/bin/python -m tools.colony_frame          freeze the caches under data/industry/frame/

    frame = load()                                  what every study starts from
    option(...)                                     one alternative, checked

Rules for a study
  * Baseline is "continue as now". `delta` is candidate ending NEV minus baseline ending NEV, at tick frame["end"].
  * Cash out, stock used (at what it scores where it lies), hardware, wear and debt are each counted once, inside delta.
  * An assumption is `measured`, `inferred` or `assumed`. A zero is a measurement; a missing number is None.
  * feasible is True, False or None. None means that nobody knows, and the option can then never be recommended.
"""
import json
import math
from pathlib import Path
import shutil

from tools import build_audit, world_state

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"data/industry"
FRAME = DATA/"frame"
FILES = ("board.json", "catalog.json", "ranks.json", "book.json", "rfps.json", "megastructures.json", "mission-observation.json",
         "orbital-inputs.json", "yard-counts.json", "decisions.db", "mine-calibration.json", "site-snapshots.json")
STATUS = ("measured", "inferred", "assumed")
RATE_TICKS = 250


def freeze(data=DATA, ledger=None, target=FRAME):
    target.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        if (data/name).exists():
            shutil.copyfile(data/name, target/name)
    shutil.copyfile(Path(ledger or build_audit.latest()).resolve(), target/"company.db")
    return load(target)


def rates(directory, tick, company):
    """NEV per tick of every company over the last RATE_TICKS, from standings of the same two ticks."""
    import sqlite3
    db = sqlite3.connect((directory/"decisions.db").resolve().as_uri()+"?mode=ro", uri=True)
    try:
        rows = db.execute("select tick,scores from standings where tick between ? and ? order by tick", (tick-RATE_TICKS, tick)).fetchall()
    finally:
        db.close()
    if len(rows) < 2:
        return {}, 0
    (a, old), (b, new) = [(t, json.loads(s)) for t, s in (rows[0], rows[-1])]
    return {k: (new[k]["nev"]-old[k]["nev"])/(b-a) for k in new if k in old}, b-a


def load(directory=FRAME):
    read = lambda n: json.loads((directory/n).read_text()) if (directory/n).exists() else None
    cfg = json.loads((ROOT/"company/config.json").read_text())
    ranks, board, catalog = read("ranks.json"), read("board.json"), read("catalog.json")
    site = world_state.build(world_state.collect(directory, directory/"company.db"))
    ours = next(r for r in ranks["leaderboard"] if r["score"]["company_id"] == cfg["company_id"])
    ahead = next((r for r in ranks["leaderboard"] if r["rank"] == ours["rank"]-1), None)
    pace, span = rates(directory, ranks["tick"], cfg["company_id"])
    tick, end = ranks["tick"], ranks["epoch_start_tick"]+ranks["epoch_length_ticks"]
    gap = ahead["score"]["net_economic_value"]-ours["score"]["net_economic_value"] if ahead else 0.
    own = pace.get(cfg["company_id"])
    theirs = pace.get(ahead["score"]["company_id"]) if ahead else None
    spread = max(abs(tick-t) for t in (board["tick"], catalog["tick"], site["tick"] or 0))
    return dict(directory=directory, ledger=directory/"company.db", tick=tick, end=end, remaining=max(0, end-tick), aligned=spread <= world_state.ALIGNED, spread=spread,
                nev=ours["score"]["net_economic_value"], rank=ours["rank"], cash=board["cash"], own_rate=own, rate_ticks=span, gap=gap,
                gap_at_end=None if None in (own, theirs) else gap+(theirs-own)*(end-tick), site=site, board=board, catalog=catalog, book=read("book.json"),
                rfps=read("rfps.json"), hubs=read("orbital-inputs.json"), calibration=read("mine-calibration.json"), config=cfg)


def option(id, strategy, name, *, feasible, delta, spend=0., first_output=None, reasons=(), stresses=None, break_even=None, consumes=None, uses=(),
           assumptions=(), next_measurement="", evidence=(), detail=None):
    """`delta` is (low, base, high) in USD, or None when it cannot be stated. `consumes` is {node: {commodity: tonnes}};
    `uses` names anything only one option can have, such as a ship or the drills of a site."""
    if feasible not in (True, False, None):
        raise ValueError("feasible is True, False or None")
    if delta is not None:
        low, base, high = map(float, delta)
        if not all(map(math.isfinite, (low, base, high))) or not low <= base <= high:
            raise ValueError(f"{id}: delta needs finite low <= base <= high")
        delta = dict(low=round(low), base=round(base), high=round(high))
    if any(s not in STATUS for _, s in assumptions):
        raise ValueError(f"{id}: an assumption is {', '.join(STATUS)}")
    if not math.isfinite(spend) or spend < 0:
        raise ValueError(f"{id}: spend")
    return dict(id=id, strategy=strategy, name=name, feasible=feasible, delta=delta, spend_usd=round(spend), first_output=first_output, reasons=list(reasons),
                stresses={k: round(v) for k, v in (stresses or {}).items()}, break_even=break_even or {}, consumes=consumes or {}, uses=list(uses),
                assumptions=[dict(name=n, status=s) for n, s in assumptions], next_measurement=next_measurement, evidence=list(evidence), detail=detail or {})


if __name__ == "__main__":
    f = freeze()
    print({k: f[k] for k in ("tick", "end", "remaining", "aligned", "spread", "nev", "rank", "cash", "own_rate", "rate_ticks", "gap", "gap_at_end")})
