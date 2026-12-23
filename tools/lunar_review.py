"""Receipt and trajectory diagnostics only. No controller calls."""
import json

from company import astro, expedition, fuel


def evidence(db, mission):
    rocket = mission.get("rocket")
    if not rocket:
        return {}
    result = {"accepted":0, "rejected":0, "mix_errors":0}
    query = """select tick,state,actions,receipts from orders
               where planner='expedition' and tick>=? order by tick,rowid"""
    for tick,state,actions,receipts in db.execute(query,(mission.get("since",0),)):
        batch, replies = json.loads(actions), json.loads(receipts or "[]")
        for i, action in enumerate(batch):
            kind = action["kind"]
            if action.get("assembly_id") != rocket or kind not in ("refuel_assembly","launch_transit"):
                continue
            reply = replies[i] if len(replies)==len(batch) else {}
            ok = reply.get("ok") if state in ("done","failed") else None
            stamp = reply.get("tick") or tick
            status = "Confirmed" if ok is True else "Rejected" if ok is False else "Unresolved"
            if kind=="launch_transit":
                result.update(departure=status, departure_tick=stamp)
                continue
            summary = reply.get("summary","").lower()
            if ok is True:
                result["accepted"] += 1
            elif ok is False:
                result["rejected"] += 1
                if "ratio violation" in summary:
                    result["mix_errors"] += 1
                    status = "Rejected · propellant ratio"
                elif "capacity" in summary or "tank" in summary:
                    status = "Rejected · tank limit"
            result.update(last_load=status, load_tick=stamp)
    return result


def scan(cat, spec, now, measurement=None):
    """Search future departures. Unknown stocks yield requirements only."""
    payload = expedition.ExpeditionPlanner._payload(spec)
    measured = measurement is not None
    if measured:
        payload = measurement["payload_t"]
        ship, stock = measurement["aboard"], measurement["depot"]
    else:
        ship = stock = dict.fromkeys(fuel.CAP,0)
    # Invalid observations must never become a zero-need trajectory.
    fuel.plan(payload,spec["land"],4,10,ship,stock)
    candidates = []
    first = max(now+fuel.MIN_LEAD,spec.get("not_before_tick",0))
    for tick in range(first,first+expedition.LOOK_TICKS):
        for hours in expedition.TOFS:
            try:
                dv = astro.transfer(cat,spec["from"],spec["orbit"],tick,hours).dv_total
            except (astro.LambertError, ValueError, ZeroDivisionError):
                continue
            if not 0 < dv < 100 or dv>spec.get("max_dv_km_s",100):
                continue
            p = fuel.plan(payload,spec["land"],dv,tick-now,ship,stock)
            if p.state=="infeasible":
                continue
            candidates.append(dict(tick=tick,hours=hours,required=p.departure_t,
                                   target=p.target,fit=tick-p.earliest_lead,
                                   short=p.short if measured else None, state=p.state if measured else None))
    candidates.sort(key=lambda x:(sum((x["short"] or {}).values()),sum(x["target"].values()),x["tick"]))
    return dict(payload=payload, first=first, count=len(candidates), choices=candidates[:3],
                measured=measured, last=first+expedition.LOOK_TICKS-1,
                minimum_burn=min((c["required"] for c in candidates),default=None))


def review(cat, spec, mission, now, measurement=None):
    proof = mission.get("evidence",{})
    result = dict(receipts=proof)
    if mission.get("lost"):
        return dict(result,message="Loss recorded · review mission before replanning")
    if mission.get("site") or mission.get("down"):
        return dict(result,message="Surface phase · verify deployment and production")
    if mission.get("sent") or proof.get("departure")=="Confirmed":
        return dict(result,message="Departure recorded · verify arrival")
    if proof.get("departure")=="Unresolved":
        return dict(result,message="Resolve transfer receipt before replanning")
    if not mission.get("rocket"):
        return dict(result,message="Waiting for expedition ledger")
    if measurement is not None and (measurement.get("tick") != now
            or measurement.get("rocket") != mission["rocket"] or measurement.get("node") != spec["from"]):
        measurement = None
        result["warning"] = "Inventory ignored · tick, ship or origin mismatch"
    result.update(scan(cat,spec,now,measurement))
    if proof.get("last_load")=="Unresolved":
        message = "Resolve last load receipt before any retry"
    elif proof.get("last_load")=="Rejected · propellant ratio":
        message = "Verify paired LOX and LH₂ amounts against onboard mix"
    elif not result["choices"]:
        message = "No tank-compatible transfer in search interval"
    elif not result["measured"]:
        message = "Verify current ship fuel, depot stock and payload"
    elif result["choices"][0]["short"]:
        message = "No stock-covered option · hold"
    else:
        message = "Check actual mixture, contact and cargo before departure review"
    return dict(result,message=message)
