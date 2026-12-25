"""A person's standing approval for asteroid mines that pass their checks: so many ships, so many dollars, until a tick.

    "mandate": {"words": "...", "since_tick": 155500, "until_tick": 171360, "ships": 8, "per_body": 2, "tankers": 6,
                "max_usd_each": 5500000, "max_usd": 44000000, "kits": ["mn_seed_v3"], "counts": ["ast-mine-5"], "cleared": ["ast-mine-3"]}

It covers a mission only while company/checked.json holds a passed check of exactly that mission (tools/auto_approve.py writes it):
one changed setting and the check no longer counts. The mine was simulated with no more ore than the mission's own `least_ore_t`, and
evidence.ready holds the ship, before it is bought and again before it leaves, when others have left less than that; so a check does not age. A ship lost since `since_tick` stops every further ship until a person puts
its name under `cleared`; tankers for a ship that is already up go on. `counts` names missions approved by themselves that use up the same limits.
A mission named in approved_missions is not touched by any of this.
"""
import hashlib
import json
import math
from pathlib import Path

from rules import bridge

FILE = Path(__file__).parent / "checked.json"


def digest(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def checked():
    try:
        book = json.loads(FILE.read_text())
        return book if isinstance(book, dict) else {}
    except (OSError, ValueError):
        return {}


def _whole(m, *keys):
    return all(type(m.get(k)) is int and m[k] >= 0 for k in keys)


def grant(ledger, cfg, name, tick, kind="ships", usd=0.0, book=None):
    """(the grant this mission gets, "") or (None, why not)."""
    m = cfg.get("mandate")
    if not m:
        return None, "no standing approval"
    if not _whole(m, "since_tick", "until_tick", "ships", "per_body", "tankers", "max_usd_each", "max_usd") or type(tick) is not int:
        return None, "the standing approval is not readable"
    specs = {s["name"]: s for s in cfg.get("expeditions") or []}
    spec, own = specs.get(name), set(cfg.get("approved_missions") or {})
    if spec is None or name in own or not spec.get("land") or not str(spec.get("body", "")).startswith("ast_"):
        return None, "not an asteroid mine of the plan"
    if not (spec.get("least_lh2_t") or 0.0) >= 1.0:
        return None, "the mission does not refuse to leave with less than 1 t of hydrogen for the landing"
    spent, flown = ledger.get("mission_spend") or {}, ledger.get("expeditions") or []
    under = {n for n in specs if n not in own and str(specs[n].get("body", "")).startswith("ast_")} | set(m.get("counts") or ())
    if not math.isfinite(usd) or usd < 0:
        return None, "no price"
    if kind == "ships":
        if not m["since_tick"] <= tick <= m["until_tick"]:
            return None, "the standing approval has run out"
        c = (checked() if book is None else book).get(name) or {}
        if c.get("passed") is not True or c.get("spec") != digest(spec):
            return None, "no passed check of this mission as it stands"
        if type(c.get("tick")) is not int or c["tick"] > tick:
            return None, "its check has no date"
        lost = [e["name"] for e in flown if e.get("lost") and e["name"] not in (m.get("cleared") or ())]
        if lost:
            return None, f"{', '.join(lost)} was lost and the cause is not cleared"
    ships = lambda names: sum((spent.get(n) or {}).get("ships", 0) for n in names)
    dollars = math.ceil(sum((spent.get(n) or {}).get("usd", 0.0) for n in under))
    if kind == "ships":
        there = {n for n in under if (specs.get(n) or {}).get("body") == spec["body"]}
        for text, used, most in (("ships", ships(under), m["ships"]), ("ships to this body", ships(there), m["per_body"])):
            if not bridge.spend_decision(used=used, granted=most, spent=dollars, cost=math.ceil(usd), max_usd=m["max_usd"])["allow"]:
                return None, f"the limit of {text} or of the total is reached"
    elif not ships({name}):
        return None, "no ship of this mission was bought"
    elif dollars + math.ceil(usd) > m["max_usd"]:
        return None, "the total is reached"
    return {"ships": 1, "tankers": m["tankers"], "max_usd": m["max_usd_each"], "share_supply": True, "kits": list(m.get("kits") or ())}, ""
