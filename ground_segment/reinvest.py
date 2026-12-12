"""Auto-reinvest loop: buy and fly another transmitter station whenever cash allows.

Rules (all must hold before a new campaign starts):
  * cash >= reserve + estimated launch cost
  * measured payout per station >= min_payout (flare dips ignored)
  * tick < last_tick (a station launched later cannot pay for itself)
It stops for good when the payout or tick rule fails, or a campaign fails.

    python -m ground_segment.reinvest --start 8
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import db
from .campaign import EST_COST, log, run
from .client import SpaceRaceClient


def payout_per_station(window: int = 60):
    """Upper-quartile revenue per tick over the window, divided by station count."""
    conn = db.connect()
    rows = conn.execute(
        "SELECT tick, payload_json FROM stream_packets WHERE kind='telemetry_pulse' ORDER BY tick DESC LIMIT ?",
        (window + 1,),
    ).fetchall()[::-1]
    if len(rows) < 12:
        return None, 0, None
    deltas, prev = [], None
    for _, pj in rows:
        rev = json.loads(pj).get("beamed_power_revenue_usd")
        if rev is not None and prev is not None:
            deltas.append(rev - prev)
        prev = rev if rev is not None else prev
    last = json.loads(rows[-1][1])
    n = sum(1 for a in last.get("assemblies", []) if str(a.get("label", "")).startswith("beam"))
    if not deltas or n == 0:
        return None, n, last
    deltas.sort()
    q3 = deltas[int(0.75 * (len(deltas) - 1))]
    return q3 / n, n, last


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, required=True, help="number of the next campaign id (c<N>)")
    ap.add_argument("--reserve", type=float, default=500_000.0)
    ap.add_argument("--min-payout", type=float, default=150.0)
    ap.add_argument("--last-tick", type=int, default=9000)
    ap.add_argument("--max-new", type=int, default=20)
    a = ap.parse_args(argv)
    client = SpaceRaceClient()
    n_id, launched = a.start, 0
    while launched < a.max_new:
        payout, stations, last = payout_per_station()
        if last is None:
            time.sleep(10)
            continue
        tick, cash = last.get("tick", 0), last.get("cash") or 0.0
        if tick >= a.last_tick:
            log("reinvest_stop", reason=f"tick {tick} past {a.last_tick}")
            return 0
        if payout is not None and payout < a.min_payout:
            log("reinvest_stop", reason=f"payout {payout:.0f}/station/tick below {a.min_payout:.0f}")
            return 0
        if payout is None or cash < a.reserve + EST_COST:
            time.sleep(10)
            continue
        cid = f"c{n_id}"
        log("reinvest_go", campaign=cid, tick=tick, cash=round(cash), stations=stations, payout=round(payout))
        try:
            ok = run(cid, client, a.reserve)
        except Exception as exc:
            log("error", campaign=cid, error=f"{type(exc).__name__}: {exc}"[:300])
            ok = False
        if not ok:
            log("reinvest_stop", reason=f"campaign {cid} did not reach DEPLOYED")
            return 1
        n_id += 1
        launched += 1
        time.sleep(30)  # let the new station show up in telemetry before measuring again
    log("reinvest_stop", reason="max_new reached")
    return 0


if __name__ == "__main__":
    sys.exit(main())
