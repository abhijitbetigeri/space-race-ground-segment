"""Private shadow monitor. Only GETs public snapshots and downloads a ledger backup."""
import argparse
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import time

from company import astro, designs, expedition, fuel, depot
from company.capital import compare
from tools.export_settlement import reconcile
from tools import chase_review, ice_review, solar, orbital_p0, mission_watch, lunar_review, race_intel, lunar_production, priority_watch, podium, podium_trials, free_research

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/industry"
OPS = "abhijitbetigeri/space-race-ops"
URLS = dict(megastructures="https://space-race.durableintel.com/v1/megastructures",
            book="https://space-race.durableintel.com/v1/market/orderbook",
            rfps="https://space-race.durableintel.com/v1/rfps",board="https://huggingface.co/datasets/abhijitbetigeri/space-race-ground-segment-live/resolve/main/status.json",
            ranks="https://space-race.durableintel.com/v1/leaderboard",
            catalog="https://space-race.durableintel.com/v1/catalog")


def read(path):
    return json.loads(path.read_text())


def save(path, text):
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def refresh_pulses(directory):
    from ground_segment.client import SpaceRaceClient
    cfg=read(ROOT/"company/config.json")
    with SpaceRaceClient() as client:
        mission=ledger()[1]
        spec,_=lunar_production.selected(cfg)
        if spec and mission.get("name")==spec["name"]:
            try:
                if mission.get("sent") and not mission.get("site") and spec.get("dest")==ice_review.SITE:
                    mission=dict(mission,site=ice_review.SITE)
                mission_watch.record(directory,client,cfg["company_id"],mission,spec,save)
            except Exception as exc:
                print("Free theater unavailable",type(exc).__name__,flush=True)
        sample=priority_watch.stream(client,cfg["company_id"],mission,cfg["hubs"])
        try:
            observations=[]
            counts=free_research.yards(client,cfg,observations)
        except Exception as error:
            print("Free yard observations unavailable",type(error).__name__,flush=True)
            counts={}
            observations=[]
        save(directory/"orbital-inputs.json",json.dumps(observations,allow_nan=False))
        save(directory/"yard-counts.json",json.dumps(counts,allow_nan=False))
    if sample.get("ice_assay"):
        save(directory/"ice-assay.json",json.dumps(sample["ice_assay"],allow_nan=False))
    save(directory/"fleet-pulse.json",json.dumps(sample,allow_nan=False))
    return sample


