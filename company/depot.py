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

TRANSFER = 14               # ticks at the least from the order of a tanker to its cargo in the depot
MIN_FILL = 10.0             # tonnes: what a ship that may leave already lacks of its `fill_t` must be worth a flight
MIN_FINE = 4.0              # tonnes of it that must be the fuel that runs out first
MIN_TANKER = 5.0            # tonnes a ship that can already leave must lack before another lift is bought for it: 0.1 t cost $0.8M on 24 December
MIN_LOAD = 0.2              # tonnes: not worth an order below this
KEEP = 0.95                 # share of the depot's hydrogen that is surely still there when the order runs
LOX_MARGIN = 1.03
LH2_MARGIN = 1.15
SPARE = 3.0                 # tonnes of each on top: the lift is paid for either way, a second tanker costs $0.6M
EARLY, LAST = 150, 14       # ticks: the first tankers may come early, the last one makes up for the hydrogen lost since
SHARE = (D.HYDROLOX["lox"] - 0.01, D.HYDROLOX["lox"] + 0.01)        # of oxygen aboard after a load; the server's own limits are not known


def eager(plan, aboard, stock, ship=fuel.CHEMICAL):
    """Turn "wait" and "supply" into a load of what is already there, never beyond a tank or out of mix."""
    if plan.state not in ("wait", "supply", "load"):
        return plan
    if "lox" not in ship.cap:                                   # one propellant: no mix to keep, and no more than the plan wants
        q = fuel.floor_kg(min(plan.target["lh2"] * LOX_MARGIN, ship.cap["lh2"] - fuel.KG, aboard["lh2"] + stock["lh2"] * KEEP) - aboard["lh2"])
        return replace(plan, state="load", load={"lh2": q}) if q >= MIN_LOAD else plan if plan.state != "load" else replace(plan, state="wait", load={})
    if ship is not fuel.CHEMICAL:
        return _pair(plan, aboard, stock, ship)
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


OVER, RICH = 0.001, 0.003    # of another ship's mix: the oxygen a load may leave in excess, and the fuel a tanker brings in excess of what both should hold


def _pair(plan, aboard, stock, ship):
    """Both propellants of another ship, up to a little over the plan. Oxygen in excess is hauled for nothing and the fuel runs out first, so
    its share may be a hundredth too small but hardly too large."""
    o, q = "lox", ship.burns
    s = dict(ship.mix)[o]
    full = {c: max(aboard[c], min(plan.target[c] * LOX_MARGIN, ship.cap[c] - fuel.KG, aboard[c] + stock[c] * KEEP)) for c in (o, q)}
    lox = max(aboard[o], min(full[o], full[q] * (s + OVER) / (1 - OVER - s)))
    fine = max(aboard[q], min(full[q], lox * (1.01 - s) / (s - 0.01)))
    load = {c: x for c, x in ((o, fuel.floor_kg(lox - aboard[o])), (q, fuel.floor_kg(fine - aboard[q]))) if x >= MIN_LOAD}
    after = {c: aboard[c] + load.get(c, 0.0) for c in (o, q)}
    if load and abs(after[o] / sum(after.values()) - s) <= 0.011:
        return replace(plan, state="load", load=load)
    return plan if plan.state != "load" else replace(plan, state="wait", load={})


def last_drop(aboard, stock, ship):
    """Tonnes of hydrogen that still go into a ship about to leave, within its tank and its mix."""
    most = ship.cap["lh2"] - fuel.KG
    if "lox" in ship.cap:
        most = min(most, aboard["lox"] * (1 - SHARE[0]) / SHARE[0])
    q = fuel.floor_kg(min(most - aboard["lh2"], stock["lh2"] * KEEP))
    return q if q >= MIN_LOAD else 0.0


