"""What a mission's simulation assumes, and where each number comes from. The verdicts are rules/gates.bend's.

evidence.json holds one named set of facts per kind of mission. Each fact is

    "model"  the number the simulator uses (tests/test_evidence.py compares it with the simulator itself)
    "seen"   what was read from the game, with "source"; or
    "accepted_by"  a person who took this risk by name, because it cannot be measured before going
    "cautious"     "low" or "high": which side of the measurement is the safe one

A fact with neither is a guess, and one guess holds the mission. So does a published field of the landing site that
nobody has looked at: "site_fields" says for each what uses it or why it does not matter.
"""
import json
from pathlib import Path

from rules import bridge
from .mine import BLUEPRINTS, night_ok

BOOK = json.loads((Path(__file__).parent / "evidence.json").read_text())


def _row(f):
    if "seen" in f:
        low = {"low": True, "high": False}[f["cautious"]]
        return ("measured", f["model"], f["seen"], low)
    return ("accepted" if f.get("accepted_by") else "guess", 0, 0, False)


def facts(spec, node, book=None):
    """{name: row} of everything this landing rests on."""
    book = book or BOOK
    out = {name: _row(f) for name, f in (book["missions"].get(spec.get("evidence")) or {}).items()}
    if not node:
        out["the landing site"] = ("guess", 0, 0, False)      # never read: nothing is known about it
    for field in node or {}:
        if field not in book["site_fields"]:
            out[f"site field {field}"] = ("guess", 0, 0, False)
    return out


def ready(spec, node, book=None):
    """(may it leave, why not). Missions that do not land carry a probe under its own cap and need no evidence."""
    if not spec.get("land"):
        return True, ""
    rows = facts(spec, node, book)
    if not rows or not bridge.evidence_decision(facts=list(rows.values()))["allow"]:
        each = bridge.decide_many("evidence", [{"facts": [r]} for r in rows.values()])
        bad = [f"{n} ({a['reason']})" for n, a in zip(rows, each) if not a["allow"]]
        return False, "not ready to leave: " + (", ".join(bad) or "no evidence")
    dark = (spec.get("mine") or {}).get("dark_ticks")
    weak = [k for k in spec.get("kits") or () if k in BLUEPRINTS and not night_ok(k, dark)]
    if weak and dark is None:
        return False, "the longest night there is not known"
    return (False, f"{', '.join(weak)} would not outlast a night of {dark} ticks") if weak else (True, "")

