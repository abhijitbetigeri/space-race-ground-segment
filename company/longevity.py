"""Keeps built machines worth something: how fast they will wear, what repairs that takes, and what growth must leave alone.

Pure functions. All tonnes are per site, health is 0..1, a "loss" is the health a resting machine will lose, 0.12 = 12 points.
What the numbers rest on (ast_s_0026, ticks 145838-150660):
  surroundings    312.3 K x sunlight^0.25, sunlight 1 at the Earth's distance; read at two bodies
  wear at rest    read at 316-323 K, 341-357 K, 384-386 K and 386-391 K; between them it is drawn on a log line
  a repair        half the parts of the bill of materials for the health gained, 0.4 of its avionics when health is low, 25 points at most
A new machine takes the whole bill, so a tonne of parts saves twice the value by repair that it makes by building.
"""
from __future__ import annotations

SINK_K = 312.3
WEAR_AT = ((316.0, 8e-6), (323.0, 8e-6), (349.0, 1.6e-4), (385.0, 5e-4), (391.0, 1e-3))      # kelvin, health per tick
DAMAGE_K, DAMAGE = 395.0, 0.28
REPAIR_PARTS, REPAIR_AVIONICS = 0.51, 0.41      # shares of the bill of materials per unit of health gained (receipts, a little rounded up)
REPAIR_MOST = 0.25
THIN = 0.66                                     # below this a repair also takes avionics
WRECK = 0.05
EPOCH = 10_080
CLOSING, CLOSING_BELOW = 100, 0.99              # in the last ticks of the period the reserve has done its waiting: every machine is brought up


def due_below(below, tick, until):
    """Health under which a machine is repaired now."""
    return max(below, CLOSING_BELOW) if until is not None and 0 <= until - tick <= CLOSING else below


def surroundings(flux):
    return SINK_K * max(0.0, flux) ** 0.25


def wear(temp):
    """Health a resting machine loses per tick at this temperature."""
    if temp > DAMAGE_K:
        return DAMAGE
    if temp <= WEAR_AT[0][0]:
        return WEAR_AT[0][1]
    for (a, x), (b, y) in zip(WEAR_AT, WEAR_AT[1:]):
        if temp <= b:
            return x * (y / x) ** ((temp - a) / (b - a))
    return WEAR_AT[-1][1]


def loss_ahead(flux_at, tick, until, step=10):
    """Health a resting machine loses from `tick` to `until` on this path. `flux_at(tick)` is the sunlight there."""
    return sum(min(step, until - t) * wear(surroundings(flux_at(t))) for t in range(int(tick), int(until), step))


def epoch_end(tick):
    return (int(tick) // EPOCH + 1) * EPOCH


def parts_for(units, bom_parts, health):
    """Tonnes of parts that restore this much health on so many machines."""
    return REPAIR_PARTS * bom_parts * units * max(0.0, health)


def reserve(rows, loss):
    """Tonnes of parts to keep: what is worn now and what will wear. rows: (units, health, parts in one machine)."""
    return sum(parts_for(units, parts, (1.0 - health) + loss) for units, health, parts in rows if health > WRECK)


def affordable(stock_parts, held, bom_parts, loss):
    """How many new machines the stock pays for, each with its own share of the reserve, once `held` is set aside."""
    return max(0, int((stock_parts - held) / (bom_parts * (1.0 + REPAIR_PARTS * loss)) + 1e-9))


def repairs(rows, stock, below, most):
    """Which assemblies to repair now, and what that uses. Changes nothing.

    rows: {"id", "units", "health", "parts", "avionics", "price", "works"}: bill of materials and price of one machine, and whether
    the mine still needs its work. Working machines go first, then those that return most value per tonne of parts; among equals
    the healthier one, because it needs no avionics while it is above THIN. One that cannot be paid for does not stop the next."""
    left, picked = dict(stock), []

    def rank(r):
        return (not r["works"], -r["price"] / r["parts"], r["health"] < THIN, -r["health"], r["id"])

    for r in sorted((r for r in rows if WRECK < r["health"] < below), key=rank):
        gain = min(REPAIR_MOST, 1.0 - r["health"])
        parts = parts_for(r["units"], r["parts"], gain)
        thin = REPAIR_AVIONICS * r["avionics"] * r["units"] * gain if r["health"] < THIN else 0.0
        if parts > left.get("structural_parts", 0.0) or thin > left.get("avionics", 0.0):
            continue
        left["structural_parts"] -= parts
        left["avionics"] = left.get("avionics", 0.0) - thin
        picked.append(r["id"])
        if len(picked) >= most:
            break
    return picked, {c: stock.get(c, 0.0) - left.get(c, 0.0) for c in ("structural_parts", "avionics")}


def report(rows, stock, loss):
    """One line for the dashboard and the log: what stands there, what it lost, and whether the stock covers what is coming."""
    live = [r for r in rows if r["health"] > WRECK]
    full = sum(r["units"] * r["price"] for r in rows)
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r["kind"], [0, 0.0, 0.0])
        k[0] += r["units"]
        k[1] += r["units"] * r["health"]
        k[2] += r["units"] * r["price"] * (1.0 - (r["health"] if r["health"] > WRECK else 0.0))
    need = reserve([(r["units"], r["health"], r["parts"]) for r in live], loss or 0.0)
    return {"machines": sum(r["units"] for r in live), "wrecks": sum(r["units"] for r in rows) - sum(r["units"] for r in live),
            "health": round(sum(r["units"] * r["price"] * r["health"] for r in live) / full, 3) if full else None,
            "lost_usd": round(sum(k[2] for k in kinds.values())), "loss_ahead": None if loss is None else round(loss, 3),
            "parts_t": round(stock.get("structural_parts", 0.0), 1), "parts_needed_t": round(need, 1),
            "covered": None if loss is None else round(min(1.0, stock.get("structural_parts", 0.0) / need), 3) if need > 0 else 1.0,
            "kinds": {k: {"machines": n, "health": round(h / n, 3), "lost_usd": round(x)} for k, (n, h, x) in sorted(kinds.items())}}


def fell(track, value, tick, span=100, share=0.03):
    """How much of a site's value went within `span` ticks, or None while that is less than `share`. track: [[tick, value], ...]."""
    best = max((v for t, v in track if tick - span <= t <= tick), default=0.0)
    return round(1.0 - value / best, 3) if best > 0 and value < (1.0 - share) * best else None
