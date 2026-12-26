"""Flights around the Sun: long, slow to compute, and the same however often one looks. So the table is kept.

The delta-v is the published Lambert transfer (astro). The server quoted one such flight in a refusal at tick 141507
(experiment.ChargeProbe): 0.998 of that delta-v, and a flat 0.5 t for the landing. The fuel keeps a small margin on the first, and
a landing reserve of our own that is far larger than the second, because hydrogen boils off for months on the way.
Nothing here is used by a mission without `tof_hours`.
"""
from __future__ import annotations

import math

from . import astro, designs as D, fuel

STEP = 10                   # ticks between the departures looked at; the cheapest one changes by less than 1% in that time
LOOK_TICKS = 1500
DV_MOST = 7.5               # km/s; an empty ship on full tanks could pay more, one with a mine aboard cannot
MARGIN = 1.03
RESERVE = 0.3               # tonnes kept for the landing, per tonne that lands
ROOM = 0.9                  # of the tanks a plan may fill: hydrogen boils off while the ship waits, and a flight that needed 99% was missed
CARRIED = 1.03              # tonnes flown up per tonne that is aboard at the departure (depot.LOX_MARGIN)
LOSS = 0.0040               # of the hydrogen, per tick: the worst seen on a ship of ours (0.0022 is published)
BURN_T = 1.9                # what descent_micro_v2 burns at most from 100 km up in our simulator (tools/descent.py). The server's stand
                            # starts it at 0.35 km, where it took 0.1 t: this holds even if a real flight starts at the greater height
WEIGHED_T, CHARGED, LOSS_SEEN = fuel.CHEMICAL.weighed, 1.013, 0.0057      # the stage and the delta-v as charged (5,875 m/s for 5,80 planned), the worst loss of hydrogen per tick in flight

NAMES = {"lh2": "hydrogen", "lch4": "methane"}
_TABLE = {}                 # {route: {departure tick: [(dv, hours), ...]}}


def solar(spec):
    return bool(spec.get("tof_hours"))


def terms(spec):
    """How the fuel of a mission is planned, for fuel.plan: nothing special for the Moon."""
    if not solar(spec):
        return {}
    out = {"share": spec.get("landing_share", RESERVE), "margin": spec.get("route_margin", MARGIN)}
    return dict(out, ship=fuel.ship_of(spec)) if spec.get("ship") else out


def arrival(tick, hours):
    return tick + math.ceil(hours / astro.TICK_H - 1e-9)


def table(known, origin, dest, ticks, hours, most=DV_MOST):
    """[(dv, departure, hours)] for these departures, below `most`. Each departure is computed once in the life of the service."""
    if origin not in known or dest not in known:
        return []
    key = (origin, dest, most, tuple(hours), *(tuple(sorted((k, x) for k, x in known[n]["orbital_elements"].items() if x is not None)) for n in (origin, dest)))
    kept = _TABLE.setdefault(key, {})
    route = None
    for t in ticks:
        if t not in kept:
            route = route or astro._Route({"nodes": [known[origin], known[dest]]}, origin, dest)
            dep, row = route.a.state(t * astro.TICK_H), []
            for h in hours:
                try:
                    dv = route.cost(t, float(h), dep)
                except (ValueError, ZeroDivisionError):
                    continue
                if 0 < dv <= most:
                    row.append((dv, h))
            kept[t] = row
    for t in [t for t in kept if ticks and t < ticks[0] - 100]:
        del kept[t]
    return [(dv, t, h) for t in ticks for dv, h in kept[t]]