def refresh(directory):
    failed = []
    for key, url in URLS.items():
        try:
            raw = subprocess.check_output(["curl","-q","-fsSL","--max-time","18",url], timeout=22)
            obj = json.loads(raw)
            path = directory/(key+".json")
            if not path.exists() or obj["tick"] >= read(path)["tick"]:
                save(path, raw.decode())
            elif key not in ("rfps","book","megastructures"):
                failed.append(key)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            if key not in ("rfps","book","megastructures"):
                failed.append(key)
    try:
        subprocess.run(["hf","download",OPS,"company.db","--repo-type","dataset","--quiet"],
                       timeout=45, check=True, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        failed.append("ledger")
    return failed


def count_tankers(db, mission):
    if not mission:
        return
    row = db.execute("select v from kv where k='stored'").fetchone()
    ahead = (json.loads(row[0]) or {}).get(mission["name"], 0) if row else 0
    mission["ahead"] = ahead
    mission["tankers"] = mission.get("tankers", 0) + ahead


def ledger(path=None):
    if path is None:
        backups = (Path.home()/".cache/huggingface/hub").glob(
            "datasets--"+OPS.replace("/","--")+"/snapshots/*/company.db")
        path = max(backups, key=lambda p:p.stat().st_mtime, default=None)
    if path is None:
        return [], {}, None
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        series = db.execute("select tick,nev,cash,income from history where nev>0 order by tick desc limit 360").fetchall()
        row = db.execute("select v from kv where k='expeditions'").fetchone()
        spec,_=lunar_production.selected(read(ROOT/"company/config.json"))
        mine = next((e for e in json.loads(row[0]) if e["name"]==spec["name"]), {}) if row and spec else {}
        survey=db.execute("select v from kv where k='geoscan'").fetchone()
        if survey:
            try:
                mine["nearby_ice"]=ice_review.nearest(json.loads(survey[0]))
            except (ValueError, TypeError, AttributeError):
                pass
        count_tankers(db, mine)
        mine["evidence"] = lunar_review.evidence(db,mine)
        mine["builds"] = lunar_production.builds(db,mine)
        units = 0
        for actions, receipts in db.execute("select actions,receipts from orders where planner='mine' and state='done'"):
            batch, results = json.loads(actions), json.loads(receipts or "[]")
            if len(batch) != len(results):
                continue
            for action, receipt in zip(batch, results):
                if receipt.get("ok") is True and action.get("use_local_fabrication") is True:
                    if action["kind"] == "expand_facility":
                        units += action["add_units"]
                    elif action["kind"] == "build_assembly":
                        units += 1
        if series:
            mine["supply_audit"]=podium.supply_audit(db,series[0][0])
            mine["repair_audit"]=mission_watch.repair_audit(db,series[0][0])
        return series[::-1], mine, units
    finally:
        db.close()


def actuals(campaign, tick):
    records, mined = {}, {}
    for r in campaign.get("records", []):
        key = r["receipt"]
        if not isinstance(key,str) or not key or records.setdefault(key,r) != r:
            raise ValueError("invalid or conflicting receipt")
    events = []
    for r in records.values():
        if r["confirmed"] is not True:
            continue
        if type(r["tick"]) != int or not 0 <= r["tick"] <= tick:
            raise ValueError("receipt outside observation")
        if r["kind"] == "extracted":
            mass, product = r["tonnes"], r["product"]
            if not math.isfinite(mass) or mass <= 0 or not product:
                raise ValueError("invalid extraction")
            mined[product] = mined.get(product,0)+mass
        else:
            events.append(r)
    plan = campaign.get("plan", {"lines":[]})
    result = reconcile(plan, events)
    made = sum(x["produced"] for x in result["by_flight"].values())
    closed = (campaign.get("costs_complete") is True and plan["lines"]
              and result["outstanding_t"] < 1e-8 and result["sold_t"] > 0
              and any(e["kind"]=="expense" for e in events))
    return dict(mined=mined, made=made or None, sold=result["sold_t"] or None,
                expenses=result["recorded_expenses_usd"] if any(e["kind"]=="expense" for e in events) else None,
                profit=result["recorded_cash_delta_usd"] if closed else None)


def alternatives(cat, spec, flight, now):
    """Optimistic stock bound inferred only when both deficits are positive."""
    if (flight["fuel_state"] != "supply" or not flight["window"]
            or any((flight["short"] or {}).get(c,0) <= 0 for c in fuel.CAP)):
        return None
    dv, depart, _ = flight["window"]
    observed = flight["fuel_tick"]
    if not observed or not observed < depart or observed > now:
        return None
    payload = expedition.ExpeditionPlanner._payload(spec)
    empty = dict.fromkeys(fuel.CAP, 0)
    original = fuel.plan(payload, spec["land"], dv, depart-observed, empty, empty)
    # Each upward rounding of the reserve and shortfall adds less than one kg.
    upper = {c:original.target[c]-flight["short"][c]+.002 for c in fuel.CAP}
    if min(upper.values()) < 0:
        return None
    upper["lh2"] *= math.exp(-designs.LH2_BOILOFF*(now-observed))
    first = now+fuel.MIN_LEAD
    options = []
    for tick in range(first,first+expedition.LOOK_TICKS):
        for hours in expedition.TOFS:
            try:
                dv = astro.transfer(cat,spec["from"],spec["orbit"],tick,hours).dv_total
            except (astro.LambertError,ValueError,ZeroDivisionError):
                continue
            if not 0 < dv < 100:
                continue
            plan = fuel.plan(payload,spec["land"],dv,tick-now,empty,upper)
            if plan.state != "infeasible":
                options.append((sum(plan.short.values()),tick,hours,plan.short))
    if not options:
        return dict(count=0)
    total,tick,hours,short = min(options, key=lambda row:row[:3])
    return dict(count=len(options), start=first, best=tick, hours=hours, short=short,
                total=round(total,3), covered=sum(x[0]==0 for x in options))


def snapshot(directory, failed=(), backup=None):
    b, cat, ranks = [read(directory/(k+".json")) for k in ("board","catalog","ranks")]
    cfg = read(ROOT/"company/config.json")
    history, mission, units = ledger(backup)
    audit=mission.get("supply_audit")
    ticks = dict(board=b["tick"], market=cat["tick"], standings=ranks["tick"])
    if history:
        ticks["ledger"] = history[-1][0]
    else:
        history = [[t,None,c,i] for t,_,c,i,_ in b["history"]]
    pulse_path=directory/"fleet-pulse.json"
    pulse=read(pulse_path) if pulse_path.exists() and "stream" not in failed else None
    if (pulse and pulse.get("company")==cfg["company_id"] and pulse.get("rocket")==mission.get("rocket")
            and 0<=pulse["tick"]-max(ticks.values())<=32):
        ticks["stream"]=pulse["tick"]
    now = time.time()
    holds = ["Refresh failed for "+k for k in failed]
    if not -30 <= now-b["at"] <= 300 or max(ticks.values())-min(ticks.values()) > 32:
        holds.append("Stale or misaligned sources")
    if "ledger" not in ticks:
        holds.append("Ledger unavailable")
    fleet = ranks["leaderboard"]
    ours = next(x for x in fleet if x["score"]["company_id"]==cfg["company_id"])
    target = next((x for x in fleet if x["rank"]==ours["rank"]-1), None)
    nev = ours["score"]["net_economic_value"]
    gap = target["score"]["net_economic_value"]-nev if target else None
    spec,phase=lunar_production.selected(cfg)
    if spec is None:
        spec=dict(name="None",dest=None,max_tankers=0)
    if mission.get("name")!=spec["name"]:
        mission={}

    flight = {k:mission.get(k) for k in ("fuel_tick","fuel_state","short","tankers","ahead","window")}
    flight.update(name=spec["name"],phase=phase,limit=spec.get("max_tankers",0), cap=fuel.CAP, landed=bool(mission.get("site")))
    if flight["short"] and flight["tankers"] is not None:
        flight["min_lifts"] = depot.trips(flight["short"], {})
    inventory = directory/"lunar-stock.json"
    path=directory/"mission-observation.json"
    obs=read(path) if path.exists() else None
    if (obs and obs.get("rocket")==mission.get("rocket") and "aboard" in obs
            and 0 <= obs["tick"]-max(ticks.values()) <= 32):
        ticks["theater"]=obs["tick"]
        if max(ticks.values())-min(ticks.values())>32 and not holds:
            holds.append("Theater out of sync")
    measured=read(inventory) if inventory.exists() else None
    if "theater" in ticks:
        measured=obs
    flight["review"] = lunar_review.review(cat,spec,mission,max(ticks.values()),measured)
    cautions=mission_watch.diagnose(obs,mission,max(ticks.values()))
    if cautions and obs.get("aboard"):
        flight["review"]["warning"]="Hold departure · "+" · ".join(cautions)
    if "theater" in ticks:
        flight["observed"]=dict(tick=obs["tick"], interval=obs.get("interval"))
        if flight["review"].get("choices") and flight["review"]["measured"]:
            stress=mission_watch.last_lift(obs,flight["review"]["choices"][0])
            if stress:
                flight["late_lift"]=stress
                normal,high=stress["cases"]
                cautions.append(f'Late supply to tick {stress["departure"]} without depot credit · {normal["tonnes"]} t at current loss · {high["tonnes"]} t at +25% loss · {fuel.TANKER_LOAD} t per lift')
    if (flight["window"] and flight["window"][1]<spec.get("not_before_tick",0)):
        cautions.append("Ledger window precedes local departure limit")
    if phase!="No lunar plan" and not mission.get("rocket") and cat.get("nodes"):
        flight["review"]=dict(receipts={},message=phase+" · no matched ship · scenario only",
                              **lunar_review.scan(cat,spec,max(ticks.values())))
    if mission.get("payload") is not None and not math.isclose(mission["payload"],expedition.ExpeditionPlanner._payload(spec)):
        holds.append("Ledger and configured payload differ")
    if (phase=="Active plan" and flight["fuel_state"]=="supply" and flight["window"] and flight["short"]
            and flight["tankers"] is not None and flight["fuel_tick"]==max(ticks.values())
            and not holds and not cautions and flight["review"].get("choices")
            and mission.get("evidence",{}).get("last_load")!="Unresolved"):
        if flight["min_lifts"] > flight["limit"] - flight["tankers"]:
            flight["status"], flight["dispatch"] = "Tanker limit with reserves", []
        elif flight["min_lifts"] > math.ceil(sum(flight["short"].values()) / fuel.TANKER_LOAD):
            flight["status"], flight["dispatch"] = "Replan timing with reserves", []
        else:
            flight["status"], flight["dispatch"] = fuel.supply_schedule(
                flight["short"], max(ticks.values()), flight["window"][1], flight["limit"]-flight["tankers"])
    flight["scan"] = (alternatives(cat,spec,flight,max(ticks.values()))
                      if phase=="Active plan" and flight["review"].get("choices") and not flight["review"]["measured"]
                      and not holds and 0 <= max(ticks.values())-(flight["fuel_tick"] or 0) <= 32 else None)
    receipts = directory/"campaign.json"
    actual = actuals(read(receipts) if receipts.exists() else {}, max(ticks.values()))
    appraisal = directory/"lunar-appraisal.json"
    try:
        record = read(appraisal) if appraisal.exists() else None
        if record is not None and not isinstance(record,dict):
            raise ValueError
    except (ValueError,OSError):
        record = {"complete":False}
    production = lunar_production.report(spec,mission,record,ticks.get("ledger",0))
    portfolio = compare(b, cat, cfg, read(ROOT/"rules/limits.json"), read(ROOT/"plan/asteroid-example.json"),
                        read(ROOT/"plan/export-sensitivity.json"), holds)
    if production.get("cases"):
        case = next(c for c in production["cases"] if c["salvage"] and not c["rotate"]
                    and c["grade"]==0.02 and c["phase"]==0)
        delta=case["delta"]["bom"]
        low=min(c["delta"]["zero"] for c in production["cases"])
        blocks=["Conditional on salvage and sustained production","No expansion authorized"]
        if not mission.get("site"):
            blocks.append("Landing unconfirmed")
        if any(h["gaps"]["parts"]<0 for h in portfolio["hubs"]):
            blocks.append("Protect orbital repair stock")
        portfolio["ranked"].append(dict(name="Malapert replication",group="Mining",
            cost=0,ticks=production["ticks"],delta=delta,low=low,rate=delta/production["ticks"],
            downside=low/production["ticks"],blocks=blocks+holds,
            basis="Post-landing only · local inputs · material credit vs lowest zero-credit scenario"))
        portfolio["ranked"].sort(key=lambda x:x["rate"],reverse=True)
    watch=priority_watch.priorities(cat,b,cfg,spec,mission,max(ticks.values()),pulse,flight["review"],holds)
    for h in watch["maintenance"]:
        if h["runway"] is not None and h["gap"]<0:
            watch["reasons"].append(f'{h["node"]} needs {-h["gap"]:.1f} t parts to restore reserve')
    if phase!="Active plan":
        watch["reasons"].insert(0,phase+" · "+spec["name"])
    watch["repair_audit"]=mission.get("repair_audit")
    watch["reasons"][:0]=cautions
    feed=directory/"rfps.json"
    if feed.exists():
        watch["bids"]=mission_watch.calls_for_bids(read(feed),max(ticks.values()))
    race = race_intel.track(directory,ranks,cfg["company_id"])
    trials=podium_trials.select_trials(read(ROOT/"plan/podium-manifest.json"), spec, race["remaining"])
    hurdles={k:podium.hurdle(v,race["remaining"],trials) for k,v in race["windows"].items()}
    yards=directory/"yard-counts.json"
    research=free_research.scope(b,cat,cfg,audit,read(yards) if yards.exists() and not holds else None)
    inputs, book = directory/"orbital-inputs.json", directory/"book.json"
    if inputs.exists() and book.exists():
        try:
            observed=read(inputs)
            if ({h["node"] for h in observed}=={h["node"] for h in cfg["hubs"]}
                    and all(abs(h["tick"]-max(ticks.values()))<=2 for h in observed)):
                study=orbital_p0.analyze(cat,read(book),observed,cfg["company_id"],
                                         cfg["upkeep_usd_per_station_tick"])
                research["orbital"]=dict(study, holds=holds)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            print("Orbital study unavailable",type(exc).__name__,flush=True)
    try:
        research["solar"]=solar.study(solar.capture(directory))
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError, StopIteration) as exc:
        research["solar_error"]=type(exc).__name__
    try:
        research["ice"]=ice_review.review(ice_review.capture(directory,mission,cfg))
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError, StopIteration) as exc:
        research["ice_error"]=type(exc).__name__
    if obs and mission.get("rocket") and mission["rocket"]==obs.get("rocket"):
        try:
            research["repair_power"]=chase_review.power_check(
                obs, read(feed) if feed.exists() else None, max(ticks.values()))
        except (OSError, ValueError, TypeError, KeyError):
            research["repair_power"]=None
    try:
        research["chase"]=chase_review.benchmark(directory)
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError, sqlite3.Error) as exc:
        research["chase_error"]=type(exc).__name__
    return dict(research=research,hurdles=hurdles,audit=audit,watch=watch,production=production,race=race,ticks=ticks, at=b["at"], checked=now, rank=ours["rank"], gap=gap, nev=nev,
                belt=ours["score"]["belt_tonnage_extracted"], history=history, holds=holds,
                flight=flight, units=units, actual=actual, **portfolio)


