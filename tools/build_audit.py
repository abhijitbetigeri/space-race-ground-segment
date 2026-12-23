"""Audit local build receipts against score snapshots. Outputs aggregate JSON only."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from tools.orbital_p0 import matched_appraisal

SITE = re.compile(r"\bat '?([a-z0-9_]+)'?(?: |$)")
EXPAND = re.compile(r"from x(\d+) -> x(\d+) \(\+(\d+) units?, \+\$([\d,]+) basis\)")
BUILD = re.compile(r"from local BOM \(est\. value \$([\d,]+)\)")


def latest():
    paths = Path.home().glob(".cache/huggingface/hub/datasets--abhijitbetigeri--space-race-ops/snapshots/*/company.db")
    path = max(paths, key=lambda p:p.stat().st_mtime, default=None)
    if not path:
        raise FileNotFoundError("supply a frozen company ledger with --ledger")
    return path


def accepted(action, summary):
    if action["kind"]=="build_assembly":
        m = BUILD.search(summary)
        if m and summary.startswith("fabricated ") and not action.get("packed"):
            return 1, int(m[1].replace(",", ""))
    else:
        m = EXPAND.search(summary)
        if m and summary.startswith("expanded "):
            n = int(m[3])
            if n>0 and n==int(m[2])-int(m[1]) and n==action.get("add_units"):
                return n, int(m[4].replace(",", ""))
    return None


def audit(path, controls=()):
    totals = defaultdict(Counter)
    rows = defaultdict(list)
    limits = defaultdict(set)
    unmatched = 0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        cutoff = db.execute("select max(tick) from orders").fetchone()[0]
        query = """select state,actions,receipts from orders
                   where actions like '%use_local_fabrication%' order by tick,rowid"""
        for state, actions, receipts in db.execute(query):
            batch, replies = json.loads(actions), json.loads(receipts or "[]")
            for i, action in enumerate(batch):
                if (action.get("kind") not in ("build_assembly","expand_facility")
                        or action.get("use_local_fabrication") is not True):
                    continue
                reply = replies[i] if len(batch)==len(replies) else {}
                tick = reply.get("tick")
                text = reply.get("summary") or ""
                m = SITE.search(text)
                if (state not in ("done","failed") or type(tick) is not int or not m
                        or action.get("node_id",m[1])!=m[1]
                        or type(reply.get("ok")) is not bool):
                    unmatched+=1
                    continue
                site = m[1]
                if not reply["ok"]:
                    cap = re.search(r"> (\d+) builds/tick",text)
                    if cap:
                        limits[site].add(int(cap[1]))
                    totals[site]["rejections"]+=1
                    continue
                event = accepted(action,text)
                if event is None:
                    unmatched+=1
                    continue
                units,basis = event
                totals[site][tick]+=units
                pair = db.execute("select tick,nev from history where tick in (?,?) and nev>0 order by tick",
                                  (tick-1,tick)).fetchall()
                entry = dict(tick=tick, units=units, reported_basis_usd=basis,
                             adjacent_scores=len(pair)==2, measured_net_per_unit=None)
                if len(pair)==2:
                    candidates = [c for c in controls if c.get("site")==site and c.get("tick")==tick]
                    if len(candidates)==1:
                        control = candidates[0]
                        trial = matched_appraisal(dict(control, before=pair[0][1],after=pair[1][1],
                            units=units, start=tick-1,end=tick,receipt=tick,confirmed=True))
                        if trial:
                            entry["measured_net_per_unit"]=trial["per_unit"]
                rows[site].append(entry)
    sites = {}
    concurrent = Counter()
    asteroid = dict(accepted_receipts=0,peak_units_per_tick=None,simultaneous_sites=0,measured_appraisals=0)
    matches = Counter(r["tick"] for events in rows.values() for r in events)
    for site, counts in sorted(totals.items()):
        peak = max((v for t,v in counts.items() if type(t) is int),default=None)
        for r in rows[site]:
            if matches[r["tick"]]!=1:
                r["measured_net_per_unit"]=None
        is_asteroid = site.startswith(("belt_","nea_"))
        sites[site]=dict(asteroid=is_asteroid, peak_units_per_tick=peak, rejections=counts["rejections"],
                         observed_caps=sorted(limits[site]), accepted=rows[site])
        if is_asteroid and peak:
            concurrent.update(t for t in counts if type(t) is int)
            asteroid["accepted_receipts"]+=len(rows[site])
            asteroid["peak_units_per_tick"]=max(peak,asteroid["peak_units_per_tick"] or 0)
            asteroid["measured_appraisals"]+=sum(r["measured_net_per_unit"] is not None for r in rows[site])
    asteroid["simultaneous_sites"]=max(concurrent.values(),default=0)
    return dict(tick=cutoff,decision="hold", approved_usd=0,unmatched=unmatched, asteroid=asteroid, sites=sites)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger",type=Path)
    parser.add_argument("--controls",type=Path)
    args=parser.parse_args()
    controls=json.loads(args.controls.read_text()) if args.controls else []
    print(json.dumps(audit(args.ledger or latest(),controls),indent=2,allow_nan=False))
