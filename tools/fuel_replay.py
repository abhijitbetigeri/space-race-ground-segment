"""Replay the missed lunar departure locally with explicit stock assumptions."""
import argparse
import json
import math
from pathlib import Path

from company import astro, designs as D, fuel


def replay(start, departure, hours, payload, ship, depot):
    cat = json.loads((Path(__file__).resolve().parents[1] / "tests/fixtures/nodes.json").read_text())
    if not 0 < departure - start <= 10000:
        raise ValueError("expected a future departure within 10,000 ticks")
    dv = astro.transfer(cat, "leo_freeflyer", "llo_depot", departure, hours).dv_total
    ship, depot = ship.copy(), depot.copy()
    result = dict(start=start, departure=departure, hours=hours, payload_t=payload, dv_kms=dv,
                  initial_ship_t=ship.copy(), initial_depot_t=depot.copy(), limits_t=fuel.CAP,
                  modeled_loads=[], transitions=[])
    for tick in range(start, departure):
        p = fuel.plan(payload, True, dv, departure-tick, ship, depot)
        if tick == start:
            result.update(required_at_departure_t=p.departure_t, initial_target_t=p.target,
                          first_fit_tick=departure-p.earliest_lead if p.earliest_lead >= fuel.MIN_LEAD else None)
        if not result["transitions"] or result["transitions"][-1]["state"] != p.state:
            result["transitions"].append(dict(tick=tick, state=p.state, short_t=p.short))
        # One-tick receipt delay. No tanker deliveries assumed.
        for side in (ship, depot):
            side["lh2"] *= math.exp(-D.LH2_BOILOFF)
        if p.load:
            for c, qty in p.load.items():
                if qty > depot[c] + 1e-9 or ship[c] + qty > fuel.CAP[c] + 1e-9:
                    raise ValueError("unsafe simulated load")
                depot[c] -= qty
                ship[c] += qty
            result["modeled_loads"].append(dict(request=tick, applied=tick+1, added_t=p.load))
    result["departure_ship_t"] = ship
    result["departure_margin_t"] = {c: ship[c] - p.departure_t * fraction for c, fraction in D.HYDROLOX.items()}
    result["fuel_ready"] = p.state == "ready" and min(result["departure_margin_t"].values()) >= 0
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=120878)
    parser.add_argument("--departure", type=int, default=120990)
    parser.add_argument("--hours", type=float, default=96)
    parser.add_argument("--payload", type=float, default=36)
    for name, default in [("ship-lox",36.8), ("ship-lh2",5.68), ("depot-lox",220), ("depot-lh2",54)]:
        parser.add_argument("--"+name, type=float, default=default)
    a = parser.parse_args()
    result = replay(a.start, a.departure, a.hours, a.payload,
                    dict(lox=a.ship_lox, lh2=a.ship_lh2), dict(lox=a.depot_lox, lh2=a.depot_lh2))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
