"""Which body that our scans found should the next mine go to? Run it again after every scan.

    .venv/bin/python -m tools.rank_bodies --live                              one read of our own telemetry
    .venv/bin/python -m tools.rank_bodies --file bodies.json --tick 140800    a saved snapshot, or its discovered_asteroids
    options: --payload 30.35  --shares 0.584,0.2,0.05  --margin 1.2  --at 143500  --builds 3  --also nea_apophis  --json

It orders nothing and runs no stand. For each body and each landing reserve the server might ask for ("share", tonnes per
tonne landed; 0.584 is the Moon's) it lists the flight that lands first among those the service itself would accept
(company/routes.py: the published Lambert transfer with the margin, full tanks, bought `depot.AHEAD` ticks before it leaves).
A share without a line of its own has no flight in the 3,000 ticks looked at.

  value     simulated: what the units of a mine started by one seed score at the tick `--at`, $M. The service's own planner on the
            simulator of tools/mine.py, `--builds` units per tick (3 were seen), 0.79 of list per unit (seen in orbit). Each ore has its
            own reserve from the scan. Grades come from the scan, or are the Moon's (marked *). The flight's cost is not taken off.
  burn t    what the hydrogen left after the coast still burns, at 0.40% and at 0.23% lost per tick. A landing needs 1.5 t from 50 km up,
            2.9 t from 100 km (tools/descent.py). "!": too little at the high loss. "X": too little at either; the service will not fly it.
  dark link ticks without contact in the first 500 after landing: the body behind the Sun
"""
import argparse
import json
import math

from company import bodies, depot, designs as D, fuel, routes
from tools import asteroid_mission as A

M, P, twin = A.M, A.P, A.twin
MOON_GRADES = {"regolith": 0.83, "rare_earths": 0.16}
CARGO = {"structural_parts": 5.0, "avionics": 7.0, "silicon": 3.0}
PAYLOAD_T = A.KIT["mass_t"] + sum(CARGO.values())
LEAK = 0.0040, D.LH2_BOILOFF
ORES = "regolith", "rare_earths"


class Ground(M.Site):
    """A site whose ores run out one by one. `mined` is the simulator's own ledger."""
    ores, mined = None, None

    def f(self, ore):
        return 0.0 if self.mined is not None and self.mined.get(ore, 0.0) >= self.ores.get(ore, 0.0) else super().f(ore)


def worth(flux, ambient, grades, ores, ticks, builds=3):
    """[score of all units standing there, $] tick by tick after the landing."""
    site = Ground("site", lambda t: flux, ambient, grades)
    srv = twin.Server(site, ships=1, manifest=[{"kits": [A.KIT], "cargo": CARGO}])
    cx, mem, out = srv.cx, {}, []
    site.ores, site.mined = ores, cx.led["mined"]
    cx.build_cap = lambda: (builds if cx.fabs() else 0) - cx.used_builds
    where = {"node": "site", "grades": grades, "dark_ticks": 0}
    for i in range(ticks):
        srv.arrive(i)
        batches, mem = P.plan(where, srv.view(), mem)
        for acts, _ in batches:
            srv.apply(acts)
        cx.step()
        out.append(M.INFRA * sum(a.units * a.bp.cost for a in cx.asms if a.health > 0.05))
    return out