def _haul(short, wait, lack, have, last, ship, took, by=0):
    """The next tanker for a ship whose propellants keep: it may come at any time. What it brings leaves ship and depot in the right mix."""
    if not short or wait < fuel.MIN_LEAD + TRANSFER:
        return {}
    room, cargo, o, q = fuel.TANKER_LOAD, {}, "lox", ship.burns
    for c, t in lack.items() if last or trips(short, lack) == 1 else ():
        t = fuel.floor_kg(min(room, t))
        if t:
            cargo[c], room = t, room - t
    most = {c: short[c] * LOX_MARGIN + SPARE if c in short else 0.0 for c in (o, q)}
    s = dict(ship.mix)[o] - RICH
    fine = min(max((have.get(o, 0.0) + room) * (1 - s) - have.get(q, 0.0) * s, 0.0), most[q], room)
    lox = min(room - fine, most[o])
    fine = min(most[q], room - lox)
    if fine + lox < 0.9 * room and wait - by > lead(2, took) + LAST:       # a part load can wait for what else will be missing: one flight, not three
        return {}
    return dict(cargo, **{c: fuel.floor_kg(t) for c, t in ((q, fine), (o, lox)) if fuel.floor_kg(t) > 0.05})


def payload(spec):
    """Tonnes a ship takes along: its machines and its cargo."""
    kits = spec["kits"] if "kits" in spec else [spec["kit"]]
    return sum(D.STATIONS[k]["mass"] for k in kits) + sum((spec.get("cargo") or {}).values())


def lacking(spec, stock):
    """Tonnes of the ship's own cargo that the depot does not have yet, with what must stay there."""
    keep = spec.get("keep") or {}
    out = {c: fuel.floor_kg(q + keep.get(c, 0.0) - stock(c)) for c, q in (spec.get("cargo") or {}).items()}
    return {c: q for c, q in out.items() if q > 0.05}


def materials(v, spec):
    """Tonnes still to be brought up before the yard can build this mission's own ship; nothing once it stands there."""
    ship = spec.get("vessel")
    if not ship or v.asm(ship["label"]) is not None:
        return {}
    out = {c: fuel.ceil_kg(q - v.stock(spec["from"], c)) for c, q in ship["materials"].items()}
    return {c: q for c, q in out.items() if q > 0.0}


DELIVER, APART = (28, 64), 10   # ticks from the approval of a tanker until its load is aboard: 27 at the best on 24 December, 40 to 64 with rounds
                            # of 8 ticks; and between two that are prepared side by side


def took(ledger):
    """Ticks to count on for a tanker: the longest of our last three, because the rounds of the service, not the rockets, set it."""
    return min(DELIVER[1], max([DELIVER[0]] + (ledger.get("tanker_ticks") or [])[-3:]))


CLOSE, PROVED = 3, 8        # ticks between two that one order each makes ready (26 went in 29 ticks in tests/test_lift_rate.py), once so many of them have left


def apart(ledger, ship):
    """Ticks to count on between two tankers. The lifts of a ship that burns hydrogen keep their old pace, see FlightPlanner._for_hydrogen."""
    return CLOSE if ship.burns != "lh2" and (ledger.get("lift:fast") or 0) >= PROVED and not ledger.get("lift:apart") else APART


def lead(n, took=DELIVER[0], apart=APART):
    """Ticks before a departure by which the first of n tankers must be approved."""
    return fuel.MIN_LEAD + took + (n - 1) * apart if n else fuel.MIN_LEAD


def calendar(v, ledger, spec):
    """Why the tankers of a mission with a "calendar" would not all be up in time, or "": those of every ship that has not left, of the missions
    it names under "coming" that are not bought yet, and its own, one every `apart` ticks
    (28: one lift at a time, as on 24 December, so that lifts side by side are a gain and not a need). Asked before its ship is bought."""
    plan = spec.get("calendar")
    if not plan:
        return ""
    load, specs, n = payload(spec), {s["name"]: s for s in v.cfg.get("expeditions") or []}, 0
    known = {e["name"]: e for e in ledger.get("expeditions") or []}
    for name, e in known.items():
        if name == spec["name"] or e.get("sent") or e.get("done") or e.get("lost") or name not in specs:
            continue
        left = max(0, specs[name].get("max_tankers", 0) - e.get("tankers", 0))
        n += left if not e.get("window") else min(left, trips(e.get("short") or {}, {}))
    n += sum(q for name, q in (plan.get("coming") or {}).items() if name not in known)
    first, last, best = max(v.tick + 4, spec.get("not_before_tick", 0)), v.tick + spec.get("ahead_ticks", AHEAD)[1], None
    for dv, t, h in routes.flights(v.nodes, spec, spec["from"], first, last):
        if dv > spec.get("max_dv_km_s", 100.0) or not (routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)):
            continue
        own = 1 + math.ceil(fuel.departure_fuel(load, True, dv, **routes.terms(spec)) * LOX_MARGIN / fuel.TANKER_LOAD)      # one for what boils off
        slack = t - v.tick - (fuel.MIN_LEAD + took(ledger) + (n + own - 1) * plan["apart"])
        best = max(best, (slack, own)) if best else (slack, own)
    if best is None:
        return "no flight in reach"
    return "" if best[0] >= 0 else f"{n + best[1]} tankers are needed before it leaves, {-best[0]} ticks more than there are"


