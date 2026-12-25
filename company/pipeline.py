"""Which new mine has to be decided next, and by when. It only tells; a ship needs a person's approval (approvals.py).

A mine is dug out 550 to 1,800 ticks after its landing, and a replacement takes 340 to 540 ticks from the decision to its landing, so
the replacement is due about when the mine lands: a rule on the ore that is left (75%, 50%, 30%, 15%) would come too late.
queue.json holds the candidates; tools/prospect.py makes them and plan/expansion-queue.md explains them.
"""
from __future__ import annotations

import json
from pathlib import Path

QUEUE = Path(__file__).with_name("queue.json")
SOON = 400          # ticks before the last decision from which a candidate is called due: about 33 minutes
MARGIN = 80         # start at least this long before the last decision: a start on the last tick bought a ship that never left
RISE, SPAN = 0.01, 100      # a mine still grows when its value rose by this share within this many ticks


def candidates(path=QUEUE):
    try:
        return json.loads(Path(path).read_text())["bodies"]
    except (OSError, ValueError, KeyError, TypeError):
        return []           # the page can do without it


def ahead(queue, tick, missions=()):
    """The open candidates, most urgent first: those already in a mission or past their last decision are left out."""
    taken = {m.get("body") or m.get("dest") for m in missions}
    out = []
    for q in queue:
        safe = q["last"] - MARGIN
        if q["body"] not in taken and tick <= q["last"]:
            out.append(dict(q, safe=safe, ticks_left=safe - tick, state="late" if tick > safe else "due" if safe - tick <= SOON else "open"))
    return sorted(out, key=lambda q: q["last"])


def steady(tracks, queue, tick, missions=()):
    """Does the next mine land before the last one stops growing? tracks: {site: [[tick, value], ...]}.

    "steady": one grows and another is under way. "no next mine": one grows, nothing follows it. "waiting": nothing grows until the
    next landing. "gap": nothing grows and nothing is coming. `next`: the safe candidate that lands first, for the last three."""
    growing = []
    for site, track in sorted(tracks.items()):
        near = [x for x in track if tick - SPAN <= x[0] <= tick]
        if len(near) > 1 and near[-1][1] > (1.0 + RISE) * near[0][1]:
            growing.append(site)
    taken = {m.get("body") or m.get("dest") for m in missions}
    coming = sorted([q["lands"], q["body"]] for q in queue if q["body"] in taken and q["lands"] > tick)
    state = ("steady" if coming else "no next mine") if growing else ("waiting" if coming else "gap")
    safe = [q for q in ahead(queue, tick, missions) if q["state"] != "late"]
    return {"state": state, "growing": growing, "coming": coming,
            "next": None if coming or not safe else min(safe, key=lambda q: q["lands"])["body"]}


def pace(history, tick, span=1000):
    """Net growth: the change of NEV over the last `span` ticks (scaled when the record is shorter) and the distance below its peak.

    history: [[tick, nev], ...]. Net means after wear and repairs, because NEV already counts them."""
    seen = [x for x in history if x[1] is not None and x[0] <= tick]
    if not seen:
        return None
    near = [x for x in seen if x[0] >= tick - span]
    first, last, peak = near[0] if near else seen[-1], seen[-1], max(x[1] for x in seen)
    long = last[0] - first[0]
    return {"per_1000": round((last[1] - first[1]) * 1000 / long) if long >= 100 else None, "peak": peak,
            "below_peak": round(1.0 - last[1] / peak, 3) if peak > 0 else None}
