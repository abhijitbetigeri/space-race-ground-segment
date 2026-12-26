"""Standing approvals for named missions: so many ships, so many tankers and a total amount, never more.

    "approved_missions": {"moon-mine-3": {"ships": 1, "tankers": 5, "max_usd": 4600000}}

A ship that carries machines from Earth needs them named, each at most once: "kits": ["mn_seed_v3"].
A ship built in orbit needs its rare materials named too: "materials": ["thorium_isotopes"].
Optional: "unbooked_usd" is what earlier flights really cost beyond the estimates in the ledger. With "share_supply" a
mission's last tonnes may ride on a supply flight for the stations; it counts as one tanker and pays for its part by weight.

Counted in the ledger from the day the approval is given. Everything else still needs growth_review.
"""
import math

from rules import bridge

from . import mandate

CARGO = {"lox", "lh2", "lch4", "silicon", "avionics", "structural_parts"}
NONE = {"ships": 0, "tankers": 0, "usd": 0.0}


def _bill(ledger, plan):
    """(mission name, "ships" or "tankers", dollars) of a plan, or None when it serves no mission."""
    if plan.get("expedition"):
        return plan["expedition"], "ships", plan["cost"]
    rider = plan.get("rider") if plan.get("repair_supply") is True else None
    to, usd = (rider["id"], rider["usd"]) if rider else (plan.get("tanker_for"), plan["cost"])
    e = next((e for e in ledger.get("expeditions") or [] if to and e["id"] == to), None)
    return (e["name"], "tankers", usd) if e else None


def mission(ledger, plan, cfg, tick=None):
    """The mission whose approval covers this flight, or None. A mission without its own may fall under the standing one, see mandate.py."""
    bill = _bill(ledger, plan)
    grant = (cfg.get("approved_missions") or {}).get(bill[0]) if bill else None
    if bill and grant is None:
        grant, _ = mandate.grant(ledger, cfg, bill[0], tick, bill[1], bill[2])
    if not grant or (plan.get("rider") and not grant.get("share_supply")) or not set(plan["cargo"]) <= CARGO | set(grant.get("materials") or ()):
        return None
    name, kind, usd = bill
    kits = [k["bp"] if isinstance(k, dict) else k for k in plan.get("kits") or ()]
    if kits and (kind != "ships" or len(kits) != len(set(kits)) or not set(kits) <= set(grant.get("kits") or ())):
        return None
    used = dict(NONE, **(ledger.get("mission_spend") or {}).get(name, {}))
    gate = bridge.spend_decision(used=used[kind], granted=grant.get(kind, 0), spent=math.ceil(used["usd"] + grant.get("unbooked_usd", 0.0)),
                                 cost=math.ceil(usd), max_usd=int(grant["max_usd"]))
    return name if gate["allow"] else None


def spend(ledger, name, plan):
    book, (_, kind, usd) = ledger.get("mission_spend") or {}, _bill(ledger, plan)
    used = dict(NONE, **book.get(name, {}))
    ledger.set("mission_spend", dict(book, **{name: dict(used, **{kind: used[kind] + 1, "usd": used["usd"] + usd})}))