def _docked(v, f):
    """Up since this look, and not noted yet: its load is in the stock already."""
    ship = v.asm(f["rocket"])
    return "in" not in f and ship is not None and not ship.get("in_transit") and ship.get("node_id") == f["dest"]


def coming(ledger, e, v=None):
    """Tonnes on their way to a mission: bought or in flight, and not yet seen in orbit. With `v` a tanker that this look shows at the depot is not counted: seven that
    docked at once were counted twice for a round, nothing seemed to be missing, and the next tanker brought the wrong mix."""
    out = {}
    first = ledger.get("flight")
    for f in ([first] if first else []) + (ledger.get("lifts") or []):
        if (f.get("feeds") or {}).get("id") == e["id"] and "in" not in f and not (v and _docked(v, f)):
            for c, q in f["feeds"]["cargo"].items():
                out[c] = out.get(c, 0.0) + q
    return out


def _loads(f):
    """[(whose, propellant)] of a flight to the depot: what it brings for a ship, and what a supply flight brings for the stations (None)."""
    feeds = f.get("feeds") or {}
    ship = {c: q for c, q in (feeds.get("cargo") or {}).items() if c in fuel.FUELS and q > 0.05}
    rest = {c: q for c, q in ((c, f["cargo"].get(c, 0.0) - ship.get(c, 0.0)) for c in ("lh2", "lox")) if q > 0.05} if f.get("supply") else {}
    return [(who, q) for who, q in ((feeds.get("id"), ship), (None, rest)) if q]


def arrived(v, ledger, f):
    """A tanker or a supply flight is up: note whose propellant it brought. Ships that have left are dropped from the record."""
    gone = {e["id"] for e in ledger.get("expeditions") or [] if e.get("sent") or e.get("done")}
    rows = [r for r in ledger.get("fuel_in") or [] if r["for"] is None or r["for"] not in gone]
    old = [r for r in rows if r["for"] is None][:-7]
    new = [{"flight": f["name"], "node": f["dest"], "tick": v.tick, "for": who, "cargo": q} for who, q in _loads(f)]
    if new:
        ledger.set("fuel_in", [r for r in rows if r not in old] + new)


BURNS = ("lch4", "lh2", "lox")     # what the stations take first. On 25 December methane alone went, 0.38 t a tick at leo_freeflyer, while 143 t of oxygen lay beside it


def _burnt(rows, burn, now):
    """What is left of loads [(tick, whose, {commodity: tonnes})] after the stations took `burn` tonnes a tick: methane first, whoever brought it,
    then hydrogen and oxygen, of those the stations' own first. Ships lose in proportion to what each still has there."""
    left, last = {}, None
    for tick, who, cargo in sorted(rows, key=lambda r: r[0]) + [(now, None, {})]:
        gone = burn * max(0, tick - (tick if last is None else last))
        for c in BURNS:
            for group in ([None], [w for w in left if w is not None]):
                there = sum(left.get(w, {}).get(c, 0.0) for w in group)
                q = min(gone, there)
                for w in group if q > 0 else ():
                    left[w][c] = left[w].get(c, 0.0) * (1 - q / there)
                gone -= q
        mine = left.setdefault(who, {})
        for c, q in cargo.items():
            mine[c] = mine.get(c, 0.0) + q
        last = tick
    return left


