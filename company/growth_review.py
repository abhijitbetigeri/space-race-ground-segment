"""One-use approval for a new discretionary growth proposal."""
import hashlib
import json
import math


def identity(plan):
    # Omit display text and changing estimates. Price is checked separately.
    scope = {k: v for k, v in plan.items() if k not in ("reason", "payback", "cost")}
    return hashlib.sha256(json.dumps(scope, sort_keys=True, allow_nan=False).encode()).hexdigest()


def allowed(ledger, plan, tick, approval):
    if (plan.get("repair_supply") is True and not plan.get("kits")
            and not {"ground", "tanker_for", "product", "expedition"}.intersection(plan)
            and set(plan.get("cargo", {})) <= {"avionics", "structural_parts", "silicon"} | ({"lox"} if plan.get("dodge") is True else set())):
        return True     # dodge: propellant the stations burn to avoid debris, in place of the parts that repair the damage
    digest = identity(plan)
    key = "growth-used:" + digest + ":" + str(approval.get("expires") if isinstance(approval, dict) else None)
    cost = plan["cost"]
    if (isinstance(approval, dict) and approval.get("scope") == digest
            and type(approval.get("expires")) is int and 0 <= tick <= approval["expires"]
            and type(approval.get("max_usd")) in (float, int)
            and 0 < cost <= approval["max_usd"] < math.inf):
        with ledger.db:
            used = ledger.db.execute("INSERT OR IGNORE INTO kv(k,v) VALUES (?,?)", (key, json.dumps(tick)))
        if used.rowcount == 1:
            return True
    ledger.note(tick, "growth", "approval_required", f"{digest} estimate USD {cost:.2f} {plan['reason']}")
    return False
