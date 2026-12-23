"""Longitudinal observations keyed by company, independent of rank changes."""
import json
import math
import sqlite3

FIELDS = dict(nev="net_economic_value", added="epoch_value_added",
              physical="physical_off_earth_assets_value", infra="infrastructure_revenue",
              belt="belt_tonnage_extracted", contracts="contracts_completed")


def observations(ranks):
    if ranks.get("axis", "all_time_nev") != "all_time_nev":
        raise ValueError("expected all-time NEV standings")
    rows = {}
    for entry in ranks["leaderboard"]:
        score = entry["score"]
        key = score["company_id"]
        if not key or key in rows:
            raise ValueError("ambiguous company")
        row = {field:score.get(source) for field,source in FIELDS.items()}
        if row["nev"] is None or any(v is not None and not math.isfinite(v) for v in row.values()):
            raise ValueError("invalid leaderboard metric")
        rows[key] = dict(row, name=score.get("name") or key, rank=entry["rank"])
    return rows


def comparison(rows, us, span, previous, remaining):
    result = []
    for key,row in rows.items():
        old = (previous or {}).get(key,{})
        changes = {k:row[k]-old[k] if row[k] is not None and old.get(k) is not None else None
                   for k in ("nev","physical","infra","belt","contracts")}
        gain = row["added"] if previous is None else changes["nev"]
        rate = gain/span if gain is not None and span > 0 else None
        result.append(dict(row, key=key, rate=rate, changes=changes,
                           move=old["rank"]-row["rank"] if old else None))
    result.sort(key=lambda r:r["rank"])
    ours = next(r for r in result if r["key"] == us)
    target = next((r for r in result if r["rank"] == ours["rank"]-1), None)
    rival = None
    for r in result:
        gap = r["nev"]-ours["nev"]
        pace = None if None in (r["rate"],ours["rate"]) else ours["rate"]-r["rate"]
        eta = math.ceil(gap/pace) if pace and gap*pace > 0 else None
        r.update(gap=gap, closing=pace, eta=eta)
        if r is target and remaining and r["rate"] is not None:
            r["required"] = r["rate"]+gap/remaining
            if pace is not None:
                r["extra"] = max(0,gap/remaining-pace)
        if r["rank"]>ours["rank"] and eta and (rival is None or eta<rival["eta"]):
            rival = r
    return dict(span=span, rows=result, us=us, target=target and target["key"],
                threat=rival and rival["key"])


def track(directory, ranks, us):
    rows = observations(ranks)
    tick = ranks["tick"]
    start = ranks.get("epoch_start_tick",tick)
    span = tick-start
    remaining = max(0,ranks.get("epoch_length_ticks",0)-span)
    if span < 0 or us not in rows:
        raise ValueError("invalid standings snapshot")
    windows = {"Epoch": comparison(rows,us,span,None,remaining)}
    with sqlite3.connect(directory/"decisions.db") as db:
        db.execute("create table if not exists standings(tick integer primary key, epoch_start integer, scores text)")
        db.execute("insert or replace into standings values(?,?,?)",(tick,start,json.dumps(rows,allow_nan=False)))
        for size in (250,1000):
            prior = db.execute("""select tick,scores from standings where epoch_start=?
                and tick between ? and ? order by tick limit 1""",(start,tick-size,tick-10)).fetchone()
            if prior and tick-prior[0] not in [w["span"] for k,w in windows.items() if k!="Epoch"]:
                windows[str(tick-prior[0])+" ticks"] = comparison(
                    rows,us,tick-prior[0],json.loads(prior[1]),remaining)
    return dict(tick=tick, remaining=remaining, windows=windows)
