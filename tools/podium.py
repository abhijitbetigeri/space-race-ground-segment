"""Read-only NEV hurdles and actual resupply commitments."""
from collections import Counter
import json
import math
import re


def supply_audit(db, end, span=250):
    """Compare closed resupply commitments by start tick, using successful receipts."""
    costs=Counter()
    matched=excluded=estimated=0
    for name,spent in db.execute("""select name,spent from commitments where state='closed'
            and reason like 'Supply flight to %' and tick>? and tick<=?""",(end-span,end)):
        totals=Counter()
        valid=True
        for state,actions,replies in db.execute("""select state,actions,receipts from orders
                where commitment=? and cost>0""",(name,)):
            batch=json.loads(actions)
            answers=json.loads(replies or "[]")
            if len(batch)!=len(answers) or state not in ("done","failed"):
                valid=False
                break
            for action,reply in zip(batch,answers):
                if reply.get("ok") is False:
                    continue
                price=re.search(r"\bfor \$([\d,]+(?:\.\d+)?)",reply.get("summary",""))
                if (reply.get("ok") is not True or not price or
                        action.get("kind") not in ("build_assembly","spot_trade") or
                        (action["kind"]=="spot_trade" and action.get("delta_tonnes",0)<=0)):
                    valid=False
                    break
                totals[action.get("commodity","rocket")]+=float(price[1].replace(",",""))
        if not valid or not totals["rocket"] or not spent:
            excluded+=1
            continue
        costs.update(totals)
        estimated+=spent
        matched+=1
    return dict(end=end,span=span,matched=matched,excluded=excluded,estimated=estimated,
                recorded=sum(costs.values()),breakdown=dict(costs))


def hurdle(view, remaining, cases):
    """Direct pass of the current target, without relying on a fall by the leader."""
    if not remaining or not view["target"]:
        return None
    ours=next(r for r in view["rows"] if r["key"]==view["us"])
    target=next(r for r in view["rows"] if r["key"]==view["target"])
    if target["closing"] is None:
        return None
    residual=target["gap"]-target["closing"]*remaining
    return dict(target=target["name"],our_rate=ours["rate"],their_rate=target["rate"],
                target_rate=math.floor(target["rate"]+target["gap"]/remaining)+1,
                closing=target["closing"],residual=residual,
                scenarios=[dict(ticks=c["ticks"],cadence=c["cadence"],start_slack_ticks=remaining-c["ticks"],
                                after=residual-c["delta"]["bom"] if c["ticks"]<=remaining else None)
                           for c in cases if c["grade"]=="medium" and c["reserves"]==500000])