def flights(known, spec, origin, first, last):
    """Every flight of a mission that leaves between two ticks."""
    lo, hi, step = spec["tof_hours"]
    start = -(-first // STEP) * STEP
    return table(known, origin, spec["dest"], range(start, last, STEP), range(int(lo), int(hi) + 1, int(step)), fuel.ship_of(spec).dv_most)


def worst(spec):
    """Of its fuel, per tick on the way, as the landing reserve counts it."""
    ship = fuel.ship_of(spec)
    return LOSS if ship.burns == "lh2" else ship.fade


def burn_left(spec, payload, hours, loss=None):
    """Tonnes the landing reserve still burns after the coast. Its hydrogen boils off for months, and oxygen alone does not burn."""
    loss = worst(spec) if loss is None else loss
    return terms(spec)["share"] * (fuel.ship_of(spec).dry + payload) * math.exp(-loss * arrival(0, hours))


def hydrogen_at_landing(spec, payload, dv, hours, lox, lh2):
    """Tonnes of hydrogen, or of the fuel the ship burns instead, left when a ship with this in its tanks arrives; None for a mission this says nothing about. As the server
    charged for its departures: the whole mass that leaves pays, surplus oxygen included, for a stage of 27.35 t. The plan above counts
    neither, which is how a ship that was "ready" arrived dry."""
    if not (solar(spec) and spec.get("land")):
        return None
    ship = fuel.ship_of(spec)
    cruise = (ship.weighed + payload + lox + lh2) * -math.expm1(-dv * CHARGED / ship.ve)
    return (lh2 - dict(ship.mix)[ship.burns] * cruise) * math.exp(-ship.fade * arrival(0, hours))


def usable_at_landing(spec, payload, dv, hours, lox, thin):
    """Tonnes a ship that burns something else than hydrogen can still burn when it arrives: the propellant that runs out first decides.
    Everything aboard is charged for, and both are taken to fade at the rate its fuel is planned with."""
    ship = fuel.ship_of(spec)
    cruise = (ship.weighed + payload + lox + thin) * -math.expm1(-dv * CHARGED / ship.ve)
    if ship.engine:                                             # its oxygen was seen to keep: only the fuel fades, and more of that is aboard
        mix = dict(ship.engine)
        return min((lox - mix["lox"] * cruise) / mix["lox"], (thin - mix[ship.burns] * cruise) * math.exp(-ship.fade * arrival(0, hours)) / mix[ship.burns])
    mix = dict(ship.mix)
    return min(lox / mix["lox"], thin / mix[ship.burns]) * math.exp(-ship.fade * arrival(0, hours)) - cruise * math.exp(-ship.fade * arrival(0, hours))


def least_lh2(spec):
    """Tonnes of hydrogen a mission must land with. On unless a mission says otherwise in the open: only the four that flew before the rule do."""
    return spec.get("least_lh2_t", 1.0) if solar(spec) and spec.get("land") else 0.0


def refused(spec, payload, dv, hours, ship):
    """Why a ship with these tanks must not leave, or "". A tank that was not read refuses: counted as empty, oxygen would look like less to haul."""
    need = least_lh2(spec)
    if not need:
        return ""
    lox, lh2 = (ship.get(f"fuel_{c}_t") if c in fuel.ship_of(spec).cap else 0.0 for c in ("lox", fuel.ship_of(spec).burns))       # a tank it does not have is empty
    if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in (lox, lh2)):
        return "its tanks could not be read"
    ship = fuel.ship_of(spec)
    if ship.burns != "lh2":                                     # an oxygen tank that runs dry first stops the engine just as well
        left, need = usable_at_landing(spec, payload, dv, hours, lox, lh2), need / ship.thin
        return "" if left >= need - 1e-9 else f"only {left:.2f} t of oxygen and {NAMES[ship.burns]} could still burn at the landing, {need:.2f} are needed"
    left = hydrogen_at_landing(spec, payload, dv, hours, lox, lh2)
    return "" if left >= need else f"only {left:.2f} t of {NAMES[fuel.ship_of(spec).burns]} would be left at the landing, {need} are needed"


def docked(ship):
    """The loss of its fuel per tick while it waits: as measured where it was, otherwise as on the way."""
    return ship.fade if ship.burns == "lh2" else ship.boil


def from_tanks(known, spec, origin, payload, aboard, tick, first, last):
    """(dv, departure, hours) of the flight for what is really in the tanks, or None if none of them ends well. Of the departures that leave
    at least half of the surplus the best one leaves, the earliest: what goes wrong then still has the later ones."""
    ship, best = fuel.ship_of(spec), {}
    for dv, t, h in flights(known, spec, origin, first, last):
        q = {c: x * (math.exp(-docked(ship) * max(0, t - tick)) if c == ship.burns else 1.0) for c, x in aboard.items()}
        if dv <= spec.get("max_dv_km_s", ship.dv_most) and lands(spec, payload, h) and not refused(spec, payload, dv, h, {f"fuel_{c}_t": x for c, x in q.items()}):
            left = usable_at_landing(spec, payload, dv, h, q["lox"], q[ship.burns])
            best[t] = max(best.get(t, (-1.0,)), (left, dv, h))
    if not best:
        return None
    need = least_lh2(spec) / ship.thin
    enough = (need + max(x[0] for x in best.values())) / 2
    t = min(t for t, x in best.items() if x[0] >= enough)
    return best[t][1], t, best[t][2]