def rank(snap, tick, payload=PAYLOAD_T, shares=(fuel.RESERVE_SHARE, 0.2, 0.05), margin=routes.MARGIN, at=None, builds=3, also=(), hours=(1000, 11000, 200), look=3000):
    """Rows, best first: by the simulated value at `at` under the Moon's landing reserve, then under the smaller ones."""
    at = at or tick + 3000
    found = snap.get("discovered_asteroids", snap)
    intel = (snap.get("company") or {}).get("intel") or snap.get("intel") or {}
    base = {n["id"]: n for n in M.CAT["nodes"]}
    known = {**base, **{k: bodies.node(x) for k, x in found.items() if (x or {}).get("orbital_elements")}}
    cat, out = {"nodes": list(known.values())}, []
    for name in [k for k in found if k in known] + [k for k in also if k in base]:
        body, spec = found.get(name) or {}, {"dest": name, "land": True, "tof_hours": hours, "route_margin": margin}
        seen = bodies.grades(intel, name)
        ores = body.get("commodity_reserves_t") or {}
        row = {"body": name, "class": body.get("spectral_class"), "kt": {o: round(ores.get(o, 0.0) / 1000) for o in (*ORES, "metals", "water_ice")} if ores else None,
               "grades": seen or MOON_GRADES, "grades_seen": bool(seen), "flights": {}}
        all_flights = routes.flights(known, spec, "leo_freeflyer", tick + depot.AHEAD[0], tick + look)
        row["least_dv"] = round(min((x[0] for x in all_flights), default=math.inf), 2)
        for share in shares:
            ok = [(routes.arrival(t, h), dv, t, h) for dv, t, h in all_flights if routes.fits(dict(spec, landing_share=share), payload, dv)]
            if not ok:
                continue
            s = dict(spec, landing_share=share)
            wet = [x for x in ok if routes.lands(s, payload, x[3])]
            land, dv, t, h = min(wet or ok)
            row["flights"][share] = {"depart": t, "hours": h, "land": land, "dv": round(dv, 2), "fuel_t": round(fuel.departure_fuel(payload, True, dv, share, margin)),
                                     "last_departure": max(x[2] for x in wet or ok), "burn_t": [round(routes.burn_left(s, payload, h, x), 1) for x in LEAK], "flown": bool(wet),
                                     "sun": round(min(A.flux(name, x, cat) for x in range(land, max(at, land + 1), 50)), 2), "dark_link": A.blackout(name, land, land + 500, cat)}
        if row["flights"] and ores and all(ores.get(o, 0.0) > 0 for o in ORES):
            first, sun = min(f["land"] for f in row["flights"].values()), min(f["sun"] for f in row["flights"].values())
            got = worth(sun, known[name].get("ambient_temp_k") or 250.0, {o: row["grades"].get(o, 0.0) for o in ORES}, ores, max(1, at - first), builds)
            for f in row["flights"].values():
                f["value_usd"] = round(got[at - f["land"] - 1]) if f["land"] < at else 0
        out.append(row)
    good = lambda r, s: r["flights"][s] if r["flights"].get(s, {}).get("flown") else {}
    return sorted(out, key=lambda r: ([(-good(r, s).get("value_usd", -1), good(r, s).get("land", math.inf)) for s in shares], r["least_dv"]))


def show(rows, tick, at, payload, margin):
    print(f"tick {tick}, {payload:.1f} t to land, {margin:.2f} x the planned delta-v; value at tick {at}")
    print("body          class  share  depart (last)    hours   land    km/s  fuel t   burn t      sun  dark link  value $M   kt: regolith, rare earths, metals, ice; grades")
    for r in rows:
        g = ", ".join(f"{r['grades'].get(o, 0):.2f}" for o in ORES) + ("" if r["grades_seen"] else "*")
        ore = (", ".join(str(x) for x in r["kt"].values()) if r["kt"] else "not scanned") + f"; {g}"
        if not r["flights"]:
            print(f"{r['body']:13s} {r['class'] or '-':5s}  nothing fits: at least {r['least_dv']:.2f} km/s" + " " * 74 + ore)
        for share, f in r["flights"].items():
            dry = "X" if not f["flown"] else "!" if f["burn_t"][0] < routes.BURN_T else " "
            value = f"{f['value_usd'] / 1e6:8.1f}" if "value_usd" in f else "       ?"
            print(f"{r['body']:13s} {r['class'] or '-':5s}  {share:5.3f}  {f['depart']} ({f['last_departure']})  {f['hours']:5d}  {f['land']}  {f['dv']:5.2f}  {f['fuel_t']:5d}   "
                  f"{f['burn_t'][0]:4.1f}-{f['burn_t'][1]:4.1f}{dry}  {f['sun']:4.2f}  {f['dark_link']:8d}   {value}   {ore}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--live", action="store_true")
    src.add_argument("--file")
    ap.add_argument("--tick", type=int)
    ap.add_argument("--payload", type=float, default=PAYLOAD_T)
    ap.add_argument("--shares", default=f"{fuel.RESERVE_SHARE},0.2,0.05")
    ap.add_argument("--margin", type=float, default=routes.MARGIN)
    ap.add_argument("--at", type=int)
    ap.add_argument("--builds", type=int, default=3)
    ap.add_argument("--also", default="", help="bodies of the catalogue, by id, with commas")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.live:
        from company.api import LiveApi
        snap = LiveApi().snapshot()
    else:
        with open(a.file) as f:
            snap = json.load(f)
    tick = a.tick or snap.get("tick")
    if not isinstance(tick, int):
        ap.error("the file has no tick: give --tick")
    at = a.at or tick + 3000
    rows = rank(snap, tick, a.payload, tuple(float(x) for x in a.shares.split(",")), a.margin, at, a.builds, [x for x in a.also.split(",") if x])
    print(json.dumps(rows, indent=1)) if a.json else show(rows, tick, at, a.payload, a.margin)


if __name__ == "__main__":
    main()
