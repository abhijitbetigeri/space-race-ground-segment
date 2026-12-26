"""Another body for a ship whose own has been taken by somebody else before it left, or whose last flight there has passed.

    "or": ["methane-98", "methane-100"]

names other missions of the plan, in order. Their bodies are planned, tested and measured as those missions, so the ship takes everything that belongs to the
body from there: orbit, window, mine, evidence. It may be planned for another size of ship that burns the same fuel. The ship keeps its own name, kit, fuel, tankers and money. A mission that was begun itself is never taken over, and one
whose body is taken is not bought any more. The guesses about that body have to be accepted for this mission by name, as for every other.

The choice stands in the ledger. It is made only while the ship has not left, and only when `orewatch.why_not` speaks against the body it has or no flight there is left.
"""
from . import depot, evidence, fuel, orewatch, routes, startnode

KEY = "targets"
SITE = ("dest", "body", "lat", "lon", "evidence", "mine", "tof_hours", "not_before_tick", "look_ticks", "max_dv_km_s", "landing_share", "landing_burn_t", "route_margin", "known_loss_t")
SAME = ("from", "cargo", "kits", "land")


def moved(spec, other):
    """The mission with the body of the other one."""
    return {**{k: x for k, x in spec.items() if k not in SITE}, **{k: other[k] for k in SITE if k in other}}


def reach(v, spec, soon=depot.HURRY + 15):
    """Is there a flight the ship can pay for within its tankers, at least `soon` ticks from now: late enough to fuel it?"""
    load, first = depot.payload(spec), max(v.tick + soon, spec.get("not_before_tick", 0))
    return any(dv <= spec.get("max_dv_km_s", 100.0) and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)
               for dv, t, h in routes.flights(v.nodes, spec, spec["from"], first, first + spec.get("look_ticks", routes.LOOK_TICKS)))


def another(v, ledger, spec, specs, taken):
    """(name, mission) of the first body that is whole, signed for and in reach, or None."""
    for name in spec["or"]:
        other = specs.get(name)
        if other is None or name in taken or startnode.started(ledger, name) or any(other.get(k) != spec.get(k) for k in SAME) or fuel.ship_of(other).burns != fuel.ship_of(spec).burns:
            continue
        new = moved(spec, other)
        if not orewatch.why_not(v, ledger, new) and evidence.ready(new, v.nodes.get(new["dest"]))[0] and reach(v, new):
            return name, new
    return None


def choose(v, ledger, log=lambda *a, **k: None):
    specs = {s["name"]: s for s in v.cfg.get("expeditions") or []}
    kept, begun = dict(ledger.get(KEY) or {}), {e["name"]: e for e in ledger.get("expeditions") or []}
    for spec in specs.values():
        name, e = spec["name"], begun.get(spec["name"])
        if not spec.get("or") or e is None:                         # not bought: the other mission goes by itself
            continue
        if kept.get(name) in specs:
            new = moved(spec, specs[kept[name]])
            spec.clear()
            spec.update(new)
        leaves = e.get("leaving") and v.tick - e["leaving"][0] <= 5     # ordered, and not seen under way yet
        if any(e.get(k) for k in ("sent", "down", "done", "lost", "worn")) or leaves:
            continue
        why = orewatch.why_not(v, ledger, spec) or ("" if reach(v, spec, 1) else f"no flight to {orewatch.body(spec)} is left")
        found = another(v, ledger, spec, specs, set(kept.values())) if why else None
        if not found:
            continue
        log("target", expedition=name, was=orewatch.body(spec), to=orewatch.body(found[1]), instead_of=found[0], why=why)
        ledger.note(v.tick, "expedition", "alarm", f"{name} goes to {orewatch.body(found[1])} instead: {why}")
        kept[name] = found[0]
        ledger.set(KEY, kept)
        spec.clear()
        spec.update(found[1])
    for spec in specs.values():
        spec.pop("taken_by", None)
    for name, other in kept.items():
        if other in specs:
            specs[other]["taken_by"] = name