def architecture(directory, state, backup=None):
    """Optional panel. Whatever goes wrong here, the rest of the page is published as before."""
    try:
        from tools import architecture_view
        state["research"]["architecture"]=architecture_view.panel(directory,backup)
    except Exception as error:
        print("Replication analysis unavailable",type(error).__name__,flush=True)
        state["research"]["architecture_error"]=type(error).__name__


def publish(directory, state):
    encoded = json.dumps(state, allow_nan=False).replace("<",r"\u003c")
    panels = Path(__file__).with_name("industry_panels.js").read_text()
    if any(k.startswith("architecture") for k in state["research"]):
        panels += Path(__file__).with_name("architecture_panel.js").read_text()
    html = Path(__file__).with_name("industry.html").read_text().replace("__PANELS__",panels).replace("__STATE__",encoded)
    with sqlite3.connect(directory/"decisions.db") as db:
        db.execute("create table if not exists decisions(tick integer primary key, checked real, decision text)")
        decision = {k:state[k] for k in ("ticks","pick","budget","ranked","holds","actual","flight","production","watch","research")}
        db.execute("insert or replace into decisions values(?,?,?)",
                   (state["ticks"]["board"],state["checked"],json.dumps(decision)))
    save(directory/"index.html", html)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--swarm", action="store_true",help="Run three offline audits on the current snapshots")
    parser.add_argument("--architecture", action="store_true",help="Show the replication decision left by tools.architecture")
    parser.add_argument("--rescan", action="store_true",help="Refresh offline asteroid trajectories before expiry")
    parser.add_argument("--stream",action="store_true",help="Read free event stream for health and income")
    parser.add_argument("--watch", type=int, metavar="SECONDS")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    if args.watch is not None and args.watch < 60:
        parser.error("use intervals of at least 60 seconds")
    DATA.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            failed=refresh(DATA) if args.refresh else []
            if args.stream:
                try:
                    refresh_pulses(DATA)
                except Exception as exc:
                    print("Free stream unavailable",type(exc).__name__,flush=True)
                    failed.append("stream")
            state = snapshot(DATA, failed, args.backup)
            if args.rescan:
                try:
                    chase_review.refresh(DATA,save)
                    state["research"]["chase"]=chase_review.benchmark(DATA)
                    state["research"].pop("chase_error",None)
                except Exception as error:
                    print("Trajectory refresh unavailable",type(error).__name__,flush=True)
            if args.swarm:
                try:
                    from tools import swarm_review
                    report=swarm_review.run(DATA,state,args.backup)
                    save(DATA/"swarm-review.json", json.dumps(report,allow_nan=False))
                    state["research"]["swarm"]=report["summary"]
                except Exception as error:
                    print("Offline audits unavailable",type(error).__name__,flush=True)
                    state["research"]["swarm_error"]=type(error).__name__
            if args.architecture:
                architecture(DATA,state,args.backup)
            publish(DATA,state)
            print(state["ticks"],state["pick"],state["holds"],flush=True)
        except Exception as error:
            if not args.watch:
                raise
            print("Snapshot unavailable",type(error).__name__,flush=True)
        if not args.watch:
            break
        time.sleep(args.watch)