def claims(v, ledger, node):
    """{whose: tonnes} of the propellant in the depot that was brought for somebody and is not used yet: None for the stations, otherwise the ship.
    All of it shrinks as the stations burn it (_burnt); a ship's until it is aboard, or until the ship has what its plan needs.
    On 24 December the 54 t of f1232 were taken for methane-18's own: nothing seemed to be missing, so its last tanker brought no propellant.
    On 25 December methane-78, which had missed its flight 2,500 ticks before, still claimed 94 t of methane long since burnt: methane-84 was
    given a fifth to a half of what its own tankers brought, 40 t burnt meanwhile, and it left with 13 tankers and too little."""
    rows = [r for r in ledger.get("fuel_in") or [] if r["node"] == node]
    first = ledger.get("flight")
    for f in ([first] if first else []) + (ledger.get("lifts") or []):
        if f["dest"] == node and _docked(v, f):
            rows += [{"tick": v.tick, "for": who, "cargo": q} for who, q in _loads(f)]
    ahead = [(e, {}) for e in ledger.get("expeditions") or [] if e.get("storing") == node and not e.get("done") and not e.get("sent") and v.asm(e["rocket"]) is None]      # their ships are built later
    ships = [(e, v.asm(e["rocket"])) for e, _ in waiting(v, ledger, node)] + ahead
    lie = [(r["tick"], None, r["cargo"]) for r in rows if r["for"] is None]
    for e, ship in ships:                                       # what is aboard came with its first tankers
        aboard = {c: float(ship.get(f"fuel_{c}_t") or 0.0) for c in fuel.FUELS}
        for r in sorted((r for r in rows if r["for"] == e["id"]), key=lambda r: r["tick"]):
            rest = {}
            for c, q in r["cargo"].items():
                used = min(q, aboard.get(c, 0.0))
                rest[c] = q - used
                aboard[c] = aboard.get(c, 0.0) - used
            lie.append((r["tick"], e["id"], rest))
    left = _burnt(lie, v.cfg.get("propellant_per_station_tick", 0.0) * len(v.at(node)), v.tick)
    out = {None: {c: fuel.ceil_kg(q) if q > 1e-6 else 0.0 for c, q in {"lh2": 0.0, "lox": 0.0, **left.get(None, {})}.items()}}
    for e, _ in ships:
        mine = left.get(e["id"], {})
        if e.get("window"):                                     # with a flight chosen, what is beyond its need is free for the others
            mine = {c: min(q, (e.get("reserve") or {}).get(c, 0.0) * LOX_MARGIN) for c, q in mine.items()}
        out[e["id"]] = mine
    return out


def for_ship(v, ledger, spec, e, node):
    """(own, free) tonnes of propellant in the depot for a waiting ship: what was brought for it, and what was brought for nobody who still needs it.
    When less is there than was brought, all bear the loss. A ship that has had all its tankers may take what the stations have as well:
    nothing else can come for it, and a ship that leaves is worth more than a dodge."""
    who = claims(v, ledger, node)
    if sent(ledger, e) >= spec.get("max_tankers", math.inf) and not coming(ledger, e):
        who.pop(None)
    own, free = {}, {}
    for c in fuel.FUELS:
        there, asked = v.stock(node, c), sum(q.get(c, 0.0) for q in who.values())
        own[c] = who.get(e["id"], {}).get(c, 0.0) * min(1.0, there / asked if asked else 1.0)
        free[c] = max(0.0, there - asked)
    return own, free


def trips(short, lack):
    fluids = sum(q * (LH2_MARGIN if c == "lh2" else LOX_MARGIN) + SPARE for c, q in short.items())
    return math.ceil((fluids + sum(lack.values())) / fuel.TANKER_LOAD)


def needless(spec, e, ship, short, on_way, tick):
    """Is this shortage too small for a lift? Only when the ship lands safely with what is aboard and on its way; one that cannot leave gets any
    amount. For ships whose propellants keep: hydrogen fades while the ship waits, so its last small loads decide."""
    kind, w = fuel.ship_of(spec), e.get("window")
    if kind.burns == "lh2" or not w or not routes.least_lh2(spec) or sum(short.values()) >= MIN_TANKER:
        return False
    tanks = {}
    for c in kind.cap:
        q = ship.get(f"fuel_{c}_t")
        if type(q) not in (int, float):
            return False
        q += on_way.get(c, 0.0) * KEEP
        tanks[f"fuel_{c}_t"] = q * math.exp(-routes.docked(kind) * max(0, w[1] - tick)) if c == kind.burns else q
    return not routes.refused(spec, payload(spec), w[0], w[2], tanks)