def keeps(spec, payload, dv, hours):
    """Would the fuel this flight is planned with satisfy `refused`? Otherwise the ship waits for one window after another that is then dropped."""
    q = fuel.departure_fuel(payload, spec.get("land"), dv, **terms(spec))
    return not refused(spec, payload, dv, hours, {f"fuel_{c}_t": q * share for c, share in fuel.ship_of(spec).mix})


def lands(spec, payload, hours):
    """Is there enough left to stop? `landing_burn_t` 0 switches this off, once a tank has been seen to stay cold on the way."""
    return not spec.get("land") or burn_left(spec, payload, hours) >= spec.get("landing_burn_t", BURN_T)


def least(spec, payload, hours):
    """The terms for the moment of departure: what the landing needs after the worst loss on the way, instead of the reserve that was
    aimed at. A ship that has this leaves; one that waits for its last tonnes misses the window and loses more."""
    share = spec.get("landing_burn_t", BURN_T) * math.exp(worst(spec) * arrival(0, hours)) / (fuel.ship_of(spec).dry + payload)
    return dict(terms(spec), share=min(terms(spec)["share"], share))


def fits(spec, payload, dv):
    """Could full tanks pay for it, with the margin and the landing reserve? What boils off before departure comes on top."""
    need, ship = fuel.departure_fuel(payload, spec.get("land"), dv, **terms(spec)), fuel.ship_of(spec)
    if spec.get("spare_tankers") and need * CARRIED > (spec["max_tankers"] - spec["spare_tankers"]) * fuel.TANKER_LOAD:
        return False                    # so many tankers stay spare: methane-18 chose a flight for 364 t, and seven tankers bring 350 t when stations use some of it
    return need <= (ship.room if ship.engine else ROOM) * ship.tank and dv <= spec.get("max_dv_km_s", ship.dv_most)


def hop(route):
    """(dv, hours) of the slow flight, if the server charges flights around the Sun by the rule it has for the Moon (astro._Hop)."""
    ends = []
    for end in (route.a, route.b):
        x, u = end.state(0.0)
        h = astro._cross(x, u)
        ends.append((-route.mu / (astro._norm(u) ** 2 - 2 * route.mu / astro._norm(x)), [q / astro._norm(h) for q in h]))
    (r1, n1), (r2, n2) = ends
    lo, hi, am = min(r1, r2), max(r1, r2), (r1 + r2) / 2
    inner = math.sqrt(route.mu * (2 / lo - 1 / am)) - math.sqrt(route.mu / lo)
    va, vc = math.sqrt(route.mu * (2 / hi - 1 / am)), math.sqrt(route.mu / hi)
    outer = math.sqrt(va * va + vc * vc - 2 * va * vc * astro._dot(n1, n2))
    climb = sum((math.sqrt(2) - 1) * math.sqrt(m / q) for end in (route.a, route.b) for m, q in end.wells)
    return inner + outer + climb, math.pi * math.sqrt(am ** 3 / route.mu) / 3600


EMPTY_T, SURE = 27.0, 1.3   # an empty stage weighs 27.4 t on the receipts; ask only for what even that could not do with 1.3 tanks


def impossible(known, origin, dest, tick):
    """(hours, least dv) of the longest flight that no ship of ours can make under either charging rule, or None."""
    route, best = astro._Route({"nodes": [known[origin], known[dest]]}, origin, dest), None
    base, slow = hop(route)
    for h in range(240, 11_001, 40):
        # the order may run a tick or two later than asked: the cheapest of these counts
        dv = min([route.cost(t, float(h)) for t in range(tick, tick + 6)] + [base * (1 + astro.FAST_PENALTY * max(0.0, slow / h - 1))])
        if math.isfinite(dv) and EMPTY_T * math.expm1(dv / D.STAGE_VE) > SURE * fuel.TANK:
            best = h, dv
    return best


def near(v, spec, payload, ahead):
    """The flight that arrives first among those leaving at the right distance, or None: then the ship is not bought yet."""
    first = max(v.tick + ahead[0], spec.get("not_before_tick", 0))
    ok = [(arrival(t, h), dv, t, h) for dv, t, h in flights(v.nodes, spec, spec["from"], first, v.tick + ahead[1]) if lands(spec, payload, h) and fits(spec, payload, dv) and keeps(spec, payload, dv, h)]
    if not ok:
        return None
    _, dv, t, h = min(ok)
    return round(dv, 3), t, h
