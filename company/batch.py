"""How many whole copies to build now. Pure: no network, no clock, no files.

    now(stock, bom, limit, room, keep)          copies the store can pay for this tick
    ahead(stock, ore, bom, room, keep)          copies the store and the ground together can still finish, or None
    repair_keep(rows)                           what to pass as `keep`

stock   {commodity: tonnes} at the site. A commodity that is not listed is not there.
ore     {"regolith": tonnes, "rare_earths": tonnes} left in the ground. None, or a needed ore left out, means unknown.
bom     {commodity: tonnes} of one copy
limit   units the site may still build this tick
room    units the assembly may still take under its unit cap
keep    {commodity: tonnes} that stays in the store for repairs

Ore in the ground never raises `now`: only finished stock is spent. An unknown deposit makes `ahead` None, never a
number, so nothing can be prepared for a batch that the ground may not finish.
"""
from __future__ import annotations

import math

# Tonnes in and out of one recipe batch, end products first (catalog; tests/test_batch.py compares them).
RECIPES = (("structural_parts", {"metals": 1.4, "silicon": 0.3}, {"structural_parts": 1.25}),
           ("avionics", {"refined_rare": 0.35, "silicon": 0.8, "metals": 0.3}, {"avionics": 0.65}),
           ("refined_rare", {"rare_earths": 1.6}, {"refined_rare": 0.48, "metals": 0.3}),
           ("metals", {"regolith": 3.2}, {"metals": 1.1, "silicon": 0.55, "lox": 1.12}))
ORES = ("regolith", "rare_earths")


def _tonnes(x):
    """A reading, or nothing: what is missing, negative or not a number is not in the store."""
    x = float(x or 0.0)
    return x if math.isfinite(x) and x > 0.0 else 0.0


def _count(x):
    return max(0, int(x)) if x is not None and math.isfinite(x) else 0


def _most(top, fits):
    """The largest n in 0..top with fits(n), when every smaller n fits too."""
    lo, hi = 0, top
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid - 1)
    return lo


def now(stock, bom, limit, room, keep=None):
    """The largest whole number of copies that leaves `keep` in the store and passes neither limit."""
    need = {c: q for c, q in bom.items() if q > 0.0}
    if not need or not all(math.isfinite(q) for q in need.values()):
        return 0
    have, hold = {c: _tonnes(stock.get(c)) for c in need}, {c: _tonnes((keep or {}).get(c)) for c in need}
    return _most(min(_count(limit), _count(room)), lambda n: n == 0 or all(n * q + hold[c] <= have[c] for c, q in need.items()))


def ore_for(want, stock):
    """Ore that makes these tonnes, after what is in the store. None when no recipe here makes one of them."""
    need = dict(want)
    for c, x in stock.items():
        need[c] = need.get(c, 0.0) - _tonnes(x)
    for main, inputs, outputs in RECIPES:
        made = ("metals", "silicon") if main == "metals" else (main,)
        n = max(0.0, max(need.get(c, 0.0) / outputs[c] for c in made))
        for c, q in inputs.items():
            need[c] = need.get(c, 0.0) + q * n
        for c, q in outputs.items():
            need[c] = need.get(c, 0.0) - q * n
    if any(x > 1e-9 for c, x in need.items() if c not in ORES):
        return None
    return {c: max(0.0, need.get(c, 0.0)) for c in ORES}


def ahead(stock, ore, bom, room, keep=None):
    """The largest whole number of copies that can still be finished, repairs first. None when the ground is unknown."""
    if not any(q > 0.0 for q in bom.values()):
        return 0
    left = {c: _tonnes(x) for c, x in (ore or {}).items() if x is not None and math.isfinite(x)}

    def most(unknown):
        def fits(n):
            want = {c: n * bom.get(c, 0.0) + _tonnes((keep or {}).get(c)) for c in {*bom, *(keep or {})}}
            asked = ore_for(want, stock)
            return asked is not None and all(x <= left.get(c, unknown) for c, x in asked.items())
        return _most(_count(room), lambda n: n == 0 or fits(n))

    least = most(0.0)
    return least if least == most(math.inf) else None          # an unknown ore is only a problem if it decides the answer


def repair_keep(rows, share=0.1, due=0.85):
    """Parts for one repair of every assembly that will need one soon. rows: (units, health, parts in one unit)."""
    return {"structural_parts": sum(share * parts * units for units, health, parts in rows if health is None or 0.05 < health < due)}
