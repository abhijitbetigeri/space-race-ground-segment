"""Fuel handling at a busy depot, on top of the forecast in fuel.py.

Stations at the depot burn its hydrogen to dodge debris: 43 t went in 100 ticks. A ship's own tank keeps
nearly all of it. So whatever a tanker brings goes aboard at once, and hydrogen comes first: oxygen keeps.
The server refuses a load that leaves the tanks far from 85.7% oxygen, so the two go aboard as a pair.
"""
import math
from dataclasses import replace

from . import astro, designs as D, fuel

MIN_LOAD = 0.2              # tonnes: not worth an order below this
KEEP = 0.95                 # share of the depot's hydrogen that is surely still there when the order runs
LOX_MARGIN = 1.03
LH2_MARGIN = 1.15
SPARE = 3.0                 # tonnes of each on top: the lift is paid for either way, a second tanker costs $0.6M
EARLY = 14                  # ticks of slack for a launch that has to be repeated
SHARE = (D.HYDROLOX["lox"] - 0.01, D.HYDROLOX["lox"] + 0.01)        # of oxygen aboard after a load; the server's own limits are not known


def eager(plan, aboard, stock):
    """Turn "wait" and "supply" into a load of what is already there, never beyond a tank or out of mix."""
    if plan.state not in ("wait", "supply", "load"):
        return plan
    goal = {"lox": min(plan.target["lox"] * LOX_MARGIN, fuel.CAP["lox"] - fuel.KG), "lh2": fuel.CAP["lh2"] - fuel.KG}
    there = {"lox": stock["lox"], "lh2": stock["lh2"] * KEEP}
    full = {c: max(aboard[c], min(goal[c], aboard[c] + there[c])) for c in goal}
    lox = max(aboard["lox"], min(full["lox"], full["lh2"] * SHARE[1] / (1 - SHARE[1])))
    lh2 = max(aboard["lh2"], min(full["lh2"], lox * (1 - SHARE[0]) / SHARE[0]))
    load = {c: fuel.floor_kg(q - aboard[c]) for c, q in (("lox", lox), ("lh2", lh2))}
    load = {c: q for c, q in load.items() if q >= MIN_LOAD}
    after = {c: aboard[c] + load.get(c, 0.0) for c in goal}
    if load and SHARE[0] - 1e-3 <= after["lox"] / sum(after.values()) <= SHARE[1] + 1e-3:
        return replace(plan, state="load", load=load)
    return plan if plan.state != "load" else replace(plan, state="wait", load={})


def lacking(spec, stock):
    """Tonnes of the ship's own cargo that the depot does not have yet, with what must stay there."""
    keep = spec.get("keep") or {}
    out = {c: fuel.floor_kg(q + keep.get(c, 0.0) - stock(c)) for c, q in (spec.get("cargo") or {}).items()}
    return {c: q for c, q in out.items() if q > 0.05}


def trips(short, lack):
    fluids = sum(q * (LH2_MARGIN if c == "lh2" else LOX_MARGIN) + SPARE for c, q in short.items())
    return math.ceil((fluids + sum(lack.values())) / fuel.TANKER_LOAD)


def tanker(short, wait, lack=None):
    """The cargo of the next tanker, when it is time for one. Oxygen keeps, so it goes first when more than one
    must fly; the last one brings the hydrogen, and dry goods fill the room. Too early only means more leaks."""
    lack = lack or {}
    n = trips(short, lack)
    if not short or not fuel.MIN_LEAD <= wait <= fuel.MIN_LEAD + n * fuel.TANKER_LEAD + EARLY:
        return {}
    first = n > 1 and short.get("lox", 0) > MIN_LOAD
    room, cargo = fuel.TANKER_LOAD, {}
    for c, margin in ((("lox", LOX_MARGIN),) if first else (("lh2", LH2_MARGIN), ("lox", LOX_MARGIN))):
        q = fuel.floor_kg(min(room, math.ceil((short.get(c, 0) * margin + SPARE) * 1000) / 1000))
        if q:
            cargo[c], room = q, room - q
    for c, q in lack.items():
        q = fuel.floor_kg(min(room, q))
        if q:
            cargo[c], room = q, room - q
    return cargo


# ---- before the ship: a hull that waits in low orbit wears out and leaks, so everything else is ready first
AHEAD = (35, 55)            # ticks from the ship's launch to its departure: one tanker and a scrub or two
ARRIVES = 30.0              # tonnes of oxygen a fresh ship has left when it docks (36 t with a full load)
STORE = 1.04
SLACK = 8.0                 # tonnes that may be missing at launch: the hydrogen tanker brings about that much oxygen too


def store(spec, payload, there):
    """Tonnes of oxygen the next tanker should put into the depot before the ship is launched."""
    need = fuel.departure_fuel(payload, spec.get("land"), spec["max_dv_km_s"]) * D.HYDROLOX["lox"] * STORE - ARRIVES
    short = need - there
    return fuel.floor_kg(min(fuel.TANKER_LOAD, max(short, 10.0))) if short > SLACK else 0.0


def window_near(v, spec, tofs):
    """A cheap enough departure at the right distance, or None."""
    cat = {"nodes": list(v.nodes.values())}
    for tick in range(v.tick + AHEAD[0], v.tick + AHEAD[1]):
        for tof in tofs:
            try:
                dv = astro.transfer(cat, spec["from"], spec.get("orbit", spec["dest"]), tick, float(tof)).dv_total
            except (astro.LambertError, ValueError, ZeroDivisionError):
                continue
            if dv <= spec["max_dv_km_s"]:
                return round(dv, 3), tick, tof
    return None