def tanker(short, wait, lack=None, have=None, last=True, ship=fuel.CHEMICAL, took=DELIVER[0], by=0):
    """The next tanker's cargo: dry goods the ship still lacks, then the two propellants in the split that leaves
    ship and depot together in the right mix, so that all of it can be loaded on arrival. `by`: so many ticks before the departure all of it must be there."""
    lack, have = lack or {}, have or {"lox": 0.0, "lh2": 0.0}
    if lack and not short:                                      # full tanks, but the goods never came: a flight for them alone
        goods = {c: q for c, q in ((c, fuel.floor_kg(q)) for c, q in lack.items()) if q} if sum(lack.values()) <= fuel.TANKER_LOAD else {}
        room = min(fuel.TANKER_LOAD - sum(goods.values()), 0.9 * ship.tank - sum(have.get(c, 0.0) for c in ship.cap))
        if goods and ship.burns != "lh2" and room > MIN_TANKER:         # the lift is paid for: f1233 brought 0.8 t of silicon and its ship then lacked 68 t
            goods.update({c: fuel.floor_kg(room * q) for c, q in ship.mix})
        return goods
    if ship.cap.keys() - {"lox", "lh2"}:
        return _haul(short, wait, lack, have, last, ship, took, by)
    n = trips(short, lack)
    final = last or n == 1 or sum(short.values()) + sum(lack.values()) <= fuel.TANKER_LOAD       # no other may be needed after it
    early = LAST if last or n == 1 or "lox" not in ship.cap else EARLY       # a tank of hydrogen alone loses up to a tonne per tick: all of it comes late
    n = min(n, math.ceil(ship.tank / fuel.TANKER_LOAD))         # for a window years away the plan counts what would boil off until then
    if not short or not fuel.MIN_LEAD <= wait <= lead(n, took) + early:
        return {}
    room, cargo = fuel.TANKER_LOAD, {}
    for c, q in lack.items() if final else ():       # late, because the yard at the depot eats silicon
        q = fuel.floor_kg(min(room, q))
        if q:
            cargo[c], room = q, room - q
    if "lox" not in ship.cap:
        q = fuel.floor_kg(min(room, short["lh2"] * LH2_MARGIN + SPARE))
        return dict(cargo, lh2=q) if q > 0.05 else cargo
    most = {c: short.get(c, 0.0) * m + SPARE for c, m in (("lh2", LH2_MARGIN), ("lox", LOX_MARGIN))}
    rich = 1 - SHARE[0] - 0.003                                 # hydrogen fades while the ship waits, so as much as the mix allows
    lh2 = min(max((have["lox"] + room) * rich - have["lh2"] * (1 - rich), 0.0), most["lh2"], room)
    lox = min(room - lh2, most["lox"])
    lh2 = min(most["lh2"], room - lox)
    for c, q in (("lh2", lh2), ("lox", lox)):
        if fuel.floor_kg(q) > 0.05:
            cargo[c] = fuel.floor_kg(q)
    return cargo


def before(ledger, spec, step):
    """Why a mission must wait for the one it names under "after", or "": to buy, until that one has left; to leave ("land"), until it has landed.
    A mission with "beside" was allowed to go while the first of its kind is still on its way: it waits for none, but any lost ship holds it. Under "left" it may name one that must be on its way before it is bought."""
    if spec.get("taken_by"):
        return f"{spec['taken_by']} goes to its body instead"
    if spec.get("beside"):
        lost = [e["name"] for e in ledger.get("expeditions") or [] if e.get("lost") and e["name"] not in (spec["beside"].get("cleared") or ())]
        if lost:
            return f"{', '.join(lost)} was lost and the cause is not cleared"
        first = spec["beside"].get("left") if step == "leave" else None                  # the first ship of a kind that has not flown yet: the second is not bought before it is on its way
        e = next((x for x in ledger.get("expeditions") or [] if x["name"] == first), None) or {}
        return f"{first} has not left yet" if first and (e.get("worn") or not e.get("sent")) else ""
    first = spec.get("after")
    if not first:
        return ""
    e = next((x for x in ledger.get("expeditions") or [] if x["name"] == first), None) or {}
    if e.get("lost") or e.get("worn"):
        return f"{first} was lost"
    if not (e.get("down") if step == "land" else e.get("sent")):
        return f"{first} has not {'landed' if step == 'land' else 'left'} yet"
    return ""


