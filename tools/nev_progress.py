"""Measure changes in local leaderboard snapshots and prioritize depleted sites."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median

from tools import build_audit, growth_discovery


def progress(db, ledger, company):
    times = db.execute("SELECT tick, checked FROM decisions ORDER BY tick DESC LIMIT 10").fetchall()
    rates = [(a-b)/(i-j) for (i,a),(j,b) in zip(times, times[1:]) if i>j and 0<a-b<300]
    history = [(t,json.loads(s).get(company)) for t,s in db.execute(
        "SELECT tick,scores FROM standings ORDER BY tick DESC LIMIT 25")]
    tick, now = history[0]
    previous = next(((t,r) for t,r in history if r and tick-t >= 100), None)
    sites = []
    for key,raw in ledger.execute("SELECT k,v FROM kv WHERE k LIKE 'mine:site:ast%:report'"):
        report = json.loads(raw)
        def read(suffix, default):
            row = ledger.execute("SELECT v FROM kv WHERE k=?", (key[:-6]+suffix,)).fetchone()
            return json.loads(row[0]) if row else default
        end = report["tick"]
        track = [p for p in read("track", []) if end-120 <= p[0] <= end-100]
        delta = report["value_usd"]-round(.88*track[-1][1]) if track else None
        sites.append(dict(site=key.split(":")[2], tick=end, spent=read("memory", {}).get("spent"),
                          parts_t=report["parts_t"], covered=report["covered"],
                          parts_gap_t=round(max(0,report["parts_needed_t"]-report["parts_t"]),1)
                          if report["loss_ahead"] is not None else None,
                          from_tick=track[-1][0] if track else None, estimated_hardware_delta=delta))
    return dict(tick=tick, rank=now["rank"], nev=round(now["nev"]),
                from_tick=previous[0] if previous else None,
                nev_delta=round(now["nev"]-previous[1]["nev"]) if previous else None,
                mined_t=round(now["belt"]-previous[1]["belt"],2) if previous else None,
                seconds_per_tick=round(median(rates),2) if rates else None,
                sites=sorted(sites,key=lambda r:r["estimated_hardware_delta"] or 0))


if __name__ == "__main__":
    company = json.loads(Path("company/config.json").read_text())["company_id"]
    def reader(path):
        return closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True))
    with reader(growth_discovery.DATA/"decisions.db") as db, reader(build_audit.latest()) as ledger:
        print(json.dumps(progress(db, ledger, company), indent=2))
