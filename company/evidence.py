"""What a mission's simulation assumes, and where each number comes from. The verdicts are rules/gates.bend's.

evidence.json holds one named set of facts per kind of mission. Each fact is

    "model"  the number the simulator uses (tests/test_evidence.py compares it with the simulator itself)
    "seen"   what was read from the game, with "source"; or
    "accepted_by"  a person who took this risk by name, because it cannot be measured before going, and
    "accepted_for" the missions they took it for: the next mission asks again
    "cautious"     "low" or "high": which side of the measurement is the safe one

A fact with neither is a guess, and one guess holds the mission. So does a published field of the landing site that
nobody has looked at: "site_fields" says for each what uses it or why it does not matter.
"""
import json
from pathlib import Path

from rules import bridge
from . import bodies
from .mine import BLUEPRINTS, night_ok

HOT_K = 365                 # the operator's limit since 24 December (350 and 345 before), for the ground at the point nearest the Sun.
KEPT_K = 350                # above it the mine must repair in time and keep parts for the wear ahead ("preserve"): without, a mine at 364 K ends worth a third
                            # Read machine by machine at ast_s_0026, ticks 157389-157672, health per 1,000 ticks by the machine's own temperature:
                            # at rest 0.008 below 349 K, 0.20 at 349-354, 0.27-0.31 at 357-368, 0.46-0.58 at 369-392; above 395 K it is destroyed.

BOOK = json.loads((Path(__file__).parent / "evidence.json").read_text())
for _name, _base in BOOK["based_on"].items():          # a second site of the same kind states only what differs there
    BOOK["missions"][_name] = {n: x for n, x in {**BOOK["missions"][_base], **BOOK["missions"][_name]}.items() if x}      # null: does not apply there


def _row(f, mission):
    if "seen" in f:
        low = {"low": True, "high": False}[f["cautious"]]
        return ("measured", f["model"], f["seen"], low)
    return ("accepted" if f.get("accepted_by") and mission in f.get("accepted_for", ()) else "guess", 0, 0, False)


def facts(spec, node, book=None):
    """{name: row} of everything this landing rests on."""
    book = book or BOOK
    out = {name: _row(f, spec.get("name")) for name, f in (book["missions"].get(spec.get("evidence")) or {}).items()}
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
    warm = bodies.hottest_k(node or {})
    if warm is not None and warm > HOT_K:
        return False, f"its ground reaches {warm:.0f} K at the closest to the Sun, machines wear out above {HOT_K}"
    if warm is not None and warm > KEPT_K and not (spec.get("mine") or {}).get("preserve"):
        return False, f"its ground reaches {warm:.0f} K at the closest to the Sun, and the mine keeps no parts for repairs (preserve)"
    for ore, least in ((spec.get("mine") or {}).get("least_ore_t") or {}).items():
        left = ((node or {}).get("ore_left_t") or {}).get(ore, 0.0)
        if left < least:                # others dig there too
            return False, f"only {left:,.0f} t of {ore} are left there, {least:,.0f} are planned for"
    dark = (spec.get("mine") or {}).get("dark_ticks")
    weak = [k for k in spec.get("kits") or () if k in BLUEPRINTS and not night_ok(k, dark)]
    if weak and dark is None:
        return False, "the longest night there is not known"
    return (False, f"{', '.join(weak)} would not outlast a night of {dark} ticks") if weak else (True, "")