AHEAD = (65, 130)           # ticks from the ship's launch to its departure: room for four tankers, not much more: a waiting ship vents 0.2 t per tick


def sent(ledger, e):
    """Tankers flown for a mission, with those that went ahead of its ship."""
    return e.get("tankers", 0) + (ledger.get("stored") or {}).get(e["name"], 0)


RIDER_LH2 = 1.08            # goes aboard within a tick or two of its arrival


DRAIN = {"lox": 0.9, "lh2": 0.9}       # surely still in the tanks when the order runs a few ticks after the report, in the right mix


def leftover(v, ledger, node, rocket, first=None):
    """The order that moves a spent stage's last propellant into a ship waiting at the same depot, or nothing. The ship it flew for comes first."""
    for e, spec in sorted(waiting(v, ledger, node), key=lambda x: x[0].get("id") != first):
        ship = v.asm(e["rocket"])
        if ship is rocket:
            continue
        cap = fuel.ship_of(spec).cap
        if cap.keys() - DRAIN.keys():                                          # it burns something else, and oxygen alone would spoil its mix
            continue
        q = {c: fuel.floor_kg(min(float(rocket.get(f"fuel_{c}_t") or 0.0) * DRAIN[c], cap[c] - 0.01 - float(ship.get(f"fuel_{c}_t") or 0.0))) for c in cap}
        if spec.get("tof_hours") and "lox" in q:                               # surplus oxygen is hauled to the asteroid, and that costs the hydrogen the landing needs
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


def promised(v, ledger, e, node):
    """Tonnes of cargo at the depot that ships bought before this one will take along when they leave."""
    out = {}
    for other, spec in waiting(v, ledger, node):
        if other["name"] == e["name"]:
            break
        for c, q in (spec.get("cargo") or {}).items():
            out[c] = out.get(c, 0.0) + q
    return out


SHIP_SHUT_KG = 15_000       # under a deployed yard a ship is mended faster than debris wears it; from here on it waits all the same
STAND, HURRY = 100, 45     # ticks before its departure for which the depot of a "depot_first" mission is kept full, and up to which its ship may be built
BEGIN = 70                 # and from which. Four rounds build and fill it. While the tankers were slow it never stood there sooner; built at 98 it lost methane until the planned
                           # flight was out of reach, and stood for 116 ticks under the debris (test_light_72.py)


def gate(v, node, ship=False):
    """Why nothing may be launched to this node now, or "": the rule of a launch, which looks past debris where a yard stands to repair. A ship is bought or built there only below SHIP_SHUT_KG."""
    debris, risk = v.debris(node)
    if ship and debris >= SHIP_SHUT_KG:
        return "debris"
    d = bridge.launch_decision(cash_after=int(v.cash), debris_kg=debris, risk_permille=min(risk, 1000), repair_on_site=bool(v.at(node, D.YARD)), units_in_orbit=0, trial_passed=True)
    return "" if d["allow"] else str(d["reason"])


MOST_BURNT = 10.0           # tonnes that the stations may burn of the fuel stored for a ship before it is built


def wastes(v, spec, node):
    """Why the fuel of a "depot_first" mission may not be stored at this node, or "". The stations take its methane first: nine of them 4 t in STAND ticks,
    a hundred of them 45 t, and more while it is collected. methane-78 lost its flight that way on 25 December, with all nine tankers used."""
    if not spec.get("depot_first") or fuel.ship_of(spec).burns != "lch4":
        return ""
    burnt = STAND * v.cfg.get("propellant_per_station_tick", 0.0) * len(v.at(node))
    return f"the stations at {node} would burn {burnt:.0f} t of its fuel before its ship is built" if burnt > MOST_BURNT else ""


def yard_waits(v, ledger, node):
    """The yard would eat the silicon a docked ship is to take along, so it rests until the ship has left."""
    if any(e.get("storing") == node and not e.get("done") and not e.get("sent") and v.tick - e["since"] < PAUSE for e in ledger.get("expeditions") or []):
        return True                         # its fuel and its silicon are collected here before it is built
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
        return routes.near(v, spec, payload(spec), spec.get("ahead_ticks", AHEAD))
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
