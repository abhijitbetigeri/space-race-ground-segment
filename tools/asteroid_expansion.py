"""Which scanned bodies could carry a mine this epoch, and what did rivals get out of theirs? Offline: it reads saved files and orders nothing.

    python -m tools.asteroid_expansion waves                      each mining burst in the local standings: tonnes, hardware, $ per tonne
    python -m tools.asteroid_expansion sites [--jobs 3]           flights to every scanned body and the simulated value of a mine there
    python -m tools.asteroid_expansion stress ast_s_0026          the same mine under build limits, poorer ore and half the deposit

Bodies come from data/industry/scanned-bodies.json: {"tick", "discovered_asteroids", "intel"} of one telemetry read.
A flight counts if the service's own rules take it (company/routes.py). Values are tools/mine.py's: 0.79 of list per machine, no costs
taken off, no night on the body, every landing a success. They are what a mine could reach, not what to expect.
"""
import argparse
import json
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from company import bodies, designs as D, fuel, routes
from tools import asteroid_mission as A, rank_bodies as R

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/industry"
CARGO = {"structural_parts": 0.0, "avionics": 5.0, "silicon": 3.0}      # what ast-mine-1 carries
PAYLOAD = A.KIT["mass_t"] + sum(CARGO.values())
TERMS = {"land": True, "landing_share": 0.15, "tof_hours": [1000, 4400, 100], "max_dv_km_s": 6.3}
END, NO_LIMIT = 151_200, 10 ** 6
FAST, QUIET, SMALL = 40.0, 100, 30_000      # t per tick that count as mining; ticks of rest that end a burst; tonnes not worth a line


def waves(series):
    """Bursts in [(tick, hardware $, tonnes mined)], in order of time."""
    out, now, rest = [], None, 0
    for (t0, p0, m0), (t1, p1, m1) in zip(series, series[1:]):
        if t1 <= t0:
            continue
        if (m1 - m0) / (t1 - t0) >= FAST:
            now = now or {"from": t0, "p": p0, "m": m0, "peak_usd_per_tick": 0.0}
            now.update(to=t1, tonnes=m1 - now["m"], hardware_usd=p1 - now["p"], peak_usd_per_tick=max(now["peak_usd_per_tick"], (p1 - p0) / (t1 - t0)))
            rest = 0
        elif now:
            rest += t1 - t0
            if rest >= QUIET:
                out, now = out + [now], None
    out += [now] if now else []
    return [{k: v for k, v in dict(w, usd_per_t=w["hardware_usd"] / w["tonnes"]).items() if k not in "pm"} for w in out if w["tonnes"] >= SMALL]


def rivals(path=DATA / "decisions.db"):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    rows = [(t, json.loads(s)) for t, s in db.execute("select tick, scores from standings order by tick")]
    names = {c: x["name"] for _, s in rows for c, x in s.items()}
    return [dict(w, company=n) for c, n in names.items() for w in waves([(t, s[c]["physical"], s[c]["belt"]) for t, s in rows if c in s])]


def load():
    snap = json.loads((DATA / "scanned-bodies.json").read_text())
    known = {n["id"]: n for n in json.loads((DATA / "catalog.json").read_text())["nodes"]}
    known.update({k: bodies.node(x) for k, x in snap["discovered_asteroids"].items() if x.get("orbital_elements")})
    return snap, known


def flights(known, body, tick, end=END, run=450):
    """Every flight the service would take that still leaves `run` ticks to build."""
    spec = dict(TERMS, dest=body)
    return [q for q in routes.flights(known, spec, "leo_freeflyer", tick + 100, end - run)
            if routes.lands(spec, PAYLOAD, q[2]) and routes.fits(spec, PAYLOAD, q[0]) and routes.arrival(q[1], q[2]) <= end - run]


def mine(snap, known, body, sun, ticks=420, builds=NO_LIMIT, poorer=1.0, smaller=1.0):
    """[simulated value in $] tick by tick after the landing."""
    x, g = snap["discovered_asteroids"][body], bodies.grades(snap["intel"], body)
    R.CARGO.update(CARGO)
    return R.worth(sun, known[body].get("ambient_temp_k") or 255.0, {o: g.get(o, 0.0) * poorer for o in R.ORES},
                   {o: x["commodity_reserves_t"].get(o, 0.0) * smaller for o in R.ORES}, ticks, builds)


def darkest(known, body, first, end=END):
    cat = {"nodes": list(known.values())}
    return min(A.flux(body, t, cat) for t in range(first, end, 100))


def site(body):
    snap, known = load()
    x, g = snap["discovered_asteroids"][body], bodies.grades(snap["intel"], body)
    ore = x.get("commodity_reserves_t") or {}
    if body not in known or not g or min(ore.get(o, 0.0) for o in R.ORES) < 50_000:
        return None
    ok = flights(known, body, snap["tick"])
    if not ok:
        return None
    dv, t, h = min(ok)
    land, sun = routes.arrival(t, h), darkest(known, body, routes.arrival(t, h))
    worth = mine(snap, known, body, sun)
    return {"body": body, "leaves": [min(q[1] for q in ok), max(q[1] for q in ok)], "cheapest": t, "km_s": round(dv, 2), "lands": land,
            "fuel_t": round(fuel.departure_fuel(PAYLOAD, True, dv, **routes.terms(TERMS))), "sun": round(sun, 2),
            "kt": {o: round(ore[o] / 1000) for o in R.ORES}, "grades": {o: g.get(o) for o in R.ORES},
            "usd": {n: round(worth[n - 1]) for n in (200, 300, 420)}}


CASES = {"no limit": {}, "200 builds a tick": {"builds": 200}, "50 builds a tick": {"builds": 50}, "12 builds a tick": {"builds": 12},
         "3 builds a tick": {"builds": 3}, "grades x0.71, half the ore": {"poorer": 0.71, "smaller": 0.5}}


def case(args):
    body, name = args
    snap, known = load()
    land = routes.arrival(*min(flights(known, body, snap["tick"]))[1:])
    w = mine(snap, known, body, darkest(known, body, land), ticks=min(700, END - land), **CASES[name])
    return {"case": name, "usd": {n: round(w[n - 1]) for n in (200, 300, 400, 500, 700) if n <= len(w)}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("waves", "sites", "stress"))
    ap.add_argument("body", nargs="?")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args(argv)
    if a.what == "waves":
        rows = rivals()
    else:
        with ProcessPoolExecutor(max(1, min(a.jobs, 4))) as pool:
            rows = list(pool.map(case, [(a.body, n) for n in CASES])) if a.what == "stress" else \
                sorted((r for r in pool.map(site, load()[0]["discovered_asteroids"]) if r), key=lambda r: r["cheapest"])
    for r in rows:
        print(json.dumps(r))


if __name__ == "__main__":
    main()
