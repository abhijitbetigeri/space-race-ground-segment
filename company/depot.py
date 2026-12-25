"""Fuel handling at a busy depot, on top of the forecast in fuel.py.

Stations at the depot burn whatever propellant is stored there to dodge debris, about 0.43 t per tick: hydrogen
first, then oxygen. A fresh ship's own tanks keep nearly everything. So nothing is stored: the ship goes up first,
each tanker brings a mix that can go aboard at once, and the ship leaves at the next cheap window.
The server refuses a load that leaves the tanks far from 85.7% oxygen, so the two go aboard as a pair.
"""
import math
from dataclasses import replace

from rules import bridge

from . import astro, designs as D, fuel, routes

MIN_LOAD = 0.2              # tonnes: not worth an order below this
KEEP = 0.95                 # share of the depot's hydrogen that is surely still there when the order runs
LOX_MARGIN = 1.03
LH2_MARGIN = 1.15
SPARE = 3.0                 # tonnes of each on top: the lift is paid for either way, a second tanker costs $0.6M
EARLY, LAST = 150, 28       # ticks: the first tankers may come early, the last one makes up for the hydrogen lost since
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


def payload(spec):
    """Tonnes a ship takes along: its machines and its cargo."""
    kits = spec["kits"] if "kits" in spec else [spec["kit"]]
    return sum(D.STATIONS[k]["mass"] for k in kits) + sum((spec.get("cargo") or {}).values())


def lacking(spec, stock):
    """Tonnes of the ship's own cargo that the depot does not have yet, with what must stay there."""
    keep = spec.get("keep") or {}
    out = {c: fuel.floor_kg(q + keep.get(c, 0.0) - stock(c)) for c, q in (spec.get("cargo") or {}).items()}
    return {c: q for c, q in out.items() if q > 0.05}


def trips(short, lack):
    fluids = sum(q * (LH2_MARGIN if c == "lh2" else LOX_MARGIN) + SPARE for c, q in short.items())
    return math.ceil((fluids + sum(lack.values())) / fuel.TANKER_LOAD)


def tanker(short, wait, lack=None, have=None, last=True):
    """The next tanker's cargo: dry goods the ship still lacks, then the two propellants in the split that leaves
    ship and depot together in the right mix, so that all of it can be loaded on arrival."""
    lack, have = lack or {}, have or {"lox": 0.0, "lh2": 0.0}
    if lack and not short:                                      # full tanks, but the goods never came: a flight for them alone
        return {c: q for c, q in ((c, fuel.floor_kg(q)) for c, q in lack.items()) if q} if sum(lack.values()) <= fuel.TANKER_LOAD else {}
    n = trips(short, lack)
    final = last or n == 1 or sum(short.values()) + sum(lack.values()) <= fuel.TANKER_LOAD       # no other may be needed after it
    early = LAST if last or n == 1 else EARLY
    if not short or not fuel.MIN_LEAD <= wait <= fuel.MIN_LEAD + n * fuel.TANKER_LEAD + early:
        return {}
    room, cargo = fuel.TANKER_LOAD, {}
    for c, q in lack.items() if final else ():       # late, because the yard at the depot eats silicon
        q = fuel.floor_kg(min(room, q))
        if q:
            cargo[c], room = q, room - q
    most = {c: short.get(c, 0.0) * m + SPARE for c, m in (("lh2", LH2_MARGIN), ("lox", LOX_MARGIN))}
    rich = 1 - SHARE[0] - 0.003                                 # hydrogen fades while the ship waits, so as much as the mix allows
    lh2 = min(max((have["lox"] + room) * rich - have["lh2"] * (1 - rich), 0.0), most["lh2"], room)
    lox = min(room - lh2, most["lox"])
    lh2 = min(most["lh2"], room - lox)
    for c, q in (("lh2", lh2), ("lox", lox)):
        if fuel.floor_kg(q) > 0.05:
            cargo[c] = fuel.floor_kg(q)
    return cargo


AHEAD = (65, 130)           # ticks from the ship's launch to its departure: room for four tankers, not much more: a waiting ship vents 0.2 t per tick


def sent(ledger, e):
    """Tankers flown for a mission, with those that went ahead of its ship."""
    return e.get("tankers", 0) + (ledger.get("stored") or {}).get(e["name"], 0)


