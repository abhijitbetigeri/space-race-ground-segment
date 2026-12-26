"""Stop after a lost ship. A ship that debris wore down until it was taken apart is as lost as one that crashed, though no flight reports it.

After one, no further mission starts (no kit, no fuel, no ship) until the operator has answered. The answer is a file beside the ledger, never part of
a release, so that a yes needs no new deployment and a deployment is never a yes:

    data/ship_answer.json   {"covers": ["methane-9", ...], "words": "<the operator's own words>", "at": "<when>"}

It covers only the ships it names: the next loss asks again. A file that is missing or cannot be read is no answer. Missions under way go on.
"""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data" / "ship_answer.json"


def covered():
    try:
        a = json.loads(FILE.read_text())
        return set(a["covers"]) if isinstance(a["covers"], list) and isinstance(a.get("words"), str) and a["words"].strip() else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def held(ledger, since=0):
    """Why no new mission may start, or "". `since`: the tick from which the standing approval counts; ships started before it were answered for then."""
    lost = [e["name"] for e in ledger.get("expeditions") or [] if e.get("worn") and e.get("since", since) >= since]
    open_ = [n for n in lost if n not in covered()] if lost else []
    return f"{', '.join(open_)} lost; the operator has not said yes to more ships" if open_ else ""
