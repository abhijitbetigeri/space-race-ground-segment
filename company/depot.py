"""Fuel handling at a busy depot, on top of the forecast in fuel.py.

Stations at the depot burn its hydrogen to dodge debris: 43 t went in 100 ticks. A ship's own tank keeps
nearly all of it. So whatever a tanker brings goes aboard at once, and a tanker carries a margin for the loss.
"""
from dataclasses import replace

from . import fuel

MIN_LOAD = 0.2              # tonnes: not worth an order below this
KEEP = 0.95                 # share of the depot's hydrogen that is surely still there when the order runs
LOX_MARGIN = 1.03
LH2_MARGIN = 1.35


def eager(plan, aboard, stock):
    """Turn "wait" and "supply" into a load of what is already there, never beyond a tank."""
    if plan.state not in ("wait", "supply", "load"):
        return plan
    goal = {"lox": min(plan.target["lox"] * LOX_MARGIN, fuel.CAP["lox"] - fuel.KG), "lh2": fuel.CAP["lh2"] - fuel.KG}
    there = {"lox": stock["lox"], "lh2": stock["lh2"] * KEEP}
    load = {c: fuel.floor_kg(min(there[c], goal[c] - aboard[c])) for c in goal if plan.reserve.get(c)}
    load = {c: q for c, q in load.items() if q >= MIN_LOAD}
    if load:
        return replace(plan, state="load", load=load)
    return plan if plan.state != "load" else replace(plan, state="wait", load={})


def tanker(short, wait):
    """The tanker's cargo: what fuel.py asks for, with the hydrogen margin as far as there is room."""
    cargo = fuel.tanker(short, wait)
    if cargo and short.get("lh2"):
        room = fuel.TANKER_LOAD - sum(cargo.values())
        extra = max(0.0, min(room, short["lh2"] * LH2_MARGIN - cargo.get("lh2", 0.0)))
        cargo["lh2"] = fuel.floor_kg(cargo.get("lh2", 0.0) + extra)
        if not cargo["lh2"]:
            del cargo["lh2"]
    return cargo