RIDER_LH2 = 1.08            # goes aboard within a tick or two of its arrival


DRAIN = {"lox": 0.9, "lh2": 0.9}       # surely still in the tanks when the order runs a few ticks after the report, in the right mix


def leftover(v, ledger, node, rocket):
    """The order that moves a spent stage's last propellant into a ship waiting at the same depot, or nothing."""
    for e, spec in waiting(v, ledger, node):
        ship = v.asm(e["rocket"])
        if ship is rocket:
            continue
        q = {c: fuel.floor_kg(min(float(rocket.get(f"fuel_{c}_t") or 0.0) * DRAIN[c], fuel.CAP[c] - 0.01 - float(ship.get(f"fuel_{c}_t") or 0.0))) for c in fuel.CAP}
        if spec.get("tof_hours"):                               # surplus oxygen is hauled to the asteroid, and that costs the hydrogen the landing needs
            q["lox"] = min(q["lox"], fuel.floor_kg((e.get("reserve") or {}).get("lox", 0.0)))
        q = {c: x for c, x in q.items() if x > 0.05}
        if q:
            return {"kind": "transfer_propellant", "from_assembly_id": rocket.get("assembly_id") or rocket.get("id"), "to_assembly_id": e["rocket"],
                    **{f"{c}_tonnes": x for c, x in q.items()}}
    return {}


PAUSE = 1800                # ticks at most


def waiting(v, ledger, node):
    """Missions whose ship is docked here and has not left."""
    specs = {s["name"]: s for s in v.cfg.get("expeditions") or []}
    out = []
    for e in ledger.get("expeditions") or []:
        ship = v.asm(e["rocket"])
        if e["name"] in specs and not e.get("done") and not e.get("sent") and ship is not None and ship.get("node_id") == node:
            out.append((e, specs[e["name"]]))
    return out


def yard_waits(v, ledger, node):
    """The yard would eat the silicon a docked ship is to take along, so it rests until the ship has left."""
    return any("silicon" in (spec.get("cargo") or {}) and v.tick - e["since"] < PAUSE for e, spec in waiting(v, ledger, node))


CYCLE = 82                  # ticks from one sunrise to the next on the Moon
SLIP = 5                    # ticks the forecast of the light, or the arrival, may be off


def light_at(node, ahead, dark, cycle=CYCLE):
    """(state, ticks left) of the sunlight at a site so many ticks from now, from what it publishes today."""
    flux, change = node.get("solar_flux"), node.get("ticks_to_lighting_change")
    if flux is None:
        return "unknown", 0
    if change is None:
        return ("always", 0) if flux > 0 else ("dark", 0)
    if not dark or not 0 < dark < cycle:
        return "unknown", 0
    day = cycle - dark
    phase = ((day if flux > 0 else cycle) - change + ahead) % cycle            # 0 at sunrise
    return ("lit", int(day - phase)) if phase < day else ("dark", 0)


def lands_in_light(v, spec, tick, tof):
    """Would a ship that leaves at `tick` come down in daylight, with enough of it left to start the mine?"""
    need = (spec.get("mine") or {}).get("arrival_light_ticks")
    if not need:
        return True
    ahead = tick + math.ceil(tof / astro.TICK_H - 1e-9) - v.tick
    state, left = light_at(v.nodes.get(spec["dest"]) or {}, ahead - SLIP, spec["mine"].get("dark_ticks"))
    return bridge.light_decision(state=state, ticks_left=left, need_ticks=need + SLIP)["allow"]


def window_near(v, spec, tofs):
    """A cheap enough departure at the right distance, or None."""
    if routes.solar(spec):
        return routes.near(v, spec, payload(spec), AHEAD)
    cat = {"nodes": list(v.nodes.values())}
    for tick in range(v.tick + AHEAD[0], v.tick + AHEAD[1]):
        for tof in tofs:
            try:
                dv = astro.transfer(cat, spec["from"], spec.get("orbit", spec["dest"]), tick, float(tof)).dv_total
            except (astro.LambertError, ValueError, ZeroDivisionError):
                continue
            if dv <= spec["max_dv_km_s"] and lands_in_light(v, spec, tick, tof):
                return round(dv, 3), tick, tof
    return None
