"""Offline audit of stored repair receipts and Malapert power evidence."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3

from tools.chase_review import power_check

ROOT = Path(__file__).resolve().parents[1]
SITE = "malapert_ridge"
FAILURE = re.compile(r"at 'malapert_ridge' requires ([\d.]+) kWh power \(have ([\d.]+) kWh battery \+ ([\d.]+) kWh grid")
RESTORED = re.compile(r"to (\d+)% \(\+(\d+)%")


def latest():
    backups = Path.home().glob(".cache/huggingface/hub/datasets--abhijitbetigeri--space-race-ops/snapshots/*/company.db")
    return max(backups, key=lambda p:p.stat().st_mtime)


def receipts(path):
    """Count only aligned terminal action and receipt pairs. Do not export IDs."""
    restored = unknown = unmatched = rejected = 0
    power_actions = 0
    lowest = None
    failures = []
    later_success = None
    targets = set()
    uri = path.resolve().as_uri()+"?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri,uri=True)) as db:
        cutoff = db.execute("select max(tick) from orders").fetchone()[0]
        for tick,state,actions,replies in db.execute("""
                select tick,state,actions,receipts from orders
                where actions like '%repair_assembly%' or actions like '%power_beam%'
                or actions like '%subscribe_power_grid%' order by tick,rowid"""):
            batch, answers = json.loads(actions), json.loads(replies or "[]")
            if state not in ("done","failed") or len(batch)!=len(answers):
                unmatched += 1
                continue
            for act, rec in zip(batch,answers):
                kind = act.get("kind")
                summary = rec.get("summary") or ""
                if kind!="repair_assembly":
                    if rec.get("ok") is True and (kind=="subscribe_power_grid" or "power_beam" in json.dumps(act)):
                        power_actions += 1
                    continue
                target = act.get("assembly_id")
                if rec.get("ok") is True:
                    if target and target in targets:
                        later_success = rec.get("tick") or tick
                    match = RESTORED.search(summary)
                    if not match:
                        unknown += 1
                        continue
                    prior = int(match[1])-int(match[2])
                    restored += 1
                    lowest = min(lowest,prior) if lowest is not None else prior
                elif rec.get("ok") is False:
                    rejected += 1
                    match = FAILURE.search(summary)
                    if match:
                        if target:
                            targets.add(target)
                        failures.append(dict(order=tick,receipt=rec.get("tick"),required=float(match[1]),
                                             battery=float(match[2]),grid=float(match[3])))
                else:
                    unknown += 1
    return dict(order_cutoff=cutoff,parsed_successes=restored,lowest_inferred_percent=lowest,
                unparsed=unknown,unmatched_batches=unmatched,rejected=rejected,
                malapert_power_failures=failures,last_success_after_failure_tick=later_success,
                successful_power_related_actions=power_actions,zero_health_eligible=None)


def review(directory, ledger):
    def load(name):
        return json.loads((directory/(name+".json")).read_text())
    sample, feed, catalog = map(load, ("mission-observation","rfps","catalog"))
    evidence = receipts(ledger)
    tick = max(d["tick"] for d in (sample,feed,catalog))
    tick = max(tick,evidence["order_cutoff"] or 0)
    site = power_check(sample,feed,tick)
    if site:
        # A future rejected repair may establish a different demand.
        demand = evidence["malapert_power_failures"]
        site["required"] = demand[-1]["required"] if demand else None
        site["deficit"] = (max(0,site["required"]-site["battery"])
                           if demand and site["battery"] is not None else None)
        # An empty battery in full sun means the wreck does not charge itself.
        site["sunlight"] = next((n.get("solar_flux") for n in catalog.get("nodes",[]) if n["id"]==SITE),None)
    warnings = [name for name,stamp in (("site",sample["tick"]),("market",feed["tick"]),
                ("catalog",catalog["tick"]),("ledger",evidence["order_cutoff"]))
                if stamp is None or tick-stamp>32]
    grid = None
    if site and site["deficit"] is not None and "catalog" not in warnings:
        efficiency = catalog["processes"]["physics"]["power_beam_efficiency"]
        mod = next(m for m in catalog["modules"] if m["kind"]=="power_beamer")
        if not 0<efficiency<=1 or not math.isfinite(mod["beam_capacity_kw"]) or mod["beam_capacity_kw"]<=0:
            raise ValueError("invalid beam rating")
        sent = site["deficit"]/efficiency
        grid = dict(source_kwh=round(sent,4),source_kw_one_tick=round(sent/8.64,4),
                    rated_kw=mod["beam_capacity_kw"],efficiency=efficiency,
                    confirmed_provider=None,confirmed_grid_energy=None)
    return dict(tick=tick,decision="hold",approved_usd=0,stale=warnings,
                receipts=evidence,site=site,beam_scenario=grid)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,default=ROOT/"data/industry")
    parser.add_argument("--ledger",type=Path,help="Frozen SQLite backup, defaults to newest cached company ledger")
    args = parser.parse_args()
    print(json.dumps(review(args.directory,args.ledger or latest()),indent=2,allow_nan=False))
